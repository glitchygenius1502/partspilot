"""ArcDataSource: the seam between PartsPilot and the dealer management system.

Engines read and write through this interface only. `MockArc` serves the simulated World today;
a Tekion ARC implementation would call ARC APIs behind the same methods.
"""

from __future__ import annotations

from typing import Any, Protocol

from app.domain.events import Event
from app.domain.models import Bay, InventoryLot, RepairOrder, Store, Technician
from app.sim.handlers import ingest
from app.sim.world import World


class ArcDataSource(Protocol):
    def list_stores(self) -> list[Store]: ...
    def list_bays(self, store_id: str) -> list[Bay]: ...
    def list_technicians(self, store_id: str) -> list[Technician]: ...
    def list_repair_orders(self, store_id: str) -> list[RepairOrder]: ...
    def get_repair_order(self, ro_id: str) -> RepairOrder | None: ...
    def get_inventory(self, store_id: str, part_no: str) -> InventoryLot | None: ...
    def ingest(self, event: Event, seen: Any = None) -> Event: ...


class MockArc:
    def __init__(self, world: World) -> None:
        self._world = world

    def list_stores(self) -> list[Store]:
        return list(self._world.stores.values())

    def list_bays(self, store_id: str) -> list[Bay]:
        return self._world.bays_for(store_id)

    def list_technicians(self, store_id: str) -> list[Technician]:
        return self._world.technicians_for(store_id)

    def list_repair_orders(self, store_id: str) -> list[RepairOrder]:
        return [ro for ro in self._world.repair_orders.values() if ro.store_id == store_id]

    def get_repair_order(self, ro_id: str) -> RepairOrder | None:
        return self._world.repair_orders.get(ro_id)

    def get_inventory(self, store_id: str, part_no: str) -> InventoryLot | None:
        return self._world.inventory.get((store_id, part_no))

    def ingest(self, event: Event, seen: Any = None) -> Event:
        return ingest(self._world, event, seen)
