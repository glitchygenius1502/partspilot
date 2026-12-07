"""Sourcing ranker: every way to get a short part, priced by what it really costs the shop.

Order of search: superseded stock on our own shelf -> sister stores (shuttle or hot-shot) ->
opt-in network partners (courier) -> vendors (delivery runs, emergency, stock orders), including
aftermarket and reman equivalents where the repair's pay type allows them.
Rank = landed cost + cost of delay, so a cheap part that idles a bay loses to a fast one.
"""

from __future__ import annotations

from collections.abc import Callable

from app.domain.models import (
    Minute,
    NetworkVisibility,
    PartType,
    PayType,
    RepairOrder,
    ROLine,
    SourceKind,
)
from app.domain.sourcing import SourceOption, SourcingResult
from app.engine.atp import atp
from app.engine.fitment import equivalents, interchangeable
from app.engine.impact import Impact, delay_impact, effective_need
from app.engine.logistics import (
    COURIER_BASE,
    COURIER_PER_KM,
    COURIER_PICKUP_MINUTES,
    PICK_MINUTES,
    RUNNER_PER_KM,
    drive_minutes,
    next_shuttle,
    road_km,
)
from app.engine.reservations import reserved_for_line
from app.engine.vendors import carries, quotes
from app.money import WEIGHT as W
from app.money import rupees
from app.sim.world import World
from app.time_fmt import clock, duration

ImpactFn = Callable[[World, RepairOrder, ROLine, Minute, Minute], Impact]
NETWORK_MARKUP = 1.18
FAR_FUTURE = 10_000
CONSENT_FRICTION = 30.0 * W  # advisor call + the chance the customer says no
APPROVAL_FRICTION = 5.0 * W  # a human at the other store has to act
WARRANTY_RECOVERY = 0.9  # warranty reimburses parts near list


def shareable(world: World, store_id: str, part_no: str) -> list[tuple[str, int]]:
    """Units a store can give away without breaking its own promises (superseded stock first)."""
    policy = world.share_policies.get(store_id)
    out: list[tuple[str, int]] = []
    for number in reversed(interchangeable(world, part_no)):
        free = atp(world, store_id, number, world.clock.t)
        free = min(free, atp(world, store_id, number, FAR_FUTURE))
        lot = world.inventory.get((store_id, number))
        keep = lot.safety_stock if (lot and policy and policy.keep_safety_stock) else 0
        give = max(0, min(free, (lot.on_hand if lot else 0)) - keep)
        if give > 0:
            out.append((number, give))
    return out


def visible_to(world: World, supplier_id: str, requester_id: str) -> bool:
    supplier, requester = world.stores[supplier_id], world.stores[requester_id]
    policy = world.share_policies.get(supplier_id)
    if policy is None or policy.share_with == NetworkVisibility.PRIVATE:
        return False
    if supplier.group_id == requester.group_id:
        return True
    return policy.share_with == NetworkVisibility.NETWORK and supplier.visibility == NetworkVisibility.NETWORK


def _pay_policy(pay: PayType, ptype: PartType) -> tuple[bool, str | None, bool]:
    """(allowed, blocked_reason, needs_customer_consent) for a part type on this kind of repair."""
    if ptype == PartType.OEM:
        return True, None, False
    if pay == PayType.WARRANTY:
        return False, "Warranty repairs require genuine OEM parts.", False
    if pay == PayType.CUSTOMER:
        return True, None, True
    return True, None, False


ACTIVE_TRANSFER = {"requested", "pending_approval", "approved", "dispatched"}


def same_part(world: World, a: str, b: str) -> bool:
    """Same need: identical, superseded either way, or an approved equivalent of one another."""
    if a == b or b in interchangeable(world, a) or a in interchangeable(world, b):
        return True
    pa, pb = world.parts.get(a), world.parts.get(b)
    return bool((pa and pa.equivalent_of == b) or (pb and pb.equivalent_of == a))


def in_flight(world: World, ro_id: str, line_id: str, part_no: str | None = None) -> str | None:
    """Plain description of a transfer or order already working on this part (or line, if no part given)."""

    def covers(other: str, substituted_for: str | None = None) -> bool:
        if part_no is None:
            return True
        return same_part(world, part_no, other) or (
            substituted_for is not None and same_part(world, part_no, substituted_for)
        )

    for x in world.transfers.values():
        if x.ro_id == ro_id and x.line_id == line_id and x.status in ACTIVE_TRANSFER and covers(x.part_no):
            store = world.stores[x.from_store].short_name
            state = {
                "requested": "requested",
                "pending_approval": "awaiting approval",
                "approved": f"approved, arrives by {clock(x.ready_p80)}",
                "dispatched": f"on the way, arrives by {clock(x.ready_p80)}",
            }[x.status.value]
            return f"Transfer from {store}: {state}."
    for po in world.purchase_orders.values():
        inbound = world.inbound.get(po.inbound_id)
        if (
            po.ro_id == ro_id
            and po.line_id == line_id
            and inbound
            and inbound.status in ("ordered", "in_transit")
            and covers(po.part_no, po.substituted_for)
        ):
            return f"Ordered from {po.vendor_name}: ETA {clock(inbound.eta_p50)}."
    return None


def find_sources(
    world: World, ro: RepairOrder, line_id: str, part_no: str, now: Minute, impact_fn: ImpactFn = delay_impact
) -> SourcingResult:
    line = next(ln for ln in ro.lines if ln.id == line_id)
    lp = next(p for p in line.parts if p.part_no == part_no)
    part = world.parts[part_no]
    qty = max(1, lp.qty - reserved_for_line(world, ro.id, line.id, part_no))
    need = effective_need(ro, line, now)
    store = world.stores[ro.store_id]
    options: list[SourceOption] = []

    def add(
        kind: SourceKind,
        method: str,
        source_id: str,
        source_name: str,
        number: str,
        available: int,
        p50: Minute,
        p80: Minute,
        unit_cost: float,
        freight: float,
        confidence: float,
        distance: float | None = None,
        notes: list[str] | None = None,
        supplier_approval: bool = False,
    ) -> None:
        p = world.parts[number]
        allowed, blocked, consent = _pay_policy(ro.pay_type, p.type)
        if available < qty:
            allowed, blocked = False, f"Only {available} available; this job needs {qty}."
        impact = impact_fn(world, ro, line, p80, now)
        landed = round(unit_cost * qty + freight, 2)
        if ro.pay_type == PayType.CUSTOMER:
            billable = p.list_price * qty
        elif ro.pay_type == PayType.WARRANTY:
            billable = p.list_price * qty * WARRANTY_RECOVERY
        else:
            billable = 0.0
        friction = (CONSENT_FRICTION if consent else 0.0) + (APPROVAL_FRICTION if supplier_approval else 0.0)
        gp = round(billable - landed, 2)
        options.append(
            SourceOption(
                id=f"{kind.value}:{source_id}:{method}:{number}",
                kind=kind,
                method=method,
                source_id=source_id,
                source_name=source_name,
                part_no=number,
                part_type=p.type,
                brand=p.brand,
                qty=qty,
                available_qty=available,
                ready_p50=p50,
                ready_p80=p80,
                unit_cost=round(unit_cost, 2),
                freight=round(freight, 2),
                landed_cost=landed,
                billable=round(billable, 2),
                parts_gp=gp,
                delay_minutes=impact.delay_minutes,
                delay_cost=impact.cost,
                friction=friction,
                net_value=round(gp - impact.cost - friction, 2),
                confidence=round(confidence, 3),
                distance_km=distance,
                allowed=allowed,
                blocked_reason=blocked,
                needs_consent=consent,
                needs_supplier_approval=supplier_approval,
                notes=[*(notes or []), *impact.notes],
            )
        )

    # 1. Superseded numbers already on our shelf.
    for number in interchangeable(world, part_no)[1:]:
        free = atp(world, ro.store_id, number, need)
        if free > 0:
            add(
                SourceKind.OWN_SHELF,
                "superseded",
                ro.store_id,
                f"{store.short_name} shelf",
                number,
                free,
                now,
                now + 5,
                world.parts[number].cost,
                0.0,
                0.97,
                notes=["Superseded number, fully interchangeable."],
            )

    # 2-3. Other stores: sister stores in the group, then opt-in network partners.
    for other in world.stores.values():
        if other.id == ro.store_id or not visible_to(world, other.id, ro.store_id):
            continue
        give = shareable(world, other.id, part_no)
        total = sum(q for _, q in give)
        if total <= 0:
            continue
        number = give[0][0]
        km = road_km(other, store)
        drive = drive_minutes(km)
        policy = world.share_policies[other.id]
        value = world.parts[number].cost * qty
        approval = value > policy.auto_approve_limit
        approval_note = (
            f"Needs {policy.approver_name}'s approval (over {rupees(policy.auto_approve_limit)})."
            if approval
            else f"Within {other.short_name}'s auto-approve limit."
        )
        if other.group_id == store.group_id:
            slot = next_shuttle(policy.shuttle_times, now)
            if slot is not None:
                add(
                    SourceKind.SISTER_STORE,
                    "shuttle",
                    other.id,
                    other.short_name,
                    number,
                    total,
                    slot + drive,
                    slot + drive + 10,
                    world.parts[number].cost,
                    0.0,
                    0.97,
                    km,
                    [f"Group shuttle leaves {other.short_name} at {clock(slot)}.", approval_note],
                    approval,
                )
            leave = now + PICK_MINUTES
            add(
                SourceKind.SISTER_STORE,
                "hot_shot",
                other.id,
                other.short_name,
                number,
                total,
                leave + drive,
                leave + drive + 10,
                world.parts[number].cost,
                policy.hot_shot_fee + km * 2 * RUNNER_PER_KM,
                0.98,
                km,
                [f"Driver leaves {other.short_name} at {clock(leave)}.", approval_note],
                approval,
            )
        else:
            leave = now + COURIER_PICKUP_MINUTES
            arrive = leave + round(drive * 1.1)
            add(
                SourceKind.NETWORK_STORE,
                "courier",
                other.id,
                f"{other.name} (network)",
                number,
                total,
                arrive,
                arrive + 20,
                world.parts[number].cost * NETWORK_MARKUP,
                COURIER_BASE + km * COURIER_PER_KM,
                0.93,
                km,
                ["Dealer-to-dealer sale over the Tekion parts network.", approval_note],
                approval,
            )

    # 4. Vendors: the OEM number, and equivalents where the pay type allows.
    candidates = [part_no, *equivalents(world, part_no)]
    for vendor in world.vendors.values():
        if ro.store_id not in vendor.serves_store_ids:
            continue
        for number in candidates:
            p = world.parts[number]
            if not carries(vendor, p):
                continue
            for q in quotes(vendor, p, now):
                kind = SourceKind.OEM if vendor.type == "oem" else SourceKind.VENDOR
                add(
                    kind,
                    q.method,
                    vendor.id,
                    vendor.name,
                    number,
                    99,
                    q.ready_p50,
                    q.ready_p80,
                    q.unit_cost,
                    q.freight,
                    q.reliability,
                    notes=[q.note],
                )

    options.sort(key=lambda o: (not o.allowed, -o.net_value, o.ready_p80, -o.confidence))
    for i, o in enumerate(options, start=1):
        o.rank = i
    best = next((o for o in options if o.allowed), None)
    return SourcingResult(
        ro_id=ro.id,
        ro_number=ro.number,
        line_id=line.id,
        part_no=part_no,
        part_class=part.part_class,
        description=part.description,
        qty=qty,
        need_by=need,
        options=options,
        recommended_id=best.id if best else None,
        summary=summarize(best, options, need),
        generated_at=now,
        in_flight=in_flight(world, ro.id, line.id, part_no),
    )


def summarize(best: SourceOption | None, options: list[SourceOption], need: Minute) -> str:
    """Why this source: when it's ready against the need, and what the next best one costs."""
    if best is None:
        return "No allowed source can supply this part today."
    on_time = (
        "in time for the job"
        if best.ready_p80 <= need
        else f"{duration(best.ready_p80 - need)} after it's needed"
    )
    how = {
        "shuttle": "on the group shuttle",
        "hot_shot": "by hot-shot driver",
        "courier": "by courier",
        "delivery_run": "on the next delivery run",
        "emergency": "as an emergency order",
        "stock_order": "on tomorrow's stock order",
        "superseded": "from superseded stock",
    }[best.method]
    text = f"{best.source_name} {how}: ready {clock(best.ready_p80)}, {on_time}."
    runner_up = next((o for o in options if o.allowed and o is not best), None)
    if runner_up is not None:
        why = []
        if runner_up.delay_cost > best.delay_cost + 1:
            why.append(f"{rupees(runner_up.delay_cost - best.delay_cost)} more in delay")
        if runner_up.parts_gp < best.parts_gp - 1:
            why.append(f"{rupees(best.parts_gp - runner_up.parts_gp)} less parts margin")
        if runner_up.needs_consent and not best.needs_consent:
            why.append("needs the customer's OK for a non-OEM part")
        if runner_up.landed_cost > best.landed_cost + 1 and not why:
            why.append(f"{rupees(runner_up.landed_cost - best.landed_cost)} more to get here")
        if why:
            label = runner_up.source_name + (" (aftermarket)" if runner_up.part_type != "oem" else "")
            text += f" Next best, {label}: " + ", ".join(why) + "."
    return text
