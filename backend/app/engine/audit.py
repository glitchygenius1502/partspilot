"""Tamper-evident audit log: every event and decision, hash-chained so edits are detectable."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.domain.governance import ChainCheck
from app.domain.models import AuditEntry, Minute
from app.sim.world import World

GENESIS = "0" * 64


def _digest(data: Any) -> str:
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, default=str, separators=(",", ":")).encode()
    ).hexdigest()


def _entry_hash(entry: AuditEntry) -> str:
    return _digest({**entry.model_dump(exclude={"hash"}), "prev_hash": entry.prev_hash})


def record(
    world: World,
    t: Minute,
    actor: str,
    kind: str,
    summary: str,
    *,
    store_id: str | None = None,
    rationale: str = "",
    ro_id: str | None = None,
    action_id: str | None = None,
    data: Any = None,
) -> AuditEntry:
    prev = world.audit[-1].hash if world.audit else GENESIS
    entry = AuditEntry(
        seq=len(world.audit) + 1,
        t=t,
        store_id=store_id,
        actor=actor,
        kind=kind,
        summary=summary,
        rationale=rationale,
        ro_id=ro_id,
        action_id=action_id,
        data_hash=_digest(data),
        prev_hash=prev,
        hash="",
    )
    entry.hash = _entry_hash(entry)
    world.audit.append(entry)
    return entry


def verify(world: World) -> ChainCheck:
    prev = GENESIS
    for entry in world.audit:
        if entry.prev_hash != prev or _entry_hash(entry) != entry.hash:
            return ChainCheck(ok=False, entries=len(world.audit), broken_at=entry.seq, head=prev)
        prev = entry.hash
    return ChainCheck(ok=True, entries=len(world.audit), head=prev)
