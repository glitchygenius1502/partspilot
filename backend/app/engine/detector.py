"""Shortage detector: checks every open RO's parts against stock at the moment they're needed.

Runs at three checkpoints (booking, write-up, stall) and on every inventory or ETA change.
Every conclusion carries plain-language evidence; nothing here guesses.
"""

from __future__ import annotations

from app.data.catalog import VENDORS
from app.domain.insight import Checkpoint, PartCheck, RiskItem, RiskReason
from app.domain.models import Minute, RepairOrder, RiskLevel, ROStatus
from app.engine.atp import atp, earliest_atp, general_inbound, on_hand
from app.engine.fitment import interchangeable
from app.engine.reservations import holds_for, reserved_for_line
from app.engine.stock import need_time, p_late, phantom_risk
from app.sim.world import World
from app.time_fmt import clock, duration

OPEN_STATUSES = {ROStatus.SCHEDULED, ROStatus.CHECKED_IN, ROStatus.IN_PROGRESS, ROStatus.WAITING_ON_PARTS}
RED_LEAD_MINUTES = 120  # a shortage with less runway than this can't be fixed calmly
PHANTOM_AMBER = 0.15
LATE_AMBER = 0.20
LATE_RED = 0.50


def _check_part(
    world: World, ro: RepairOrder, line_id: str, op_code: str, lp_index: int, now: Minute
) -> PartCheck:
    line = next(ln for ln in ro.lines if ln.id == line_id)
    lp = line.parts[lp_index]
    part = world.parts[lp.part_no]
    lot = world.inventory.get((ro.store_id, lp.part_no))
    need = need_time(ro, line)
    base = {
        "line_id": line.id,
        "op_code": op_code,
        "part_no": lp.part_no,
        "part_class": lp.part_class,
        "description": part.description,
        "qty": lp.qty,
        "need_by": need,
        "on_hand": on_hand(world, ro.store_id, lp.part_no),
        "bin": lot.bin if lot else None,
        "unit_cost": part.cost,
        "superseded_on_hand": sum(
            on_hand(world, ro.store_id, n) for n in interchangeable(world, lp.part_no)[1:]
        ),
    }
    if lp.issued:
        return PartCheck(**base, coverage="issued", reserved_qty=lp.qty)

    if lp.inbound_id and (inbound := world.inbound.get(lp.inbound_id)) is not None:
        p = p_late(inbound.eta_p50, inbound.eta_p80, need)
        return PartCheck(
            **base,
            coverage="inbound",
            p_not_ready=p,
            earliest_ready=inbound.eta_p80,
            inbound_id=inbound.id,
            inbound_source=source_name(world, inbound.source_id),
            eta_p50=inbound.eta_p50,
            eta_p80=inbound.eta_p80,
        )

    held = reserved_for_line(world, ro.id, line.id, lp.part_no)
    if held >= lp.qty:
        held_lots = [
            world.inventory.get((ro.store_id, r.part_no))
            for r in holds_for(world, ro.id, line.id, lp.part_no)
        ]
        risk = max((phantom_risk(lt) for lt in held_lots), default=0.0)
        return PartCheck(
            **base,
            coverage="reserved",
            reserved_qty=held,
            stock_confidence=round(1 - risk, 3),
            p_not_ready=round(risk, 3),
        )

    missing = lp.qty - held
    free = sum(atp(world, ro.store_id, n, need) for n in interchangeable(world, lp.part_no))
    if free >= missing:
        risk = phantom_risk(lot)
        return PartCheck(
            **base,
            coverage="available",
            reserved_qty=held,
            atp_at_need=free,
            stock_confidence=round(1 - risk, 3),
            p_not_ready=round(risk, 3),
        )

    ready, inbound = earliest_atp(world, ro.store_id, lp.part_no, missing, need)
    return PartCheck(
        **base,
        coverage="short",
        reserved_qty=held,
        atp_at_need=free,
        p_not_ready=1.0,
        earliest_ready=ready,
        inbound_id=inbound.id if inbound else None,
        inbound_source=(
            VENDORS[inbound.source_id].name if inbound and inbound.source_id in VENDORS else None
        ),
        eta_p50=inbound.eta_p50 if inbound else None,
        eta_p80=inbound.eta_p80 if inbound else None,
    )


def source_name(world: World, source_id: str) -> str:
    if source_id in VENDORS:
        return VENDORS[source_id].name
    store = world.stores.get(source_id)
    return f"Transfer from {store.short_name}" if store else source_id


def _who_took_it(world: World, ro: RepairOrder, part_no: str) -> tuple[RepairOrder, int] | None:
    """The other RO holding the stock this one would have used, and when it claimed it."""
    holders = sorted(
        (
            r
            for r in world.reservations.values()
            if r.store_id == ro.store_id and r.part_no in interchangeable(world, part_no) and r.ro_id != ro.id
        ),
        key=lambda r: -r.created_at,
    )
    for r in holders:
        other = world.repair_orders.get(r.ro_id)
        if other is not None:
            return other, r.created_at
    return None


def lower_first(text: str) -> str:
    """Sentence-case a part name without mangling acronyms ("12V battery", "A/C compressor")."""
    if len(text) > 1 and (text[1].isupper() or text[0].isdigit() or text[1] in "/-"):
        return text
    return text[:1].lower() + text[1:]


def _reasons(world: World, ro: RepairOrder, pc: PartCheck, now: Minute) -> list[RiskReason]:
    out: list[RiskReason] = []
    name = lower_first(pc.description)
    if pc.coverage == "short":
        found = _who_took_it(world, ro, pc.part_no)
        if found is not None and pc.on_hand > 0:
            holder, held_at = found
            when = f" at {clock(held_at)}" if held_at > 0 else " when it was booked"
            what = "set" if pc.qty == 1 and "set" in name else "unit"
            out.append(
                RiskReason(
                    code="RESERVED_BY_OTHER",
                    severity=RiskLevel.AMBER,
                    part_no=pc.part_no,
                    text=f"The last {what} on the shelf was reserved by RO {holder.number}{when}.",
                )
            )
        elif pc.on_hand == 0:
            where = f" (bin {pc.bin})" if pc.bin else ""
            out.append(
                RiskReason(
                    code="NO_STOCK",
                    severity=RiskLevel.AMBER,
                    part_no=pc.part_no,
                    text=f"No {name} in stock{where}.",
                )
            )
        if pc.earliest_ready is not None and pc.inbound_source:
            out.append(
                RiskReason(
                    code="NEXT_DELIVERY",
                    severity=RiskLevel.AMBER,
                    part_no=pc.part_no,
                    text=f"Next delivery: {pc.inbound_source} at {clock(pc.eta_p50 or 0)} "
                    f"(P80 {clock(pc.eta_p80 or 0)}), after the {clock(pc.need_by)} need.",
                )
            )
        elif pc.earliest_ready is None:
            out.append(
                RiskReason(
                    code="NO_DELIVERY",
                    severity=RiskLevel.RED,
                    part_no=pc.part_no,
                    text="Nothing is on order that would cover it.",
                )
            )
        pending = next(
            (
                x
                for x in world.transfers.values()
                if x.ro_id == ro.id and x.line_id == pc.line_id and x.status == "pending_approval"
            ),
            None,
        )
        if pending is not None:
            approver = world.share_policies[pending.from_store].approver_name
            out.append(
                RiskReason(
                    code="TRANSFER_PENDING",
                    severity=RiskLevel.AMBER,
                    part_no=pc.part_no,
                    text=f"Transfer from {world.stores[pending.from_store].short_name} requested at "
                    f"{clock(pending.created_at)}, waiting on {approver}'s approval.",
                )
            )
        if pc.superseded_on_hand:
            out.append(
                RiskReason(
                    code="SUPERSEDED_STOCK",
                    severity=RiskLevel.GREEN,
                    part_no=pc.part_no,
                    text=f"{pc.superseded_on_hand} unit(s) under a superseded number are on the shelf.",
                )
            )
    elif pc.coverage == "inbound" and pc.p_not_ready >= LATE_AMBER:
        out.append(
            RiskReason(
                code="DELIVERY_RISK",
                severity=RiskLevel.AMBER,
                part_no=pc.part_no,
                text=f"{pc.inbound_source} ETA {clock(pc.eta_p50 or 0)} (P80 {clock(pc.eta_p80 or 0)}): "
                f"{round(pc.p_not_ready * 100)}% chance it lands after the {clock(pc.need_by)} need.",
            )
        )
    elif pc.coverage in ("reserved", "available") and pc.p_not_ready >= PHANTOM_AMBER:
        lot = world.inventory.get((ro.store_id, pc.part_no))
        if lot is not None:
            out.append(
                RiskReason(
                    code="STALE_COUNT",
                    severity=RiskLevel.AMBER,
                    part_no=pc.part_no,
                    text=f"Bin {lot.bin} was last counted {lot.last_cycle_count_days} days ago and "
                    f"{round(lot.adjustment_rate * 100)}% of counts there get corrected. "
                    "Verify before the job.",
                )
            )
    return out


def _level(pc: PartCheck, lead: int) -> RiskLevel:
    if pc.coverage == "short":
        return RiskLevel.RED if lead < RED_LEAD_MINUTES else RiskLevel.AMBER
    if pc.p_not_ready >= LATE_RED:
        return RiskLevel.RED if lead < 60 else RiskLevel.AMBER
    if pc.p_not_ready >= PHANTOM_AMBER:
        return RiskLevel.AMBER
    return RiskLevel.GREEN


_RANK = {RiskLevel.GREEN: 0, RiskLevel.AMBER: 1, RiskLevel.RED: 2}


def evaluate_ro(world: World, ro: RepairOrder, now: Minute, checkpoint: Checkpoint) -> RiskItem:
    checks = [
        _check_part(world, ro, line.id, line.op_code, i, now)
        for line in ro.lines
        for i in range(len(line.parts))
    ]
    stalled = ro.status == ROStatus.WAITING_ON_PARTS
    reasons = [r for pc in checks for r in _reasons(world, ro, pc, now)]
    scored = [(pc, _level(pc, pc.need_by - now)) for pc in checks]
    flagged = [(pc, lv) for pc, lv in scored if lv != RiskLevel.GREEN]
    pick = max(flagged, key=lambda x: (_RANK[x[1]], x[0].p_not_ready, -x[0].need_by), default=None)
    worst = pick[0] if pick else None
    level = pick[1] if pick else RiskLevel.GREEN
    if stalled:
        level = RiskLevel.RED
        worst = next((pc for pc in checks if pc.coverage == "short"), worst)

    store = world.stores[ro.store_id]
    hourly_gp = store.labor_rate * store.labor_gp_pct
    delay = 0
    if worst is not None:
        if worst.coverage == "short" and worst.earliest_ready is not None:
            delay = max(0, worst.earliest_ready - worst.need_by)
        elif worst.coverage == "short":
            delay = 24 * 60  # nothing coming today
        else:
            delay = round(worst.p_not_ready * max(0, (worst.eta_p80 or worst.need_by) - worst.need_by + 30))
    breach = 150.0 if ro.waiter else 60.0
    cost = round(min(delay, 8 * 60) / 60 * hourly_gp + (breach if delay > 0 else 0), 2)

    if stalled:
        part = lower_first(worst.description) if worst else "a part"
        headline = f"Stalled · waiting on {part}"
        reasons.insert(
            0,
            RiskReason(
                code="STALLED",
                severity=RiskLevel.RED,
                text=f"Work stopped at {clock(ro.stalled_at or now)}: the {part} isn't here.",
            ),
        )
    elif worst is None:
        headline = "Parts ready"
    elif worst.coverage == "short" and any(r.code == "TRANSFER_PENDING" for r in reasons):
        headline = f"{worst.description}: transfer awaiting approval"
    elif worst.coverage == "short":
        headline = f"{worst.description} short"
    elif worst.coverage == "inbound":  # wording only: a sure miss doesn't say "may"
        late = "arrives too late" if worst.p_not_ready >= 0.95 else "may arrive late"
        headline = f"{worst.description} {late}"
    else:
        headline = f"Verify {lower_first(worst.description)} on the shelf"

    need = worst.need_by if worst else (min((pc.need_by for pc in checks), default=None))
    lead = (need - now) if need is not None else None
    if worst is not None and worst.coverage == "short" and lead is not None and lead > 0 and not stalled:
        reasons.append(
            RiskReason(
                code="RUNWAY", severity=level, text=f"{duration(lead)} to fix it before the bay is committed."
            )
        )

    previous = world.risks.get(ro.id)
    first = world.first_detected.get(ro.id)
    if level != RiskLevel.GREEN and first is None:
        world.first_detected[ro.id] = now
        first = now
    if level == RiskLevel.GREEN:
        world.first_detected.pop(ro.id, None)
    if previous is not None and previous.level != RiskLevel.GREEN and level != RiskLevel.GREEN:
        checkpoint = previous.checkpoint if checkpoint == Checkpoint.MONITOR else checkpoint

    return RiskItem(
        ro_id=ro.id,
        ro_number=ro.number,
        store_id=ro.store_id,
        level=level,
        p_not_ready=max((pc.p_not_ready for pc in checks), default=0.0),
        headline=headline,
        reasons=reasons,
        parts=checks,
        checkpoint=checkpoint,
        detected_at=first if first is not None else now,
        evaluated_at=now,
        need_by=need,
        lead_minutes=lead,
        expected_delay_minutes=delay,
        cost_of_delay=cost if level != RiskLevel.GREEN else 0.0,
        stalled=stalled,
    )


def evaluate_store(
    world: World, store_id: str, now: Minute, checkpoints: dict[str, Checkpoint] | None = None
) -> list[str]:
    """Re-check every open RO in a store. Returns ids whose risk changed (for live deltas)."""
    checkpoints = checkpoints or {}
    changed: list[str] = []
    for ro in world.ros_for(store_id):
        if ro.status not in OPEN_STATUSES:
            if world.risks.pop(ro.id, None) is not None:
                changed.append(ro.id)
            continue
        item = evaluate_ro(world, ro, now, checkpoints.get(ro.id, Checkpoint.MONITOR))
        prev = world.risks.get(ro.id)
        world.risks[ro.id] = item
        if prev is None or (prev.level, prev.headline, prev.p_not_ready, len(prev.reasons)) != (
            item.level,
            item.headline,
            item.p_not_ready,
            len(item.reasons),
        ):
            changed.append(ro.id)
    return changed


__all__ = ["OPEN_STATUSES", "evaluate_ro", "evaluate_store", "general_inbound"]
