"""Static shape of the Summit Auto Group: stores, bays and technicians.

The scenario generator (M1) layers vehicles, customers, catalog, inventory and the day's work on top.
"""

from __future__ import annotations

from app.domain.models import (
    Bay,
    BayType,
    Cert,
    Interval,
    NetworkVisibility,
    Shift,
    Store,
    TechLevel,
    Technician,
)
from app.domain.sourcing import SharePolicy

STORES: list[Store] = [
    Store(
        id="downtown",
        name="Summit Auto Downtown",
        short_name="Downtown",
        city="Austin, TX",
        lat=30.2672,
        lng=-97.7431,
        is_main=True,
        visibility=NetworkVisibility.NETWORK,
    ),
    Store(
        id="northgate",
        name="Summit Auto Northgate",
        short_name="Northgate",
        city="Austin, TX",
        lat=30.3790,
        lng=-97.7198,
        visibility=NetworkVisibility.NETWORK,
    ),
    Store(
        id="westside",
        name="Summit Auto Westside",
        short_name="Westside",
        city="Austin, TX",
        lat=30.2960,
        lng=-97.9620,
        visibility=NetworkVisibility.GROUP,
    ),
    # Opt-in Tekion parts network partners: other dealers, outside the group, sharing surplus stock.
    Store(
        id="roundrock",
        name="Round Rock Toyota",
        short_name="Round Rock",
        city="Round Rock, TX",
        lat=30.5083,
        lng=-97.6789,
        visibility=NetworkVisibility.NETWORK,
        group_id="network",
    ),
    Store(
        id="hillcountry",
        name="Hill Country Toyota",
        short_name="Hill Country",
        city="Dripping Springs, TX",
        lat=30.1902,
        lng=-98.0867,
        visibility=NetworkVisibility.NETWORK,
        group_id="network",
    ),
]

SHARE_POLICIES: list[SharePolicy] = [
    SharePolicy(
        store_id="downtown",
        share_with=NetworkVisibility.NETWORK,
        auto_approve_limit=10000.0,
        approver_name="Downtown parts desk",
    ),
    SharePolicy(
        store_id="northgate",
        share_with=NetworkVisibility.NETWORK,
        auto_approve_limit=2000.0,
        approver_name="Nora Chen",
    ),
    SharePolicy(
        store_id="westside",
        share_with=NetworkVisibility.GROUP,
        auto_approve_limit=15000.0,
        approver_name="Westside parts desk",
    ),
    SharePolicy(
        store_id="roundrock",
        share_with=NetworkVisibility.NETWORK,
        auto_approve_limit=40000.0,
        approver_name="Round Rock parts desk",
        shuttle_times=[],
    ),
    SharePolicy(
        store_id="hillcountry",
        share_with=NetworkVisibility.NETWORK,
        auto_approve_limit=40000.0,
        approver_name="Hill Country parts desk",
        shuttle_times=[],
    ),
]


def _bays(store_id: str, general: int, express: int, alignment: int, ev: int) -> list[Bay]:
    bays: list[Bay] = []
    for i in range(1, general + 1):
        bays.append(
            Bay(
                id=f"{store_id}-b{i}",
                store_id=store_id,
                name=f"Bay {i}",
                type=BayType.GENERAL,
                equipment=["2-post lift"],
            )
        )
    for i in range(1, express + 1):
        bays.append(
            Bay(
                id=f"{store_id}-x{i}",
                store_id=store_id,
                name=f"Express {i}",
                type=BayType.EXPRESS,
                equipment=["drive-on lift", "oil dispense"],
            )
        )
    for i in range(1, alignment + 1):
        bays.append(
            Bay(
                id=f"{store_id}-al{i}",
                store_id=store_id,
                name="Alignment",
                type=BayType.ALIGNMENT,
                equipment=["4-post lift", "alignment rack"],
            )
        )
    for i in range(1, ev + 1):
        bays.append(
            Bay(
                id=f"{store_id}-ev{i}",
                store_id=store_id,
                name="EV Bay",
                type=BayType.EV_HV,
                equipment=["2-post lift", "HV isolation kit", "battery table"],
            )
        )
    return bays


BAYS: list[Bay] = [
    *_bays("downtown", general=8, express=2, alignment=1, ev=1),
    *_bays("northgate", general=5, express=1, alignment=1, ev=1),
    *_bays("westside", general=4, express=1, alignment=0, ev=0),
]

_LUNCH_EARLY = [Interval(start=690, end=720)]  # 11:30-12:00
_LUNCH_LATE = [Interval(start=750, end=780)]  # 12:30-13:00


def _tech(
    id_: str,
    name: str,
    level: TechLevel,
    certs: list[Cert],
    eff: float,
    bay: str,
    lunch: list[Interval],
    langs: list[str] | None = None,
    store_id: str = "downtown",
    start: int = 450,
    end: int = 1050,
) -> Technician:
    return Technician(
        id=id_,
        store_id=store_id,
        name=name,
        level=level,
        certs=certs,
        efficiency=eff,
        shift=Shift(start=start, end=end, breaks=lunch),
        home_bay_id=bay,
        languages=langs or ["en"],
    )


TECHNICIANS: list[Technician] = [
    _tech("t-ravi", "Ravi Menon", TechLevel.A, [Cert.EV], 1.15, "downtown-ev1", _LUNCH_LATE, ["en", "hi"]),
    _tech(
        "t-maria",
        "Maria Gonzalez",
        TechLevel.A,
        [Cert.ALIGNMENT],
        1.20,
        "downtown-b1",
        _LUNCH_EARLY,
        ["en", "es"],
    ),
    _tech("t-jake", "Jake Thompson", TechLevel.B, [Cert.ALIGNMENT], 1.05, "downtown-al1", _LUNCH_LATE),
    _tech("t-aisha", "Aisha Khan", TechLevel.B, [Cert.EV], 1.00, "downtown-b2", _LUNCH_EARLY, ["en", "hi"]),
    _tech("t-daniel", "Daniel Kim", TechLevel.B, [], 0.95, "downtown-b3", [Interval(start=780, end=810)]),
    _tech("t-luis", "Luis Ortega", TechLevel.C, [], 1.00, "downtown-x1", _LUNCH_EARLY, ["es", "en"]),
    _tech("t-priya", "Priya Nair", TechLevel.C, [], 0.95, "downtown-x2", _LUNCH_LATE, ["en", "hi"]),
    _tech("t-tom", "Tom Becker", TechLevel.C, [], 0.90, "downtown-b4", _LUNCH_EARLY),
    # Sister stores (lighter rosters; they matter for their own demand and transfer decisions).
    _tech(
        "t-ng-sam",
        "Sam Okafor",
        TechLevel.A,
        [Cert.EV, Cert.ALIGNMENT],
        1.10,
        "northgate-b1",
        _LUNCH_EARLY,
        store_id="northgate",
    ),
    _tech("t-ng-lena", "Lena Park", TechLevel.B, [], 1.00, "northgate-b2", _LUNCH_LATE, store_id="northgate"),
    _tech(
        "t-ng-omar", "Omar Haddad", TechLevel.C, [], 0.95, "northgate-x1", _LUNCH_EARLY, store_id="northgate"
    ),
    _tech("t-ws-erin", "Erin Walsh", TechLevel.A, [], 1.05, "westside-b1", _LUNCH_LATE, store_id="westside"),
    _tech(
        "t-ws-raj",
        "Raj Patel",
        TechLevel.B,
        [],
        1.00,
        "westside-b2",
        _LUNCH_EARLY,
        ["en", "hi"],
        store_id="westside",
    ),
]
