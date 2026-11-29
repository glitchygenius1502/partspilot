"""M8: the network map (who shares what, what's moving) and the learning loop (history, learned
add-on rates, stocking and aging-stock insights)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.data.generator import build_world
from app.domain.models import NetworkVisibility
from app.engine.addons import RULES, learned_rates, likely_addons
from app.learning import insights as ins
from app.learning.history import collect
from app.learning.train import PRIOR_JOBS, fit, train
from tests.conftest import auth
from tests.test_m8_personas import Day


def test_network_map_is_for_staff_and_shows_whats_moving(client: TestClient) -> None:
    d = Day(client)
    assert client.get("/api/network/map", headers=d.seat("cust-elena")).status_code == 403
    assert client.get("/api/network/parts/04465-06135", headers=d.seat("cust-elena")).status_code == 403
    m = client.get("/api/network/map", headers=d.seat("sm-downtown")).json()
    stores = {s["id"]: s for s in m["stores"]}
    assert stores["downtown"]["is_you"] and stores["northgate"]["in_group"]
    assert not stores["roundrock"]["in_group"] and stores["roundrock"]["distance_mi"] > 0
    step = next(s for s in d.world.script if s.id == "book-brakes")
    client.post(f"/api/scenario/script/{step.id}", headers=d.seat("sm-downtown"))
    for a in client.get("/api/stores/downtown/actions?state=open", headers=d.seat("sm-downtown")).json():
        if a["type"] == "transfer_request":
            d.post("sm-downtown", f"/api/actions/{a['id']}/decision", {"decision": "approve"})
    m = client.get("/api/network/map", headers=d.seat("sm-downtown")).json()
    assert any(x["ro_number"] == "4485" and x["to_store"] == "downtown" for x in m["transfers"])


def test_previewing_as_another_store_never_reveals_a_private_shelf(client: TestClient) -> None:
    d = Day(client)
    d.world.share_policies["westside"].share_with = NetworkVisibility.PRIVATE
    pads = "04465-06135"
    rows = {
        r["store_id"]: r
        for r in client.get(f"/api/network/parts/{pads}", headers=d.seat("sm-downtown")).json()
    }
    assert not rows["westside"]["visible"] and rows["westside"]["on_hand"] == 0
    preview = client.get(
        f"/api/network/parts/{pads}?for_store=westside", headers=d.seat("sm-downtown")
    ).json()
    west = next(r for r in preview if r["store_id"] == "westside")
    assert not west["visible"] and west["on_hand"] == 0


def test_history_day_records_shortages_demand_and_add_on_chances() -> None:
    day = collect(5000)
    assert day["store_id"] == "downtown" and day["shortages"] and day["demand"] and day["addons"]
    s = day["shortages"][0]
    assert s["checkpoint"] == "stall" and s["hours"] > 0  # before PartsPilot, found at the lift
    assert {"rule", "rank", "rule_p", "found"} <= set(day["addons"][0])


def test_learned_rates_shrink_toward_the_rule_and_follow_the_evidence() -> None:
    rule = {"rule": "X<Y", "op": "X", "rule_p": 0.5}
    thin = fit([{**rule, "found": False}])["X<Y"]
    assert abs(thin["rate"] - (PRIOR_JOBS * 0.5) / (PRIOR_JOBS + 1)) < 1e-3  # one job barely moves it
    many = fit([{**rule, "found": i % 5 == 0} for i in range(500)])["X<Y"]
    assert abs(many["rate"] - 0.2) < 0.02 and many["ci95"][0] < many["rate"] < many["ci95"][1]
    days = [{"addons": [{**rule, "found": i % 5 == 0} for i in range(40)]} for _ in range(10)]
    model = train({"days": days})
    h = model["addon"]["holdout"]
    assert h["test_days"] == 2 and h["brier_learned"] < h["brier_rule"]


def test_the_product_sees_learned_rates_but_the_simulator_keeps_the_rules() -> None:
    w = build_world()
    ro = next(
        ro
        for ro in w.repair_orders.values()
        if likely_addons(w, ro, w.vehicles[ro.vehicle_vin], learned=False)
    )
    vehicle = w.vehicles[ro.vehicle_vin]
    physics = likely_addons(w, ro, vehicle, learned=False)
    shown = likely_addons(w, ro, vehicle)
    rules = {r.key: r.probability for r in RULES}
    assert all(g.probability == rules[g.rule_key] and g.learned_from == 0 for g in physics)
    if learned_rates():
        learned = [g for g in shown if g.learned_from > 0]
        assert learned and all(g.probability == learned_rates()[g.rule_key]["rate"] for g in learned)


def test_insights_are_honest_and_scoped(client: TestClient) -> None:
    d = Day(client)
    assert client.get("/api/stores/downtown/insights", headers=d.seat("tech-maria")).status_code == 403
    assert client.get("/api/stores/northgate/insights", headers=d.seat("sm-downtown")).status_code == 403
    res = client.get("/api/stores/downtown/insights", headers=auth(d.mgr)).json()
    assert res["covers_store"] and res["stalls"] > 0 and res["history_days"] >= 30
    cap = res["gp_per_stall"]
    for s in res["stocking"]:
        per_year = s["stalls"] / res["history_days"] * ins.WORKING_DAYS * ins.AVOIDED_SHARE
        assert s["value_per_year"] <= per_year * cap + 10  # never more than a full stall each
        assert s["keep"] > s["keep_now"] and s["added_cost"] > 0
    bulk = {p.part_no for p in d.world.parts.values() if p.part_class in ins.BULK}
    assert all(a["part_no"] not in bulk for a in res["aging"])
    assert all(ins.AGING_FROM_DAYS <= a["age_days"] < ins.RETURN_WINDOW_DAYS for a in res["aging"])
    assert sum(r["total"] for r in res["heat"]) <= res["stalls"]
    assert abs(sum(s["share"] for s in res["sources"]) - 1) < 0.01
    if res["model"]:
        assert res["model"]["brier_learned"] < res["model"]["brier_rule"]


def test_transfers_on_the_same_run_ride_together() -> None:
    from app.api.routes_sourcing import CO2_KG_PER_MILE, consolidate
    from app.domain.sourcing import TransferRequest, TransferStatus

    w = build_world()

    def x(i: int, frm: str, at: int, method: str = "shuttle") -> TransferRequest:
        return TransferRequest(
            id=f"x{i}", from_store=frm, to_store="downtown", part_no="p", description="d", qty_requested=1,
            qty=1, ro_id="r", ro_number=f"44{i}", line_id="l", method=method,
            status=TransferStatus.DISPATCHED, unit_cost=1, freight=0, dispatch_at=at, ready_p50=at + 30,
            ready_p80=at + 40, created_at=at - 10,
        )  # fmt: skip

    trips = consolidate(
        w, [x(1, "northgate", 570), x(2, "northgate", 570), x(3, "westside", 600, "hot_shot"),
            x(4, "westside", 620, "hot_shot"), x(5, "westside", 700, "hot_shot"), x(6, "northgate", 750)],
    )  # fmt: skip
    assert [len(t.transfer_ids) for t in trips] == [2, 1, 2, 1]  # same run together; a later run alone
    saved = sum(t.miles * (len(t.transfer_ids) - 1) for t in trips)
    assert saved > 0 and round(saved * CO2_KG_PER_MILE, 1) > 0
