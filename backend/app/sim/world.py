"""World: the complete, isolated state of one demo session (one dealer group, one simulated day)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from app.domain.events import Event
from app.domain.governance import CustomerMessage, Notification, ShelfCheck, StorePolicy
from app.domain.insight import RiskItem, ScriptStep, TimelineEntry
from app.domain.lot import LotNote, LotUnit
from app.domain.models import (
    Action,
    AuditEntry,
    Bay,
    Customer,
    CustomerContact,
    Inbound,
    InventoryLot,
    Minute,
    OpCode,
    Part,
    Plan,
    RepairOrder,
    Reservation,
    Store,
    Technician,
    Vehicle,
    Vendor,
)
from app.domain.sim import ShortageEpisode, WorkSegment
from app.domain.sourcing import PurchaseOrder, SharePolicy, TransferRequest
from app.domain.ws import WsClock, WsDelta, WsEvent, WsHello, WsPong, WsResync

WsOutbound = WsHello | WsEvent | WsDelta | WsClock | WsPong | WsResync
SUBSCRIBER_BUFFER = 1000


@dataclass
class Clock:
    t: Minute = 450
    running: bool = False
    speed: float = 60.0  # simulated seconds per real second (60× = a shop minute each second)


@dataclass
class World:
    seed: int
    scenario: str
    stores: dict[str, Store] = field(default_factory=dict)
    bays: dict[str, Bay] = field(default_factory=dict)
    technicians: dict[str, Technician] = field(default_factory=dict)
    vehicles: dict[str, Vehicle] = field(default_factory=dict)
    customers: dict[str, Customer] = field(default_factory=dict)
    contacts: dict[str, CustomerContact] = field(default_factory=dict)
    op_codes: dict[str, OpCode] = field(default_factory=dict)
    parts: dict[str, Part] = field(default_factory=dict)
    inventory: dict[tuple[str, str], InventoryLot] = field(default_factory=dict)
    reservations: dict[str, Reservation] = field(default_factory=dict)
    inbound: dict[str, Inbound] = field(default_factory=dict)
    vendors: dict[str, Vendor] = field(default_factory=dict)
    repair_orders: dict[str, RepairOrder] = field(default_factory=dict)
    plans: dict[str, Plan] = field(default_factory=dict)
    actions: dict[str, Action] = field(default_factory=dict)
    audit: list[AuditEntry] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    clock: Clock = field(default_factory=Clock)
    main_store_id: str = "downtown"
    # Derived state maintained by the engines.
    risks: dict[str, RiskItem] = field(default_factory=dict)
    first_detected: dict[str, int] = field(default_factory=dict)
    timelines: dict[str, list[TimelineEntry]] = field(default_factory=dict)
    # (part_class, platform_id) -> current part number; old numbers map to their successor.
    part_index: dict[tuple[str, str], str] = field(default_factory=dict)
    script: list[ScriptStep] = field(default_factory=list)
    transfers: dict[str, TransferRequest] = field(default_factory=dict)
    purchase_orders: dict[str, PurchaseOrder] = field(default_factory=dict)
    share_policies: dict[str, SharePolicy] = field(default_factory=dict)
    policies: dict[str, StorePolicy] = field(default_factory=dict)
    messages: dict[str, CustomerMessage] = field(default_factory=dict)
    notifications: list[Notification] = field(default_factory=list)
    shelf_checks: dict[str, ShelfCheck] = field(default_factory=dict)
    lot: dict[str, LotUnit] = field(default_factory=dict)  # new and used inventory (stock no -> unit)
    lot_log: list[LotNote] = field(default_factory=list)  # the lot walk, newest last
    audit_originals: dict[int, str] = field(default_factory=dict)  # tamper-test bookkeeping (demo only)
    uid: str = field(default_factory=lambda: uuid4().hex)  # stable identity (object ids get reused)
    flags: set[str] = field(default_factory=set)  # one-time notes already written (keeps timelines quiet)
    # Simulation: how the shop runs and what actually happened.
    mode: str = "partspilot"  # or "reactive": the baseline, how dealers work without PartsPilot
    work_log: list[WorkSegment] = field(default_factory=list)
    shortages: list[ShortageEpisode] = field(default_factory=list)
    metrics: dict[str, int] = field(default_factory=dict)
    phantom: dict[tuple[str, str], int] = field(
        default_factory=dict
    )  # units the system shows but the shelf lacks
    agenda: list[Event] = field(default_factory=list)  # disruptions waiting for their time (random days)
    script_payloads: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Customers the menu's no-show picks first (a scenario's choice); otherwise the next one due in.
    no_show_first: list[str] = field(default_factory=list)
    version: int = 0  # bumps on every ingested event; plans are only valid for the version they saw
    plans_seq: int = 0
    _seq: int = 0
    _subscribers: set[asyncio.Queue[WsOutbound]] = field(default_factory=set, repr=False)
    _loop: asyncio.AbstractEventLoop | None = field(default=None, repr=False)

    # --- Pub/sub for live views ------------------------------------------------------------------
    # World state is owned by the event-loop thread. CPU-heavy engines run in worker threads on
    # snapshots; anything they publish is marshalled back onto the loop here.

    def subscribe(self) -> asyncio.Queue[WsOutbound]:
        self._loop = asyncio.get_running_loop()
        queue: asyncio.Queue[WsOutbound] = asyncio.Queue(maxsize=SUBSCRIBER_BUFFER)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[WsOutbound]) -> None:
        self._subscribers.discard(queue)

    def publish(self, message: WsOutbound) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return  # nobody has ever listened
        try:
            on_loop = asyncio.get_running_loop() is loop
        except RuntimeError:
            on_loop = False
        if on_loop:
            self._fanout(message)
        else:
            loop.call_soon_threadsafe(self._fanout, message)

    def _fanout(self, message: WsOutbound) -> None:
        for queue in list(self._subscribers):
            if queue.full():
                # A stalled client must never block the world: drop its backlog and tell it to
                # re-fetch state, instead of silently going stale.
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(WsResync())
                continue
            queue.put_nowait(message)

    def publish_event(self, event: Event) -> None:
        self.publish(WsEvent(event=event))

    # --- Read helpers --------------------------------------------------------------------------

    def bump(self, metric: str, by: int = 1) -> None:
        self.metrics[metric] = self.metrics.get(metric, 0) + by

    def next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}-{self._seq:05d}"

    def note(self, ro_id: str, t: int, kind: str, text: str, actor: str = "system") -> None:
        self.timelines.setdefault(ro_id, []).append(TimelineEntry(t=t, kind=kind, text=text, actor=actor))

    def group_stores(self, group_id: str = "summit") -> list[Store]:
        return [s for s in self.stores.values() if s.group_id == group_id]

    def ros_for(self, store_id: str) -> list[RepairOrder]:
        return [ro for ro in self.repair_orders.values() if ro.store_id == store_id]

    def ro_by_number(self, number: str) -> RepairOrder | None:
        return next((ro for ro in self.repair_orders.values() if ro.number == number), None)

    def bays_for(self, store_id: str) -> list[Bay]:
        return [b for b in self.bays.values() if b.store_id == store_id]

    def technicians_for(self, store_id: str) -> list[Technician]:
        return [t for t in self.technicians.values() if t.store_id == store_id]
