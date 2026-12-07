"""The Downtown lot for the demo day: new and used inventory with its own seeded RNG.

It is generated after the day itself, from a separate random stream and without touching the
world's id counters, so adding the lot changes nothing about the demo day's repair orders, stock
or plans. The used units already in today's recon queue (I-1021..I-1023) and the sold new units
waiting for delivery prep (I-3301..I-3303) are on the lot too, linked to their repair orders.
"""

from __future__ import annotations

import random
from typing import Literal

from app.data.catalog import PLATFORMS
from app.data.vin import make_vin
from app.domain.lot import ZONES, LotNote, LotStatus, LotUnit
from app.sim.world import World

COLORS = [
    "Super White",
    "Midnight Black",
    "Celestial Silver",
    "Wind Chill Pearl",
    "Supersonic Red",
    "Blueprint",
    "Magnetic Gray",
    "Lunar Rock",
    "Cavalry Blue",
]
TRIMS = {
    "Camry": ["LE", "SE", "XSE"],
    "Corolla": ["LE", "SE"],
    "RAV4": ["LE", "XLE", "Limited"],
    "Highlander": ["XLE", "Limited"],
    "Tacoma": ["SR5", "TRD Off-Road"],
    "Prius": ["LE", "XLE"],
    "Sienna": ["LE", "XSE"],
    "bZ4X": ["XLE", "Limited"],
}
NEW_UNITS = 21
USED_UNITS = 30
# A few honest problems for the walk to find: cars nobody has laid eyes on in a while.
NOT_SEEN = {"U2412": 9, "U2425": 12, "N1108": 8}


def _spots(zone: str, rng: random.Random) -> list[tuple[int, int]]:
    _, rows, per_row = ZONES[zone]
    spots = [(r, s) for r in range(1, rows + 1) for s in range(1, per_row + 1)]
    rng.shuffle(spots)
    return spots


def build_lot(world: World, seed: int, store_id: str = "downtown") -> dict[str, LotUnit]:
    rng = random.Random(f"lot:{seed}")
    lot: dict[str, LotUnit] = {}
    plats = [p for p in PLATFORMS.values()]
    weights = [p.popularity for p in plats]
    spots = {"A": _spots("A", rng), "B": _spots("B", rng)}
    taken: set[str] = set(world.vehicles)

    def vin(model: str, year: int) -> str:
        v = make_vin(model, year, rng)
        while v in taken:
            v = make_vin(model, year, rng)
        taken.add(v)
        return v

    # Units that already have work today: link them to their repair orders.
    linked: dict[str, str] = {}  # stock no -> ro id
    for ro in world.ros_for(store_id):
        if not ro.is_flex:
            continue
        veh = world.vehicles.get(ro.vehicle_vin)
        if veh is None:
            continue
        kind: Literal["new", "used"]
        zone: Literal["A", "B"]
        if ro.lines and ro.lines[0].op_code == "RECON":
            stock = f"U{ro.number.split('-')[-1]}"
            kind, status, zone = "used", LotStatus.NEEDS_RECON, "B"
        else:
            stock = f"N{ro.number.split('-')[-1]}"
            kind, status, zone = "new", LotStatus.SOLD, "A"
        plat = next(
            (p for p in PLATFORMS.values() if p.model == veh.model and p.engine == veh.engine), plats[0]
        )
        row, spot = spots[zone].pop()
        lot[stock] = LotUnit(
            stock_no=stock,
            vin=veh.vin,
            year=veh.year,
            make=veh.make,
            model=veh.model,
            trim=veh.trim,
            color=rng.choice(COLORS),
            kind=kind,
            platform_id=plat.id,
            mileage=veh.mileage,
            zone=zone,
            row=row,
            spot=spot,
            status=status,
            days_on_lot=rng.randint(1, 4) if kind == "used" else rng.randint(2, 20),
            seen_days_ago=0 if kind == "used" else rng.randint(0, 2),
            recon_ro_id=ro.id,
        )
        linked[stock] = ro.id

    def add(kind: Literal["new", "used"], n: int) -> None:
        zone: Literal["A", "B"] = "A" if kind == "new" else "B"
        prefix, base = ("N", 1101) if kind == "new" else ("U", 2401)
        made = 0
        k = 0
        while made < n and spots[zone]:
            stock = f"{prefix}{base + k}"
            k += 1
            if stock in lot:
                continue
            plat = rng.choices(plats, weights)[0]
            year = plat.year_to if kind == "new" else rng.randint(plat.year_from, plat.year_to - 1)
            row, spot = spots[zone].pop()
            roll = rng.random()
            if kind == "new":
                status = LotStatus.SOLD if roll < 0.08 else LotStatus.FRONT_LINE
                km = round(rng.randint(3, 25) * 1.609344)  # drawn as before, read in km
                days = rng.randint(1, 75)
            else:
                status = (
                    LotStatus.HOLD
                    if roll < 0.07
                    else LotStatus.NEEDS_RECON
                    if roll < 0.2
                    else LotStatus.FRONT_LINE
                )
                km = round(rng.randint(14_000, 78_000) * 1.609344)
                days = rng.randint(3, 60) if status == LotStatus.FRONT_LINE else rng.randint(2, 12)
            lot[stock] = LotUnit(
                stock_no=stock,
                vin=vin(plat.model, year),
                year=year,
                make=plat.make,
                model=plat.model,
                trim=rng.choice(TRIMS.get(plat.model, ["LE"])),
                color=rng.choice(COLORS),
                kind=kind,
                platform_id=plat.id,
                mileage=km,
                zone=zone,
                row=row,
                spot=spot,
                status=status,
                days_on_lot=days,
                seen_days_ago=NOT_SEEN.get(stock, rng.choice([0, 0, 1, 1, 2, 3, 4])),
                seen_by="Jordan Lee",
            )
            made += 1

    add("new", NEW_UNITS - sum(1 for u in lot.values() if u.kind == "new"))
    add("used", USED_UNITS - sum(1 for u in lot.values() if u.kind == "used"))
    if "U2404" in lot:  # one obvious finding from yesterday's walk, waiting to be turned into work
        lot["U2404"].status = LotStatus.NEEDS_RECON
        lot["U2404"].notes.append(
            LotNote(t=-60, by="Jordan Lee", text="Wipers streak; cabin filter is filthy.")
        )
    return lot


def lot_log_start(lot: dict[str, LotUnit]) -> list[LotNote]:
    """Yesterday's last entries, so the log isn't empty at 7:45."""
    out: list[LotNote] = []
    for u in lot.values():
        out += [LotNote(t=n.t, by=n.by, text=f"{u.stock_no}: {n.text}") for n in u.notes]
    return out
