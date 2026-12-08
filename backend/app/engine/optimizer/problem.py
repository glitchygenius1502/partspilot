"""Translate the live shop into an optimization problem: jobs, resources, part choices, pins."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.insight import Checkpoint
from app.domain.models import Interval, Minute, PayType, RepairOrder, ROStatus
from app.engine.detector import evaluate_ro
from app.engine.eligibility import bay_fits, duration_minutes, tech_can_do
from app.engine.impact import remaining_work_minutes
from app.engine.sourcing import ACTIVE_TRANSFER, find_sources
from app.sim.world import World
from app.time_fmt import clock

STEP = 5
TOP_OPTIONS = 4
FREEZE_MINUTES = 20  # work about to start is already dispatched; don't reshuffle it
POOL = "overflow"  # interchangeable general lifts with no home technician, modeled as one pool
INTERNAL_VALUE_SHARE = 0.5  # internal (recon/PDI) labor is transfer-priced below retail


@dataclass(frozen=True)
class PartChoice:
    option_id: str
    label: str
    ready: Minute
    net_value: float  # rupees, already includes margin and friction (delay is the solver's job)
    in_flight: bool = False


@dataclass
class PartNeed:
    line_id: str
    part_no: str
    description: str
    choices: list[PartChoice]


@dataclass
class Job:
    ro: RepairOrder
    kind: str  # movable | resume | flex
    durations: dict[str, int]  # tech_id -> minutes
    bays: list[str]
    release: Minute
    promise: Minute
    waiter: bool
    value: float  # labor gross profit if done today
    must: bool
    current: tuple[str, str, Minute] | None
    parts: list[PartNeed] = field(default_factory=list)
    pinned_bay_from: Minute | None = None  # resume jobs keep their lift from now until done
    preferred_tech: str | None = None  # continuity: the tech who started the job
    release_reason: str = ""  # why it can't start earlier (e.g. a part's arrival)


@dataclass
class Busy:
    tech_id: str | None
    bay_id: str | None
    start: Minute
    end: Minute
    reason: str
    ro_id: str | None = None
    frozen: bool = False


@dataclass
class Pin:
    ro_id: str
    bay_id: str | None = None
    tech_id: str | None = None
    start: Minute | None = None


@dataclass
class Problem:
    store_id: str
    now: Minute
    close: Minute
    jobs: list[Job]
    busy: list[Busy]
    techs: dict[str, tuple[Minute, Minute, list[Interval]]]  # shift start, end, breaks
    bays: list[str]
    pool: list[str]  # bay ids behind the POOL pseudo-bay
    homes: dict[str, str | None]  # tech -> home bay (pooled id)
    shared: set[str]  # special-equipment bays any qualified tech may use (alignment, EV, express)
    pins: list[Pin]
    forced: dict[tuple[str, str, str], str]  # (ro_id, line_id, part_no) -> option_id
    labor_rate: float
    labor_gp: float


def _round_up(t: Minute) -> Minute:
    return ((t + STEP - 1) // STEP) * STEP


def _pooled(bay_id: str | None, pool: list[str]) -> str | None:
    return POOL if bay_id in pool else bay_id


def _pool_id(bay_id: str, pool: list[str]) -> str:
    return POOL if bay_id in pool else bay_id


def _part_needs(world: World, ro: RepairOrder, now: Minute) -> tuple[list[PartNeed], Minute, str]:
    """Short parts become choices; inbound parts become a release time."""
    risk = evaluate_ro(world, ro, now, Checkpoint.MONITOR)
    release = 0
    reason = ""
    needs: list[PartNeed] = []
    for pc in risk.parts:
        if pc.coverage == "inbound" and pc.eta_p80 is not None:
            if pc.eta_p80 > release:
                release = pc.eta_p80
                reason = f"the {pc.description.lower()} arrives {clock(pc.eta_p80)}"
        elif pc.coverage == "short":
            pending = next(
                (
                    x
                    for x in world.transfers.values()
                    if x.ro_id == ro.id and x.line_id == pc.line_id and x.status in ACTIVE_TRANSFER
                ),
                None,
            )
            if pending is not None:
                needs.append(
                    PartNeed(
                        pc.line_id,
                        pc.part_no,
                        pc.description,
                        [
                            PartChoice(
                                f"inflight:{pending.id}",
                                f"Transfer from {world.stores[pending.from_store].short_name}",
                                pending.ready_p80,
                                0.0,
                                in_flight=True,
                            )
                        ],
                    )
                )
                continue
            result = find_sources(world, ro, pc.line_id, pc.part_no, now)
            allowed = [o for o in result.options if o.allowed][:TOP_OPTIONS]
            needs.append(
                PartNeed(
                    pc.line_id,
                    pc.part_no,
                    pc.description,
                    [
                        PartChoice(
                            o.id,
                            f"{o.source_name} · {o.method.replace('_', ' ')}",
                            o.ready_p80,
                            o.net_value + o.delay_cost,
                        )
                        for o in allowed
                    ],
                )
            )
    return needs, release, reason


def build_problem(
    world: World,
    store_id: str,
    now: Minute,
    pins: list[Pin] | None = None,
    forced: dict[tuple[str, str, str], str] | None = None,
    heads_up: int = 0,
) -> Problem:
    """`heads_up`: work that isn't already due can't be moved to start sooner than this many minutes
    from now (an automatic re-plan gives people time to hear about it, and time to undo it)."""
    store = world.stores[store_id]
    now = _round_up(now)
    techs = [t for t in world.technicians_for(store_id) if t.available]
    bays = world.bays_for(store_id)
    homes = {t.home_bay_id for t in world.technicians_for(store_id)}
    pool = [b.id for b in bays if b.type == "general" and b.id not in homes]
    pins_by_ro = {pin.ro_id for pin in (pins or [])}

    def bay_choices(ro: RepairOrder) -> list[str]:
        named = [b.id for b in bays if bay_fits(b, ro) and b.id not in pool]
        if any(bay_fits(b, ro) for b in bays if b.id in pool):
            named.append(POOL)
        return named

    gp_hour = store.labor_rate * store.labor_gp_pct
    jobs: list[Job] = []
    busy: list[Busy] = []

    for ro in world.ros_for(store_id):
        if ro.status in (ROStatus.DONE, ROStatus.CANCELLED, ROStatus.NO_SHOW):
            continue
        hours = sum(ln.flat_rate_hours for ln in ro.lines)
        if ro.status == ROStatus.IN_PROGRESS and ro.start is not None and ro.end is not None:
            if ro.end > now:
                busy.append(
                    Busy(
                        ro.tech_id,
                        _pooled(ro.bay_id, pool),
                        now,
                        ro.end,
                        f"RO {ro.number} in progress",
                        ro_id=ro.id,
                    )
                )
            continue
        frozen = (
            ro.status in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN)
            and ro.start is not None
            and ro.end is not None
            and ro.id not in pins_by_ro
            and (ro.start <= now + FREEZE_MINUTES or ro.slot_locked)
        )
        if frozen and ro.start is not None and ro.end is not None:
            busy.append(
                Busy(
                    ro.tech_id,
                    _pooled(ro.bay_id, pool),
                    max(now, ro.start),
                    ro.end,
                    f"RO {ro.number} slot held" if ro.slot_locked else f"RO {ro.number} about to start",
                    ro_id=ro.id,
                    frozen=True,
                )
            )
            continue
        eligible_techs = {t.id: duration_minutes(hours, t.efficiency) for t in techs if tech_can_do(t, ro)}
        eligible_bays = bay_choices(ro)
        share = INTERNAL_VALUE_SHARE if ro.pay_type == PayType.INTERNAL else 1.0
        needs, inbound_release, release_reason = _part_needs(world, ro, now)
        current = (
            (ro.tech_id, _pool_id(ro.bay_id, pool), ro.start)
            if ro.tech_id and ro.bay_id and ro.start is not None
            else None
        )

        if ro.status == ROStatus.WAITING_ON_PARTS:
            remaining = remaining_work_minutes(world, ro)
            durations = (
                {
                    t: max(
                        STEP, round(remaining * (eligible_techs[t] / max(1, min(eligible_techs.values()))))
                    )
                    for t in eligible_techs
                }
                if eligible_techs
                else {}
            )
            jobs.append(
                Job(
                    ro=ro,
                    kind="resume",
                    durations=durations,
                    bays=[_pool_id(ro.bay_id, pool)] if ro.pinned and ro.bay_id else eligible_bays,
                    release=max(now, inbound_release),
                    promise=ro.promise_time,
                    waiter=ro.waiter,
                    value=remaining / 60 * gp_hour * share,
                    must=False,
                    current=None,
                    parts=needs,
                    pinned_bay_from=now if ro.pinned else None,
                    preferred_tech=ro.tech_id,
                    release_reason=release_reason,
                )
            )
            continue
        release = max(now, ro.arrival_time + 10 if not ro.is_flex else now, inbound_release)
        if heads_up and (current is None or current[2] >= now + heads_up):
            release = max(release, now + heads_up)
        jobs.append(
            Job(
                ro=ro,
                kind="flex" if ro.is_flex else "movable",
                durations=eligible_techs,
                bays=eligible_bays,
                release=_round_up(release),
                promise=ro.promise_time,
                waiter=ro.waiter,
                value=hours * gp_hour * share,
                must=not ro.is_flex,
                current=current,
                parts=needs,
                release_reason=release_reason,
            )
        )

    for t in techs:
        for brk in t.shift.breaks:
            if brk.end > now:
                busy.append(Busy(t.id, None, max(now, brk.start), brk.end, "lunch"))
    return Problem(
        store_id=store_id,
        now=now,
        close=store.close_time,
        jobs=jobs,
        busy=busy,
        techs={t.id: (t.shift.start, t.shift.end, t.shift.breaks) for t in techs},
        bays=[b.id for b in bays if b.id not in pool] + ([POOL] if pool else []),
        pool=pool,
        homes={t.id: _pooled(t.home_bay_id, pool) for t in techs},
        shared={b.id for b in bays if b.type != "general"},
        pins=pins or [],
        forced=forced or {},
        labor_rate=store.labor_rate,
        labor_gp=store.labor_gp_pct,
    )
