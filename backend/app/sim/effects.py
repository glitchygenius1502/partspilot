"""What one event touched: stores to re-evaluate, ROs and transfers to push to viewers."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.insight import Checkpoint
from app.domain.models import RepairOrder


@dataclass
class Effects:
    stores: set[str] = field(default_factory=set)
    ros: set[str] = field(default_factory=set)
    checkpoints: dict[str, Checkpoint] = field(default_factory=dict)
    transfers: set[str] = field(default_factory=set)

    def touch(self, ro: RepairOrder, checkpoint: Checkpoint | None = None) -> None:
        self.stores.add(ro.store_id)
        self.ros.add(ro.id)
        if checkpoint is not None:
            self.checkpoints[ro.id] = checkpoint
