"""Service catalog for a Toyota-franchise dealer group: platforms, op codes, parts, vendors.

Part numbers follow Toyota's 5-5 format with real category prefixes (e.g. 04465 = front pads) and
fictional suffixes. Aftermarket and reman brands are fictional. Everything is deterministic.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.models import (
    BayType,
    BomItem,
    Cert,
    FitmentKey,
    OpCode,
    Part,
    PartType,
    TechLevel,
    Vendor,
    VendorType,
)

# --- Platforms (fitment groups) ------------------------------------------------------------------


@dataclass(frozen=True)
class Platform:
    id: str
    make: str
    model: str
    year_from: int
    year_to: int
    engine: str
    code: str  # two-character code used in part-number suffixes
    powertrain: str  # ice | hybrid | ev
    popularity: float  # share of service traffic


PLATFORMS: dict[str, Platform] = {
    p.id: p
    for p in [
        Platform("camry25", "Toyota", "Camry", 2018, 2024, "2.5L I4", "06", "ice", 0.20),
        Platform("camry35", "Toyota", "Camry", 2018, 2024, "3.5L V6", "07", "ice", 0.03),
        Platform("corolla20", "Toyota", "Corolla", 2019, 2024, "2.0L I4", "12", "ice", 0.15),
        Platform("rav4_25", "Toyota", "RAV4", 2019, 2024, "2.5L I4", "42", "ice", 0.19),
        Platform("rav4h", "Toyota", "RAV4", 2019, 2024, "2.5L Hybrid", "43", "hybrid", 0.07),
        Platform("highlander35", "Toyota", "Highlander", 2020, 2023, "3.5L V6", "48", "ice", 0.10),
        Platform("tacoma35", "Toyota", "Tacoma", 2016, 2023, "3.5L V6", "04", "ice", 0.09),
        Platform("prius18", "Toyota", "Prius", 2016, 2022, "1.8L Hybrid", "47", "hybrid", 0.06),
        Platform("sienna25h", "Toyota", "Sienna", 2021, 2024, "2.5L Hybrid", "45", "hybrid", 0.06),
        Platform("bz4x", "Toyota", "bZ4X", 2023, 2025, "Electric", "EV", "ev", 0.05),
    ]
}


def platform_for(make: str, model: str, year: int, engine: str) -> Platform | None:
    for p in PLATFORMS.values():
        if p.make == make and p.model == model and p.engine == engine and p.year_from <= year <= p.year_to:
            return p
    return None


# --- Part classes --------------------------------------------------------------------------------
# share: how part numbers are shared across platforms.
#   engine   one number per engine (oil filter, water pump...)
#   model    one number per model (brakes, cabin filter...)
#   platform one number per platform (alternator, struts...)
#   universal a single number for everyone (fluids)
# applies: which powertrains use the class.  velocity: stocking behaviour (fast|medium|slow|bulk).
# bulk = dispensed from shop tanks/drums (oil, coolant, ATF, brake fluid): effectively never short.


@dataclass(frozen=True)
class PartClass:
    id: str
    prefix: str
    description: str
    cost: float
    markup: float
    share: str
    applies: tuple[str, ...]
    velocity: str
    zone: str
    equivalent: str | None = None  # aftermarket | reman | None


ICE = ("ice", "hybrid")
ALL = ("ice", "hybrid", "ev")

PART_CLASSES: dict[str, PartClass] = {
    c.id: c
    for c in [
        PartClass(
            "oil_filter", "90915", "Oil filter", 240.0, 1.25, "engine", ICE, "fast", "A", "aftermarket"
        ),
        PartClass(
            "engine_oil", "00279", "Engine oil 0W-20 (litre)", 520.0, 1.25, "universal", ICE, "bulk", "G"
        ),
        PartClass(
            "air_filter", "17801", "Engine air filter", 560.0, 1.25, "engine", ICE, "fast", "A", "aftermarket"
        ),
        PartClass(
            "cabin_filter", "87139", "Cabin air filter", 480.0, 1.25, "model", ALL, "fast", "A", "aftermarket"
        ),
        PartClass(
            "wiper_blade", "85222", "Wiper blade", 400.0, 1.25, "model", ALL, "fast", "A", "aftermarket"
        ),
        PartClass(
            "front_pads",
            "04465",
            "Front brake pad set",
            2800.0,
            1.25,
            "model",
            ALL,
            "fast",
            "B",
            "aftermarket",
        ),
        PartClass(
            "rear_pads",
            "04466",
            "Rear brake pad set",
            2240.0,
            1.25,
            "model",
            ALL,
            "medium",
            "B",
            "aftermarket",
        ),
        PartClass(
            "front_rotor",
            "43512",
            "Front brake rotor",
            2800.0,
            1.25,
            "model",
            ALL,
            "medium",
            "B",
            "aftermarket",
        ),
        PartClass(
            "rear_rotor",
            "42431",
            "Rear brake rotor",
            2400.0,
            1.25,
            "model",
            ALL,
            "medium",
            "B",
            "aftermarket",
        ),
        PartClass(
            "brake_caliper", "47750", "Front brake caliper", 6800.0, 1.25, "model", ALL, "slow", "B", "reman"
        ),
        PartClass(
            "brake_fluid", "08823", "Brake fluid DOT 3 (litre)", 360.0, 1.25, "universal", ALL, "bulk", "G"
        ),
        PartClass(
            "coolant", "00272", "Super long life coolant (litre)", 440.0, 1.25, "universal", ICE, "bulk", "G"
        ),
        PartClass(
            "ev_coolant",
            "08889",
            "EV battery coolant (litre)",
            720.0,
            1.25,
            "universal",
            ("ev",),
            "bulk",
            "G",
        ),
        PartClass("atf", "00289", "ATF WS (litre)", 600.0, 1.25, "universal", ICE, "bulk", "G"),
        PartClass(
            "refrigerant",
            "08850",
            "A/C refrigerant R-1234yf (can)",
            2000.0,
            1.25,
            "universal",
            ALL,
            "medium",
            "G",
        ),
        PartClass(
            "battery_12v", "28800", "12V battery", 6000.0, 1.25, "model", ICE, "medium", "C", "aftermarket"
        ),
        PartClass(
            "aux_battery_ev",
            "28801",
            "12V auxiliary battery (EV)",
            7200.0,
            1.25,
            "platform",
            ("ev",),
            "slow",
            "F",
        ),
        PartClass(
            "spark_plug",
            "90919",
            "Spark plug (iridium)",
            720.0,
            1.25,
            "engine",
            ICE,
            "medium",
            "C",
            "aftermarket",
        ),
        PartClass(
            "ignition_coil",
            "90080",
            "Ignition coil",
            2800.0,
            1.25,
            "engine",
            ICE,
            "medium",
            "C",
            "aftermarket",
        ),
        PartClass(
            "serp_belt", "90916", "Serpentine belt", 1440.0, 1.25, "engine", ICE, "medium", "D", "aftermarket"
        ),
        PartClass(
            "water_pump",
            "16100",
            "Water pump assembly",
            5200.0,
            1.25,
            "engine",
            ICE,
            "slow",
            "D",
            "aftermarket",
        ),
        PartClass(
            "thermostat",
            "16031",
            "Thermostat with gasket",
            1440.0,
            1.25,
            "engine",
            ICE,
            "slow",
            "D",
            "aftermarket",
        ),
        PartClass("alternator", "27060", "Alternator", 14400.0, 1.25, "platform", ICE, "slow", "C", "reman"),
        PartClass(
            "starter", "28100", "Starter motor", 11200.0, 1.25, "platform", ("ice",), "slow", "C", "reman"
        ),
        PartClass(
            "o2_sensor", "89465", "Oxygen sensor", 4400.0, 1.25, "engine", ICE, "slow", "C", "aftermarket"
        ),
        PartClass(
            "valve_cover_gasket", "11213", "Valve cover gasket set", 1440.0, 1.25, "engine", ICE, "slow", "D"
        ),
        PartClass(
            "front_strut",
            "48510",
            "Front strut assembly",
            7200.0,
            1.25,
            "platform",
            ALL,
            "slow",
            "E",
            "aftermarket",
        ),
        PartClass(
            "tie_rod_end",
            "45046",
            "Outer tie rod end",
            1760.0,
            1.25,
            "model",
            ALL,
            "slow",
            "E",
            "aftermarket",
        ),
        PartClass(
            "hub_bearing",
            "43550",
            "Front hub and bearing",
            5200.0,
            1.25,
            "platform",
            ALL,
            "slow",
            "E",
            "aftermarket",
        ),
        PartClass(
            "tpms_sensor",
            "42607",
            "TPMS sensor",
            2800.0,
            1.25,
            "universal",
            ALL,
            "medium",
            "E",
            "aftermarket",
        ),
        PartClass(
            "ac_compressor", "88320", "A/C compressor", 25600.0, 1.25, "platform", ALL, "slow", "D", "reman"
        ),
        PartClass("fuel_pump", "23220", "Fuel pump module", 9600.0, 1.25, "platform", ICE, "slow", "D"),
        PartClass(
            "airbag_inflator", "73970", "Passenger airbag inflator", 0.0, 1.25, "model", ALL, "slow", "C"
        ),
        PartClass(
            "inverter_pump",
            "G9020",
            "Inverter coolant pump",
            12000.0,
            1.25,
            "platform",
            ("ev", "hybrid"),
            "slow",
            "F",
        ),
        PartClass(
            "hv_battery_fan",
            "G9230",
            "HV battery cooling fan",
            6800.0,
            1.25,
            "platform",
            ("hybrid",),
            "slow",
            "F",
        ),
    ]
}

# Parts whose current number supersedes an older one (old stock is fully interchangeable).
SUPERSESSIONS: set[tuple[str, str]] = {
    ("front_pads", "Camry"),
    ("cabin_filter", "RAV4"),
    ("front_rotor", "Corolla"),
    ("alternator", "highlander35"),
    ("hub_bearing", "tacoma35"),
}

AFTERMARKET_BRANDS = {
    "B": ("StopWell", "SW"),
    "A": ("AeroFlo", "AF"),
    "C": ("PowerCell", "PC"),
    "D": ("RoadMax", "RM"),
    "E": ("RoadMax", "RM"),
}
REMAN_BRAND = ("VoltCore Reman", "VC")

_MODEL_CODES = {
    "Camry": "06",
    "Corolla": "12",
    "RAV4": "42",
    "Highlander": "48",
    "Tacoma": "04",
    "Prius": "47",
    "Sienna": "45",
    "bZ4X": "EV",
}
_ENGINE_CODES = {"2.5L I4": "25", "3.5L V6": "35", "2.0L I4": "20", "2.5L Hybrid": "H5", "1.8L Hybrid": "H8"}


def _share_key(pc: PartClass, p: Platform) -> tuple[str, str]:
    if pc.share == "universal":
        return ("U", "00")
    if pc.share == "engine":
        return ("E", _ENGINE_CODES.get(p.engine, p.code))
    if pc.share == "model":
        return ("M", _MODEL_CODES[p.model])
    return ("P", p.code)


def _members(pc: PartClass, key: tuple[str, str]) -> list[Platform]:
    return [p for p in PLATFORMS.values() if p.powertrain in pc.applies and _share_key(pc, p) == key]


def build_parts() -> dict[str, Part]:
    parts: dict[str, Part] = {}
    for idx, pc in enumerate(PART_CLASSES.values()):
        seen: set[tuple[str, str]] = set()
        for p in PLATFORMS.values():
            if p.powertrain not in pc.applies:
                continue
            key = _share_key(pc, p)
            if key in seen:
                continue
            seen.add(key)
            members = _members(pc, key)
            fits = [
                FitmentKey(
                    make=m.make, model=m.model, year_from=m.year_from, year_to=m.year_to, engine=m.engine
                )
                for m in members
            ]
            code = key[1]
            serial = 100 + (idx * 7) % 90
            part_no = f"{pc.prefix}-{code}{serial:03d}"
            cost = round(pc.cost * (1 + 0.04 * (sum(map(ord, code)) % 7)), 2)
            price = round(cost * pc.markup, 2) if cost else 0.0
            members_models = {m.model for m in members}
            superseded = any(
                (pc.id, tag) in SUPERSESSIONS for tag in {*members_models, *(m.id for m in members)}
            )
            old_no = f"{pc.prefix}-{code}{serial - 30:03d}" if superseded else None
            warranty = pc.id in {"airbag_inflator", "fuel_pump"}
            parts[part_no] = Part(
                part_no=part_no,
                part_class=pc.id,
                description=pc.description,
                type=PartType.OEM,
                brand="Toyota Genuine",
                fits=fits,
                supersedes=old_no,
                cost=cost,
                list_price=price,
                warranty_eligible=True,
            )
            if old_no:
                parts[old_no] = Part(
                    part_no=old_no,
                    part_class=pc.id,
                    description=f"{pc.description} (superseded)",
                    type=PartType.OEM,
                    brand="Toyota Genuine",
                    fits=fits,
                    superseded_by=part_no,
                    cost=cost,
                    list_price=price,
                    warranty_eligible=True,
                )
            if pc.equivalent and not warranty:
                if pc.equivalent == "reman":
                    brand, tag = REMAN_BRAND
                    ptype, factor = PartType.REMAN, 0.58
                else:
                    brand, tag = AFTERMARKET_BRANDS[pc.zone]
                    ptype, factor = PartType.AFTERMARKET, 0.72
                eq_no = f"{tag}-{pc.prefix[-3:]}{code}{serial % 10}"
                parts[eq_no] = Part(
                    part_no=eq_no,
                    part_class=pc.id,
                    description=f"{pc.description} ({brand})",
                    type=ptype,
                    brand=brand,
                    fits=fits,
                    equivalent_of=part_no,
                    cost=round(cost * factor, 2),
                    list_price=round(price * factor, 2),
                    warranty_eligible=False,
                )
    return parts


# --- Op codes ------------------------------------------------------------------------------------

G, X, AL, EV = BayType.GENERAL, BayType.EXPRESS, BayType.ALIGNMENT, BayType.EV_HV
A, B, C = TechLevel.A, TechLevel.B, TechLevel.C


def _op(
    code: str,
    desc: str,
    hours: float,
    bays: list[BayType],
    level: TechLevel,
    bom: list[tuple[str, int]],
    category: str,
    certs: list[Cert] | None = None,
) -> OpCode:
    return OpCode(
        code=code,
        description=desc,
        flat_rate_hours=hours,
        bay_types=bays,
        min_level=level,
        required_certs=certs or [],
        bom=[BomItem(part_class=c, qty=q) for c, q in bom],
        category=category,
    )


OP_CODES: dict[str, OpCode] = {
    o.code: o
    for o in [
        # Maintenance
        _op(
            "OIL-SYN",
            "Synthetic oil and filter service",
            0.5,
            [X, G],
            C,
            [("oil_filter", 1), ("engine_oil", 5)],
            "maintenance",
        ),
        _op("TIRE-ROT", "Tire rotation", 0.4, [X, G], C, [], "maintenance"),
        _op("MPI", "Multi-point inspection", 0.3, [X, G], C, [], "maintenance"),
        _op("AIR-FLT", "Engine air filter replacement", 0.2, [X, G], C, [("air_filter", 1)], "maintenance"),
        _op("CAB-FLT", "Cabin air filter replacement", 0.3, [X, G], C, [("cabin_filter", 1)], "maintenance"),
        _op("WIPER", "Wiper blade replacement", 0.2, [X, G], C, [("wiper_blade", 2)], "maintenance"),
        _op("BATT-12V", "12V battery replacement", 0.4, [X, G], C, [("battery_12v", 1)], "electrical"),
        _op("BRK-FLUID", "Brake fluid exchange", 0.8, [X, G], C, [("brake_fluid", 2)], "maintenance"),
        _op("COOL-FLUSH", "Engine coolant exchange", 1.0, [G], C, [("coolant", 2)], "maintenance"),
        _op("ATF-SVC", "Automatic transmission fluid service", 1.2, [G], B, [("atf", 4)], "maintenance"),
        _op("SPARK", "Spark plug replacement", 1.1, [G], B, [("spark_plug", 4)], "maintenance"),
        _op("SERP-BELT", "Serpentine belt replacement", 0.6, [G], C, [("serp_belt", 1)], "maintenance"),
        _op(
            "MAINT-30K",
            "50,000 km service",
            1.5,
            [G, X],
            C,
            [("oil_filter", 1), ("engine_oil", 5), ("air_filter", 1), ("cabin_filter", 1)],
            "maintenance",
        ),
        _op(
            "MAINT-60K",
            "1,00,000 km service",
            2.4,
            [G],
            B,
            [
                ("oil_filter", 1),
                ("engine_oil", 5),
                ("air_filter", 1),
                ("cabin_filter", 1),
                ("brake_fluid", 2),
            ],
            "maintenance",
        ),
        # Brakes
        _op("BRK-INSP", "Brake inspection", 0.4, [G, X], C, [], "brakes"),
        _op("BRK-F-PADS", "Front brake pads", 1.2, [G], B, [("front_pads", 1)], "brakes"),
        _op(
            "BRK-F-PR",
            "Front brake pads and rotors",
            1.8,
            [G],
            B,
            [("front_pads", 1), ("front_rotor", 2)],
            "brakes",
        ),
        _op(
            "BRK-R-PR",
            "Rear brake pads and rotors",
            1.7,
            [G],
            B,
            [("rear_pads", 1), ("rear_rotor", 2)],
            "brakes",
        ),
        _op(
            "BRK-CAL",
            "Front brake caliper replacement",
            1.4,
            [G],
            B,
            [("brake_caliper", 1), ("brake_fluid", 1)],
            "brakes",
        ),
        # Steering and suspension
        _op("ALIGN-4W", "Four-wheel alignment", 1.0, [AL], B, [], "steering", [Cert.ALIGNMENT]),
        _op("STRUT-F", "Front strut assemblies (pair)", 2.5, [G], B, [("front_strut", 2)], "steering"),
        _op("TIE-ROD", "Outer tie rod end", 1.2, [G], B, [("tie_rod_end", 1)], "steering"),
        _op("WHL-BRG", "Front hub and bearing", 1.6, [G], B, [("hub_bearing", 1)], "steering"),
        _op("TPMS", "TPMS sensor replacement", 0.5, [G, X], C, [("tpms_sensor", 1)], "steering"),
        # Engine, cooling, electrical
        _op("DIAG", "Diagnostic: check engine light", 1.0, [G], B, [], "diagnostic"),
        _op(
            "WATER-PUMP", "Water pump replacement", 3.2, [G], B, [("water_pump", 1), ("coolant", 2)], "engine"
        ),
        _op(
            "THERMOSTAT", "Thermostat replacement", 1.3, [G], B, [("thermostat", 1), ("coolant", 1)], "engine"
        ),
        _op("ALTERNATOR", "Alternator replacement", 1.8, [G], B, [("alternator", 1)], "electrical"),
        _op("STARTER", "Starter replacement", 1.6, [G], B, [("starter", 1)], "electrical"),
        _op("IGN-COIL", "Ignition coil replacement", 0.6, [G], C, [("ignition_coil", 1)], "engine"),
        _op("O2-SENSOR", "Oxygen sensor replacement", 0.8, [G], B, [("o2_sensor", 1)], "engine"),
        _op("VALVE-COVER", "Valve cover gasket", 2.0, [G], B, [("valve_cover_gasket", 1)], "engine"),
        # HVAC
        _op("AC-RECHARGE", "A/C evacuate and recharge", 1.0, [G], B, [("refrigerant", 1)], "hvac"),
        _op(
            "AC-COMP",
            "A/C compressor replacement",
            3.5,
            [G],
            A,
            [("ac_compressor", 1), ("refrigerant", 1)],
            "hvac",
        ),
        # Hybrid and EV
        _op("EV-COOL", "EV battery coolant service", 1.5, [EV], B, [("ev_coolant", 2)], "ev", [Cert.EV]),
        _op("EV-12V", "EV auxiliary 12V battery", 0.6, [EV, G], B, [("aux_battery_ev", 1)], "ev", [Cert.EV]),
        _op(
            "EV-INV-PUMP",
            "Inverter coolant pump replacement",
            2.2,
            [EV],
            A,
            [("inverter_pump", 1), ("ev_coolant", 1)],
            "ev",
            [Cert.EV],
        ),
        _op(
            "HYB-FAN",
            "HV battery cooling fan replacement",
            1.0,
            [EV, G],
            B,
            [("hv_battery_fan", 1)],
            "ev",
            [Cert.EV],
        ),
        # Campaigns (warranty)
        _op("RCL-FUEL", "Recall: fuel pump module", 2.6, [G], B, [("fuel_pump", 1)], "recall"),
        _op(
            "RCL-AIRBAG", "Recall: passenger airbag inflator", 1.0, [G], B, [("airbag_inflator", 1)], "recall"
        ),
        # Internal (flex) work
        _op("PDI", "New vehicle pre-delivery inspection", 1.0, [G, X], C, [], "internal"),
        _op(
            "RECON",
            "Used vehicle reconditioning",
            2.0,
            [G],
            B,
            [("oil_filter", 1), ("engine_oil", 5), ("wiper_blade", 2)],
            "internal",
        ),
    ]
}

# Op codes that leave the vehicle immobile on the lift once started (it can't be moved aside).
IMMOBILIZING_OPS = {
    "WATER-PUMP",
    "WHL-BRG",
    "STRUT-F",
    "AC-COMP",
    "EV-INV-PUMP",
    "VALVE-COVER",
    "BRK-CAL",
    "THERMOSTAT",
    "STARTER",
    "ALTERNATOR",
}


# --- Vendors -------------------------------------------------------------------------------------

VENDORS: dict[str, Vendor] = {
    v.id: v
    for v in [
        Vendor(
            id="v-toyota-pdc",
            name="Toyota Parts Distribution Center",
            type=VendorType.OEM,
            delivery_runs=[420],
            stock_order_cutoff=840,
            next_day_arrival=420,
            emergency_surcharge=500.0,
            emergency_lead_minutes=330,
            lateness_mu=0.02,
            lateness_sigma=0.25,
            serves_store_ids=["downtown", "northgate", "westside"],
        ),
        Vendor(
            id="v-lonestar",
            name="Lone Star Toyota Wholesale",
            type=VendorType.OEM,
            delivery_runs=[840, 1020],
            run_lead_minutes=150,
            lateness_mu=0.08,
            lateness_sigma=0.35,
            serves_store_ids=["downtown", "northgate", "westside"],
        ),
        Vendor(
            id="v-metro",
            name="Metro Auto Parts",
            type=VendorType.AFTERMARKET,
            delivery_runs=[600, 780, 960],
            run_lead_minutes=90,
            lateness_mu=0.05,
            lateness_sigma=0.25,
            serves_store_ids=["downtown", "northgate", "westside"],
        ),
        Vendor(
            id="v-quickparts",
            name="QuickParts Express",
            type=VendorType.AFTERMARKET,
            delivery_runs=[660, 900],
            run_lead_minutes=60,
            lateness_mu=0.20,
            lateness_sigma=0.60,
            serves_store_ids=["downtown", "westside"],
        ),
    ]
}
