"""Store-to-store negotiation: each store's PartsPilot agent protects its own shop first.

Requester agent asks for what the job needs (plus enough to restore its safety stock). The
supplier agent checks its own promises before agreeing, counters with what it can spare, and
routes anything over its policy limit to a human approver at the supplier store.
"""

from __future__ import annotations

from app.domain.models import Inbound, InboundStatus, Minute, RepairOrder, Reservation, SourceKind
from app.domain.sourcing import AgentMessage, SourceOption, TransferRequest, TransferStatus
from app.engine.atp import atp
from app.engine.fitment import interchangeable
from app.engine.logistics import PICK_MINUTES, drive_minutes, next_shuttle, road_km
from app.engine.reservations import reserved_for_line
from app.engine.sourcing import shareable
from app.engine.stock import need_time
from app.money import rupees
from app.sim.world import World
from app.time_fmt import clock


class NegotiationError(ValueError):
    pass


def _agent(world: World, store_id: str) -> str:
    return f"{world.stores[store_id].short_name} PartsPilot"


def _say(x: TransferRequest, t: Minute, store_id: str, actor: str, author: str, kind: str, text: str) -> None:
    x.messages.append(
        AgentMessage(
            t=t,
            store_id=store_id,
            actor=actor,
            author=author,
            kind=kind,
            text=text,
        )
    )


def _holders(world: World, store_id: str, part_no: str) -> str:
    """Why the supplier keeps what it keeps: its own ROs holding this part."""
    numbers = set(interchangeable(world, part_no))
    held = [
        r
        for r in world.reservations.values()
        if r.store_id == store_id and r.part_no in numbers and not r.ro_id.startswith("xfer:")
    ]
    names = []
    for r in sorted(held, key=lambda r: r.need_by):
        ro = world.repair_orders.get(r.ro_id)
        if ro is not None:
            names.append(f"RO {ro.number} at {clock(ro.start or r.need_by)}")
    return ", ".join(names[:2])


def _timing(
    world: World, supplier: str, requester: str, method: str, now: Minute
) -> tuple[Minute, Minute, Minute]:
    km = road_km(world.stores[supplier], world.stores[requester])
    drive = drive_minutes(km)
    if method == "shuttle":
        slot = next_shuttle(world.share_policies[supplier].shuttle_times, now)
        if slot is None:
            raise NegotiationError("no shuttle left today")
        return slot, slot + drive, slot + drive + 10
    if method == "courier":
        leave = now + 40
        arrive = leave + round(drive * 1.1)
        return leave, arrive, arrive + 20
    leave = now + PICK_MINUTES
    return leave, leave + drive, leave + drive + 10


def request_transfer(
    world: World, ro: RepairOrder, line_id: str, option: SourceOption, now: Minute, requested_by: str
) -> TransferRequest:
    if option.method not in ("shuttle", "hot_shot", "courier"):
        raise NegotiationError("not a store-to-store option")
    supplier, requester = option.source_id, ro.store_id
    line = next(ln for ln in ro.lines if ln.id == line_id)
    lp = next(p for p in line.parts if option.part_no in interchangeable(world, p.part_no))
    needed = max(1, lp.qty - reserved_for_line(world, ro.id, line.id, lp.part_no))
    lot = world.inventory.get((requester, lp.part_no))
    safety = lot.safety_stock if lot else 0
    buffer = max(0, safety - atp(world, requester, lp.part_no, need_time(ro, line)))
    asked = needed + buffer

    dispatch, p50, p80 = _timing(world, supplier, requester, option.method, now)
    xfer = TransferRequest(
        id=world.next_id("xfer"),
        from_store=supplier,
        to_store=requester,
        part_no=option.part_no,
        description=world.parts[option.part_no].description,
        qty_requested=asked,
        qty=0,
        ro_id=ro.id,
        ro_number=ro.number,
        line_id=line.id,
        method=option.method,
        status=TransferStatus.REQUESTED,
        unit_cost=option.unit_cost,
        freight=option.freight,
        dispatch_at=dispatch,
        ready_p50=p50,
        ready_p80=p80,
        created_at=now,
    )
    words = {1: "one", 2: "two", 3: "three"}
    why = (
        f" One covers the job, {words.get(buffer, str(buffer))} restores our safety stock." if buffer else ""
    )
    _say(
        xfer,
        now,
        requester,
        "agent",
        _agent(world, requester),
        "request",
        f"Requesting {asked} × {lp.part_no} ({xfer.description.lower()}) for RO {ro.number}, needed by "
        f"{clock(need_time(ro, line))}.{why} {requested_by} asked me to source it.",
    )

    # Supplier agent: protect our own day first.
    can_give = sum(q for _, q in shareable(world, supplier, lp.part_no))
    keeping = _holders(world, supplier, lp.part_no)
    if can_give <= 0:
        xfer.status = TransferStatus.DECLINED
        _say(
            xfer,
            now,
            supplier,
            "agent",
            _agent(world, supplier),
            "decline",
            f"I can't spare any.{' Holding stock for ' + keeping + '.' if keeping else ''}",
        )
        world.transfers[xfer.id] = xfer
        return xfer
    give = min(can_give, asked)
    if give < asked:
        _say(
            xfer,
            now,
            supplier,
            "agent",
            _agent(world, supplier),
            "counter",
            f"I can send {give}.{' Keeping the rest for ' + keeping + '.' if keeping else ''}",
        )
        if give < needed:
            xfer.status = TransferStatus.DECLINED
            _say(
                xfer,
                now,
                requester,
                "agent",
                _agent(world, requester),
                "decline",
                f"{give} isn't enough for RO {ro.number}; I'll look elsewhere.",
            )
            world.transfers[xfer.id] = xfer
            return xfer
        _say(
            xfer,
            now,
            requester,
            "agent",
            _agent(world, requester),
            "accept",
            f"Accepting {give}. That covers RO {ro.number}.",
        )
    else:
        _say(xfer, now, supplier, "agent", _agent(world, supplier), "accept", f"Yes, {give} available.")
    xfer.qty = give

    policy = world.share_policies[supplier]
    value = give * xfer.unit_cost
    xfer.requires_approval = value > policy.auto_approve_limit
    world.transfers[xfer.id] = xfer
    if xfer.requires_approval:
        xfer.status = TransferStatus.PENDING_APPROVAL
        _say(
            xfer,
            now,
            supplier,
            "system",
            "Policy",
            "policy",
            f"Needs {policy.approver_name}'s approval: {rupees(value)} is over the "
            f"{rupees(policy.auto_approve_limit)} auto-approve limit for outgoing transfers.",
        )
    else:
        _say(
            xfer,
            now,
            supplier,
            "system",
            "Policy",
            "policy",
            f"Auto-approved: {rupees(value)} is within the {rupees(policy.auto_approve_limit)} limit.",
        )
        approve_transfer(world, xfer, now, approver=None)
    return xfer


def approve_transfer(world: World, xfer: TransferRequest, now: Minute, approver: str | None) -> None:
    if xfer.status not in (TransferStatus.PENDING_APPROVAL, TransferStatus.REQUESTED):
        raise NegotiationError(f"transfer is {xfer.status.value}")
    give = sum(q for _, q in shareable(world, xfer.from_store, xfer.part_no))
    if give < xfer.qty:
        xfer.status = TransferStatus.DECLINED
        _say(
            xfer,
            now,
            xfer.from_store,
            "agent",
            _agent(world, xfer.from_store),
            "decline",
            "Stock changed since the request; I can no longer spare it.",
        )
        return
    xfer.dispatch_at, xfer.ready_p50, xfer.ready_p80 = _timing(
        world, xfer.from_store, xfer.to_store, xfer.method, now
    )
    # Hold the units at the supplier until the driver or shuttle picks them up.
    remaining = xfer.qty
    for number, q in shareable(world, xfer.from_store, xfer.part_no):
        take = min(q, remaining)
        if take <= 0:
            break
        rid = world.next_id("rsv")
        world.reservations[rid] = Reservation(
            id=rid,
            store_id=xfer.from_store,
            part_no=number,
            qty=take,
            ro_id=f"xfer:{xfer.id}",
            line_id="transfer",
            need_by=xfer.dispatch_at,
            created_at=now,
        )
        xfer.supplier_reservation_id = xfer.supplier_reservation_id or rid
        remaining -= take
    ro = world.repair_orders[xfer.ro_id]
    inbound = Inbound(
        id=f"in-{xfer.id}",
        store_id=xfer.to_store,
        part_no=_requester_number(world, ro, xfer),
        qty=xfer.qty,
        source_kind=SourceKind.SISTER_STORE
        if world.stores[xfer.from_store].group_id == world.stores[xfer.to_store].group_id
        else SourceKind.NETWORK_STORE,
        source_id=xfer.from_store,
        eta_p50=xfer.ready_p50,
        eta_p80=xfer.ready_p80,
        status=InboundStatus.ORDERED,
        ro_id=ro.id,
    )
    world.inbound[inbound.id] = inbound
    xfer.inbound_id = inbound.id
    for line in ro.lines:
        if line.id != xfer.line_id:
            continue
        for lp in line.parts:
            if xfer.part_no in interchangeable(world, lp.part_no) and not lp.issued:
                lp.inbound_id = inbound.id
    xfer.status = TransferStatus.APPROVED
    xfer.decided_at = now
    xfer.decided_by = approver
    how = {
        "shuttle": f"on the {clock(xfer.dispatch_at)} shuttle",
        "hot_shot": "by hot-shot driver now",
        "courier": "by courier",
    }[xfer.method]
    if approver:
        _say(xfer, now, xfer.from_store, "human", approver, "approve", f"Approved. Sending {how}.")
    _say(
        xfer,
        now,
        xfer.from_store,
        "agent",
        _agent(world, xfer.from_store),
        "note",
        f"Pulling {xfer.qty} × {xfer.part_no}; it leaves {clock(xfer.dispatch_at)} and should reach "
        f"{world.stores[xfer.to_store].short_name} by {clock(xfer.ready_p80)}.",
    )
    world.note(
        ro.id,
        now,
        "transfer",
        f"Transfer from {world.stores[xfer.from_store].short_name} approved; "
        f"arrives by {clock(xfer.ready_p80)}.",
    )


def _requester_number(world: World, ro: RepairOrder, xfer: TransferRequest) -> str:
    line = next(ln for ln in ro.lines if ln.id == xfer.line_id)
    lp = next(p for p in line.parts if xfer.part_no in interchangeable(world, p.part_no))
    return lp.part_no


def decline_transfer(world: World, xfer: TransferRequest, now: Minute, by: str, note: str = "") -> None:
    if xfer.status != TransferStatus.PENDING_APPROVAL:
        raise NegotiationError(f"transfer is {xfer.status.value}")
    xfer.status = TransferStatus.DECLINED
    xfer.decided_at, xfer.decided_by = now, by
    _say(xfer, now, xfer.from_store, "human", by, "decline", f"Declined.{(' ' + note) if note else ''}")
    world.note(
        xfer.ro_id, now, "transfer", f"{world.stores[xfer.from_store].short_name} declined the transfer."
    )


def progress_transfers(world: World, t: Minute) -> set[str]:
    """Dispatch at pickup time; arrival is handled as an inbound delivery. Returns touched store ids."""
    touched: set[str] = set()
    for xfer in world.transfers.values():
        if xfer.status == TransferStatus.APPROVED and xfer.dispatch_at <= t:
            for r in [r for r in world.reservations.values() if r.ro_id == f"xfer:{xfer.id}"]:
                lot = world.inventory.get((r.store_id, r.part_no))
                if lot is not None:
                    lot.on_hand = max(0, lot.on_hand - r.qty)
                world.reservations.pop(r.id, None)
            xfer.status = TransferStatus.DISPATCHED
            inbound = world.inbound.get(xfer.inbound_id or "")
            if inbound is not None:
                inbound.status = InboundStatus.IN_TRANSIT
            _say(
                xfer,
                xfer.dispatch_at,
                xfer.from_store,
                "agent",
                _agent(world, xfer.from_store),
                "dispatch",
                f"On the way to {world.stores[xfer.to_store].short_name}.",
            )
            touched |= {xfer.from_store, xfer.to_store}
        if xfer.status == TransferStatus.DISPATCHED:
            inbound = world.inbound.get(xfer.inbound_id or "")
            if inbound is not None and inbound.status == InboundStatus.RECEIVED:
                xfer.status = TransferStatus.ARRIVED
                _say(
                    xfer,
                    inbound.eta_p50,
                    xfer.to_store,
                    "agent",
                    _agent(world, xfer.to_store),
                    "arrive",
                    f"Received and reserved for RO {xfer.ro_number}.",
                )
                touched |= {xfer.from_store, xfer.to_store}
    return touched
