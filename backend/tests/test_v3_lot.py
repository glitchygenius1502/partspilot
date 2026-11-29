"""v3 Phase C: the lot walk. A spoken update moves the car, creates its recon job, shows its parts,
and the dispatcher puts the job into an idle bay; the demo day itself is untouched."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.agent.confirm import arm_from
from app.agent.tools import ToolError, call
from app.api.spoken import execute
from app.data import generator
from app.data.generator import build_world
from app.domain.agent import LotUpdateCard
from app.domain.models import PayType, ROStatus
from app.engine.lot import read_findings, stage
from app.sim.world import World
from tests.test_m8_personas import Day
from tests.test_v3_dispatch import seat


def test_the_lot_leaves_the_demo_day_untouched(monkeypatch: pytest.MonkeyPatch) -> None:
    w = build_world()
    assert len(w.lot) == 51 and {u.kind for u in w.lot.values()} == {"new", "used"}
    # The demo day (repair orders, stock, reservations, drafts, risks) is identical without the lot.
    monkeypatch.setattr(generator, "build_lot", lambda *_a, **_k: {})
    bare = build_world()
    monkeypatch.undo()

    def day(x: World) -> tuple[object, ...]:
        return (
            [r.model_dump() for r in x.repair_orders.values()],
            {str(k): v.model_dump() for k, v in x.inventory.items()},
            [r.model_dump() for r in x.reservations.values()],
            [a.model_dump() for a in x.actions.values()],
            {k: v.model_dump() for k, v in x.risks.items()},
            sorted(x.vehicles),
        )

    assert day(w) == day(bare)
    # Units already in today's recon or delivery queue are linked to their repair orders.
    assert w.lot["U1021"].recon_ro_id == "ro-do-i-1021" and stage(w, w.lot["U1021"]) == "recon_queued"
    assert w.lot["N3301"].recon_ro_id == "ro-do-i-3301" and stage(w, w.lot["N3301"]) == "sold"
    # Same seed, same lot.
    again = build_world()
    assert [(u.stock_no, u.vin, u.place) for u in again.lot.values()] == [
        (u.stock_no, u.vin, u.place) for u in w.lot.values()
    ]
    spots = [(u.zone, u.row, u.spot) for u in w.lot.values()]
    assert len(spots) == len(set(spots))  # one car per spot


def test_findings_read_in_three_languages() -> None:
    assert read_findings("needs wipers and a cabin filter, small door ding") == (
        ["WIPER", "CAB-FLT"],
        ["ding"],
    )
    assert read_findings("necesita limpiaparabrisas y tiene una abolladura") == (["WIPER"], ["abolladura"])
    assert read_findings("वाइपर बदलने हैं, बैटरी कमज़ोर") == (["WIPER", "BATT-12V"], [])
    assert read_findings("just a full detail") == (["RECON"], [])


@pytest.mark.anyio
async def test_one_spoken_lot_update_becomes_recon_work_the_dispatcher_schedules() -> None:
    sctx, tctx = seat("lot-jordan")
    w = sctx.session.world
    unit = w.lot["U2404"]
    assert stage(w, unit) == "needs_recon" and unit.recon_ro_id is None
    free = next(
        (r, sp)
        for r in range(1, 5)
        for sp in range(1, 10)
        if not any((u.zone, u.row, u.spot) == ("B", r, sp) for u in w.lot.values())
    )
    result = await call(
        tctx,
        "log_lot_update",
        {
            "stock_no": "U2404",
            "findings": "wipers streak and the cabin filter is filthy",
            "zone": "B",
            "row": free[0],
            "spot": free[1],
        },
    )
    card = result.cards[0]
    assert isinstance(card, LotUpdateCard) and card.work == [
        "Wiper blade replacement",
        "Cabin air filter replacement",
    ]
    assert card.readback.startswith("Log U2404: wiper blade replacement, cabin air filter replacement")
    assert unit.recon_ro_id is None  # nothing happens until the confirm
    armed = arm_from(result.cards, 1)
    assert armed is not None and armed.kind == "lot"
    ok, said = await execute(sctx, armed)
    assert ok and "recon RO I-2001" in said and "on the shelf" in said, said
    # The car moved and was seen; the work is a flex, internal job with its parts checked.
    assert unit.place == f"B{free[0]}-{free[1]:02d}" and unit.seen_days_ago == 0
    assert unit.seen_by == "Jordan Lee (by voice)"
    ro = w.repair_orders[unit.recon_ro_id or ""]
    assert ro.number == "I-2001" and ro.is_flex and ro.pay_type == PayType.INTERNAL
    assert [ln.op_code for ln in ro.lines] == ["WIPER", "CAB-FLT"] and all(ln.parts for ln in ro.lines)
    assert stage(w, unit) == "recon_queued"
    # The dispatcher fills an idle bay with it, on its own (backlog work moves nobody's plan).
    sctx.session.dispatcher.hold("downtown")
    sctx.session.dispatcher.release("downtown")
    look = await sctx.session.dispatcher.look("downtown", "Lot walk: U2404 needs recon.")
    assert look.outcome == "applied", look
    assert ro.start is not None and ro.bay_id is not None and ro.status == ROStatus.SCHEDULED
    # A second finding on the same car joins the same job instead of opening another.
    more = await call(tctx, "log_lot_update", {"stock_no": "U2404", "findings": "battery is weak"})
    again = arm_from(more.cards, 2)
    assert again is not None
    ok, said = await execute(sctx, again)
    assert ok and [ln.op_code for ln in ro.lines] == ["WIPER", "CAB-FLT", "BATT-12V"], said


@pytest.mark.anyio
async def test_lot_tools_find_cars_and_summarise_and_respect_seats() -> None:
    _, tctx = seat("lot-jordan")
    found = (await call(tctx, "find_vehicle", {"query": "U2412"})).data["found"]
    assert found[0]["stock_no"] == "U2412" and found[0]["seen"] == "9 days ago"
    summary = (await call(tctx, "lot_summary", {})).data
    assert [c["stock_no"] for c in summary["not_seen_7_days"]] == ["U2425", "U2412", "N1108"]
    assert summary["recon_queue_cost_per_day"] > 0
    # The lot seat has the lot tools and nothing else; a technician has none of them.
    with pytest.raises(ToolError, match="can't use explain_ro"):
        await call(tctx, "explain_ro", {"ro_number": "4460"})
    _, tech = seat("tech-maria", tctx.world)
    with pytest.raises(ToolError, match="can't use log_lot_update"):
        await call(tech, "log_lot_update", {"stock_no": "U2404", "findings": "wipers"})


def test_lot_api_scopes_and_moves(client: TestClient) -> None:
    d = Day(client)
    jl = d.seat("lot-jordan")
    view = client.get("/api/stores/downtown/lot", headers=jl).json()
    assert view["summary"]["total"] >= 51 and any(c["kind"] == "service" for c in view["cars"])
    taken = next(c for c in view["cars"] if c["kind"] == "used" and c["stock_no"] != "U2404")
    clash = client.post(
        "/api/stores/downtown/lot/updates",
        headers=jl,
        json={"stock_no": "U2404", "zone": taken["zone"], "row": taken["row"], "spot": taken["spot"]},
    )
    assert clash.status_code == 409 and taken["stock_no"] in clash.json()["detail"]
    seen = client.post("/api/stores/downtown/lot/updates", headers=jl, json={"stock_no": "u2412"}).json()
    assert seen["car"]["seen_days_ago"] == 0 and seen["ro_id"] is None
    assert client.get("/api/stores/downtown/lot/U2412", headers=jl).json()["seen_days_ago"] == 0
    # Who may see and log: office staff look across the group; the technician and customer can't.
    assert client.get("/api/stores/downtown/lot", headers=d.seat("pm-northgate")).status_code == 200
    assert (
        client.post(
            "/api/stores/downtown/lot/updates", headers=d.seat("pm-northgate"), json={"stock_no": "U2412"}
        ).status_code
        == 403
    )
    assert client.get("/api/stores/downtown/lot", headers=d.seat("tech-maria")).status_code == 403
    assert client.get("/api/stores/downtown/lot", headers=d.seat("cust-elena")).status_code == 403
    assert client.get("/api/stores/downtown/lot").status_code == 401
    # Search finds cars for the lot seat (and only cars).
    hits = client.get("/api/search", params={"q": "U2425"}, headers=jl).json()
    assert hits["vehicles"][0]["stock_no"] == "U2425" and hits["ros"] == [] and hits["parts"] == []
    # Office chat and voice are open to the lot seat; office endpoints aren't.
    assert client.get("/api/stores/downtown/actions", headers=jl).status_code == 403
