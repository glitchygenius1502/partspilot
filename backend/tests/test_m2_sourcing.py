"""M2: sourcing ranker, store-to-store negotiation, vendor orders, permissions."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.data.generator import _lookup, build_world
from app.domain.events import Event, EventType
from app.domain.models import PayType, RepairOrder, RiskLevel
from app.domain.sourcing import SourcingResult, TransferStatus
from app.engine.atp import atp
from app.engine.sourcing import find_sources, shareable
from app.sim.handlers import ingest
from app.sim.world import World
from tests.conftest import auth


@pytest.fixture
def world() -> World:
    w = build_world()
    step = next(s for s in w.script if s.id == "book-brakes")
    ingest(
        w,
        Event(type=EventType(step.type), store_id="downtown", t=step.at, payload=w.script_payloads[step.id]),
    )
    return w


def pads_sources(w: World) -> tuple[RepairOrder, SourcingResult]:
    ro = w.ro_by_number("4485")
    assert ro is not None
    pads = _lookup(w, "front_pads", "camry25")
    line = next(ln for ln in ro.lines if any(p.part_no == pads for p in ln.parts))
    return ro, find_sources(w, ro, line.id, pads, w.clock.t)


def request(w: World, ro: RepairOrder, res: SourcingResult, option_id: str) -> None:
    ingest(
        w,
        Event(
            type=EventType.TRANSFER_REQUESTED,
            store_id=ro.store_id,
            t=w.clock.t,
            source="user",
            payload={
                "ro_id": ro.id,
                "line_id": res.line_id,
                "part_no": res.part_no,
                "option_id": option_id,
                "by": "Alex Rivera",
            },
        ),
    )


def test_ranking_prefers_the_free_oem_shuttle_over_cheaper_aftermarket(world: World) -> None:
    _, res = pads_sources(world)
    best = next(o for o in res.options if o.id == res.recommended_id)
    assert (best.source_id, best.method, best.part_type) == ("northgate", "shuttle", "oem")
    metro = next(o for o in res.options if o.source_id == "v-metro")
    assert metro.needs_consent and metro.landed_cost < best.landed_cost and metro.net_value < best.net_value
    late = next(o for o in res.options if o.source_id == "v-lonestar")
    assert late.delay_cost > 300  # the 2 PM truck idles the 11:00 slot
    assert [o.rank for o in res.options] == list(range(1, len(res.options) + 1))
    assert "Next best" in res.summary


def test_option_ids_are_stable_and_validated_server_side(world: World) -> None:
    ro, a = pads_sources(world)
    _, b = pads_sources(world)
    assert [o.id for o in a.options] == [o.id for o in b.options]
    with pytest.raises(ValueError, match="no longer available"):
        ingest(
            world,
            Event(
                type=EventType.TRANSFER_REQUESTED,
                store_id="downtown",
                t=world.clock.t,
                payload={
                    "ro_id": ro.id,
                    "line_id": a.line_id,
                    "part_no": a.part_no,
                    "option_id": "sister_store:northgate:shuttle:FAKE",
                },
            ),
        )


def test_warranty_repairs_only_see_oem(world: World) -> None:
    ro, _ = pads_sources(world)
    ro.pay_type = PayType.WARRANTY
    _, res = pads_sources(world)
    for o in res.options:
        if o.part_type != "oem":
            assert not o.allowed and o.blocked_reason and "OEM" in o.blocked_reason


def test_supplier_agent_counters_and_protects_its_own_job(world: World) -> None:
    ro, res = pads_sources(world)
    request(world, ro, res, res.recommended_id or "")
    xfer = next(iter(world.transfers.values()))
    assert (xfer.qty_requested, xfer.qty, xfer.status) == (2, 1, TransferStatus.PENDING_APPROVAL)
    kinds = [m.kind for m in xfer.messages]
    assert kinds == ["request", "counter", "accept", "policy"]
    assert "N2210" in xfer.messages[1].text
    assert any(r.code == "TRANSFER_PENDING" for r in world.risks[ro.id].reasons)

    ingest(
        world,
        Event(
            type=EventType.TRANSFER_DECIDED,
            store_id="northgate",
            t=world.clock.t + 2,
            payload={"transfer_id": xfer.id, "decision": "approve", "by": "Nora Chen"},
        ),
    )
    assert xfer.status == TransferStatus.APPROVED and xfer.decided_by == "Nora Chen"
    assert world.risks[ro.id].level == RiskLevel.GREEN
    pads = res.part_no
    n2210 = world.ro_by_number("N2210")
    assert n2210 is not None and any(r.ro_id == n2210.id for r in world.reservations.values())
    assert atp(world, "northgate", pads, world.clock.t) >= 0
    assert sum(q for _, q in shareable(world, "northgate", pads)) == 0


def test_transfer_ships_and_arrives_on_the_shuttle(world: World) -> None:
    ro, res = pads_sources(world)
    request(world, ro, res, res.recommended_id or "")
    xfer = next(iter(world.transfers.values()))
    ingest(
        world,
        Event(
            type=EventType.TRANSFER_DECIDED,
            store_id="northgate",
            t=world.clock.t,
            payload={"transfer_id": xfer.id, "decision": "approve", "by": "Nora Chen"},
        ),
    )
    northgate_before = world.inventory[("northgate", res.part_no)].on_hand
    step = next(s for s in world.script if s.id == "water-pump")
    ingest(
        world,
        Event(
            type=EventType(step.type), store_id="downtown", t=step.at, payload=world.script_payloads[step.id]
        ),
    )
    assert xfer.status == TransferStatus.ARRIVED
    assert world.inventory[("northgate", res.part_no)].on_hand == northgate_before - 1
    assert [m.kind for m in xfer.messages][-2:] == ["dispatch", "arrive"]
    assert all(p.coverage == "reserved" for p in world.risks[ro.id].parts)


def test_declined_transfer_leaves_the_job_short(world: World) -> None:
    ro, res = pads_sources(world)
    request(world, ro, res, res.recommended_id or "")
    xfer = next(iter(world.transfers.values()))
    ingest(
        world,
        Event(
            type=EventType.TRANSFER_DECIDED,
            store_id="northgate",
            t=world.clock.t,
            payload={"transfer_id": xfer.id, "decision": "decline", "by": "Nora Chen"},
        ),
    )
    assert xfer.status == TransferStatus.DECLINED
    risk = world.risks[ro.id]
    assert risk.level != RiskLevel.GREEN and not any(r.code == "TRANSFER_PENDING" for r in risk.reasons)


def test_auto_approved_hot_shot_for_the_stalled_water_pump(world: World) -> None:
    step = next(s for s in world.script if s.id == "water-pump")
    ingest(
        world,
        Event(
            type=EventType(step.type), store_id="downtown", t=step.at, payload=world.script_payloads[step.id]
        ),
    )
    ro = world.ro_by_number("4460")
    assert ro is not None
    pump = _lookup(world, "water_pump", "rav4_25")
    line = next(ln for ln in ro.lines if ln.op_code == "WATER-PUMP")
    res = find_sources(world, ro, line.id, pump, world.clock.t)
    best = next(o for o in res.options if o.id == res.recommended_id)
    assert (best.source_id, best.method) == ("westside", "hot_shot")
    request(world, ro, res, best.id)
    xfer = next(x for x in world.transfers.values() if x.ro_id == ro.id)
    assert xfer.status == TransferStatus.APPROVED and not xfer.requires_approval
    ingest(
        world,
        Event(
            type=EventType.VENDOR_ETA_CHANGED,
            store_id="downtown",
            t=xfer.ready_p50 + 1,
            payload={"inbound_id": "in-ls-1400-pads", "eta_p50": 840, "eta_p80": 860},
        ),
    )
    assert xfer.status == TransferStatus.ARRIVED
    assert any("Ready to resume" in e.text for e in world.timelines[ro.id])


def test_vendor_order_with_aftermarket_substitution(world: World) -> None:
    ro, res = pads_sources(world)
    metro = next(o for o in res.options if o.source_id == "v-metro")
    ingest(
        world,
        Event(
            type=EventType.PURCHASE_ORDER_PLACED,
            store_id="downtown",
            t=world.clock.t,
            payload={"ro_id": ro.id, "line_id": res.line_id, "part_no": res.part_no, "option_id": metro.id},
        ),
    )
    po = next(iter(world.purchase_orders.values()))
    assert po.substituted_for == res.part_no and po.part_no == metro.part_no
    lp = next(p for ln in ro.lines for p in ln.parts if p.part_no == metro.part_no)
    assert lp.substituted_for == res.part_no and lp.inbound_id == po.inbound_id
    check = next(p for p in world.risks[ro.id].parts if p.part_no == metro.part_no)
    assert check.coverage == "inbound" and check.inbound_source == "Metro Auto Parts"


# --- API and permissions --------------------------------------------------------------------------


def test_sourcing_api_and_approval_permissions(client: TestClient) -> None:
    sm = client.post("/api/sessions", json={"persona_id": "sm-downtown"}).json()
    h = auth(sm["token"])
    client.post("/api/scenario/script/book-brakes", headers=h)
    results = client.get("/api/ros/ro-do-4485/sources", headers=h).json()
    assert len(results) == 1 and results[0]["recommended_id"].startswith("sister_store:northgate:shuttle")
    out = client.post(
        "/api/ros/ro-do-4485/sources/execute",
        headers=h,
        json={
            "line_id": results[0]["line_id"],
            "part_no": results[0]["part_no"],
            "option_id": results[0]["recommended_id"],
        },
    ).json()
    assert out["kind"] == "transfer" and out["transfer"]["status"] == "pending_approval"
    xid = out["transfer"]["id"]

    # Downtown's service manager can't approve Northgate's stock...
    assert (
        client.post(f"/api/transfers/{xid}/decision", headers=h, json={"decision": "approve"}).status_code
        == 403
    )
    # ...but Nora, in the same sandbox, can.
    nora = client.post("/api/sessions/persona", headers=h, json={"persona_id": "pm-northgate"}).json()
    hn = auth(nora["token"])
    book = client.get("/api/stores/northgate/transfers", headers=hn).json()
    assert [x["id"] for x in book["supplying"]] == [xid]
    res = client.post(f"/api/transfers/{xid}/decision", headers=hn, json={"decision": "approve"})
    assert res.status_code == 200 and res.json()["status"] == "approved"
    detail = client.get("/api/ros/ro-do-4485", headers=h).json()
    assert detail["risk"] is None and detail["transfers"][0]["decided_by"] == "Nora Chen"


def test_network_lookup_respects_visibility(client: TestClient, session: dict[str, object]) -> None:
    h = auth(session["token"])
    pads = client.get("/api/ros/ro-do-4452", headers=h).json()["parts"][0]["part_no"]
    rows = {r["store_id"]: r for r in client.get(f"/api/network/parts/{pads}", headers=h).json()}
    assert rows["westside"]["visible"] and rows["roundrock"]["visible"]
    outside = {
        r["store_id"]: r
        for r in client.get(f"/api/network/parts/{pads}?for_store=roundrock", headers=h).json()
    }
    assert not outside["westside"]["visible"] and outside["westside"]["on_hand"] == 0  # group-only store
    assert outside["northgate"]["visible"]


def test_a_line_cannot_be_sourced_twice(world: World) -> None:
    ro, res = pads_sources(world)
    request(world, ro, res, res.recommended_id or "")
    _, again = pads_sources(world)
    assert again.in_flight == "Transfer from Northgate: awaiting approval."
    metro = next(o for o in again.options if o.source_id == "v-metro")
    with pytest.raises(ValueError, match="already being sourced"):
        ingest(
            world,
            Event(
                type=EventType.PURCHASE_ORDER_PLACED,
                store_id="downtown",
                t=world.clock.t,
                payload={
                    "ro_id": ro.id,
                    "line_id": again.line_id,
                    "part_no": again.part_no,
                    "option_id": metro.id,
                },
            ),
        )
