"""Regression tests for the end-to-end audit's findings: each one failed before its fix."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.domain.governance import MessageIntent
from app.domain.models import ActionStatus
from app.engine.comms import local_time
from tests.test_m8_personas import Day


def test_a_plan_that_breaks_a_promise_says_so_and_drafts_the_customers_options(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    w = d.world
    ro = w.repair_orders["ro-do-4460"]
    # A person drags Elena's job to 2 PM: it now finishes after its 4:00 PM promise.
    pin = {"ro_id": ro.id, "bay_id": ro.bay_id, "start": 14 * 60}
    res = client.post("/api/stores/downtown/plan", headers=h, json={"pins": [pin]})
    assert res.status_code == 200, res.text
    plan = res.json()
    assert "after its 4:00 PM promise" in plan["headline"]
    assert client.post(f"/api/plans/{plan['id']}/apply", headers=h).status_code == 200
    drafts = [
        a
        for a in w.actions.values()
        if a.ro_id == ro.id
        and a.dedupe_key == f"msg:delay:{ro.id}"
        and a.status == ActionStatus.PENDING_APPROVAL
    ]
    assert drafts, "a delay text with the customer's options is drafted"
    msg = next(m for m in w.messages.values() if m.ro_id == ro.id and m.intent == MessageIntent.DELAY)
    assert "instead of 4:00 PM" in msg.body and msg.options  # wait, loaner, reschedule
    assert any(n.ro_id == ro.id and "promise" in n.title for n in w.notifications)


def test_a_time_after_midnight_says_tomorrow() -> None:
    assert local_time(24 * 60 + 13 * 60, "en") == "1:00 PM tomorrow"
    assert local_time(24 * 60 + 13 * 60, "es").endswith("de mañana")
    assert local_time(24 * 60 + 7 * 60, "hi").startswith("कल ")
    assert local_time(13 * 60, "en") == "1:00 PM"


def test_a_refused_move_gives_the_clock_and_the_dispatcher_back(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    session = client.app.state.sessions.get(d.sid)  # type: ignore[attr-defined]
    client.post("/api/sim/clock", headers=h, json={"action": "play"})
    w = d.world
    ro = w.repair_orders["ro-do-4457"]
    bad = client.post(
        "/api/stores/downtown/plan",
        headers=h,
        json={"pins": [{"ro_id": ro.id, "bay_id": "downtown-b5", "start": 600}]},
    )
    assert bad.status_code == 409
    assert session.runner.running, "a refused move leaves nothing under review"
    assert not session.dispatcher.held("downtown")
    client.post("/api/sim/clock", headers=h, json={"action": "pause"})


def test_a_store_that_declined_isnt_offered_again(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    w = d.world
    client.post("/api/scenario/script/book-brakes", headers=h)
    act = next(
        a for a in w.actions.values() if a.status == ActionStatus.PENDING_APPROVAL and a.ro_number == "4485"
    )
    client.post(f"/api/actions/{act.id}/decision", headers=h, json={"decision": "approve"})
    xfer = next(x for x in w.transfers.values() if x.ro_id == act.ro_id)
    assert (
        client.post(
            f"/api/transfers/{xfer.id}/decision", headers=d.seat("pm-northgate"), json={"decision": "decline"}
        ).status_code
        == 200
    )
    results = client.get(f"/api/ros/{act.ro_id}/sources", headers=h).json()
    northgate = [o for r in results for o in r["options"] if o["source_name"].startswith("Northgate")]
    assert northgate and all(
        not o["allowed"] and "declined" in (o["blocked_reason"] or "") for o in northgate
    )
    assert all(r["recommended_id"] not in {o["id"] for o in northgate} for r in results)
    # The fallback card explains itself, not the store that said no; an aftermarket part asks first.
    fallback = next(
        a for a in w.actions.values() if a.ro_id == act.ro_id and a.status == ActionStatus.PENDING_APPROVAL
    )
    assert fallback.rationale.startswith("Northgate said no.")
    assert "Next best, Northgate" not in fallback.rationale
    if "Metro" in fallback.summary:
        assert fallback.executes["payload"]["needs_consent"] is True  # type: ignore[index]
        assert "customer has said yes" in fallback.rationale


def test_an_edited_limit_is_what_the_rule_says_and_the_audit_says_what_changed(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    policy = client.get("/api/stores/downtown/policy", headers=h).json()["policy"]
    rule = next(r for r in policy["rules"] if r["id"] == "group-transfers")
    rule["max_cost"] = 4000
    assert client.put("/api/stores/downtown/policy", headers=h, json=policy).status_code == 200
    saved = d.world.policies["downtown"]
    note = next(r.note for r in saved.rules if r.id == "group-transfers")
    assert "₹4,000" in note and "₹5,000" not in note
    entry = next(e for e in reversed(d.world.audit) if e.kind == "policy.updated")
    assert "₹5,000" in entry.summary and "₹4,000" in entry.summary


def test_a_late_delivery_can_be_sourced_again_and_the_dispatcher_hears_it(client: TestClient) -> None:
    from app.engine.dispatch import signature

    d = Day(client)
    h = d.seat("sm-downtown")
    w = d.world
    before = signature(w, "downtown", etas=True)
    measured = signature(w, "downtown")
    res = client.post("/api/sim/disruptions", headers=h, json={"kind": "oem_backorder"})
    assert res.status_code == 200, res.text
    # The live dispatcher sees the new delivery time; the Monte Carlo's measured rules don't change.
    assert signature(w, "downtown", etas=True) != before
    assert signature(w, "downtown") == measured
    late = next(
        i for i in w.inbound.values() if i.store_id == "downtown" and i.ro_id and i.eta_p50 >= 24 * 60
    )
    results = client.get(f"/api/ros/{late.ro_id}/sources", headers=h).json()
    assert any(r["part_no"] == late.part_no and r["options"] for r in results), (
        "a late part can be re-sourced"
    )
    # The customer hears now, not when the job stalls: the dispatcher drafts their delay text.
    session = client.app.state.sessions.get(d.sid)  # type: ignore[attr-defined]
    ro = w.repair_orders[late.ro_id or ""]
    for e in [e for e in w.events if e.type.value == "VENDOR_ETA_CHANGED"]:
        session.dispatcher._note(e)
        session.dispatcher._note(e)  # the same news twice is one notice
    assert sum(1 for n in w.notifications if n.ro_id == ro.id and "will miss its" in n.title) == 1
    draft = next(
        a
        for a in w.actions.values()
        if a.dedupe_key == f"msg:delay:{ro.id}" and a.status == ActionStatus.PENDING_APPROVAL
    )
    assert "now arrives" in draft.rationale
    msg = next(m for m in w.messages.values() if m.ro_id == ro.id and m.intent == MessageIntent.DELAY)
    assert msg.options and msg.ready_by and msg.ready_by > ro.promise_time


def test_a_customers_choice_gets_a_confirmation_text(client: TestClient) -> None:
    from tests.test_m8_personas import _delay_text, _finding

    d = Day(client)
    _finding(d)
    msg = _delay_text(d, "4460")
    assert d.post("cust-elena", f"/api/messages/{msg}/reply", {"option": 2}).status_code == 200
    s = client.get("/api/status", headers=d.seat("cust-elena")).json()
    last = s["messages"][-1]
    assert last["intent"] == "confirmation" and "tomorrow" in last["body"] and not last["options"]


def test_a_lot_car_can_be_held_and_released(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("lot-jordan")
    w = d.world
    stock = next(u.stock_no for u in w.lot.values() if u.status.value == "front_line")
    on = client.post("/api/stores/downtown/lot/updates", headers=h, json={"stock_no": stock, "hold": True})
    assert on.status_code == 200 and "on hold" in on.json()["summary"] and on.json()["car"]["stage"] == "hold"
    off = client.post("/api/stores/downtown/lot/updates", headers=h, json={"stock_no": stock, "hold": False})
    assert off.status_code == 200 and off.json()["car"]["stage"] == "front_line"


def test_the_parts_desk_can_ask_who_has_a_part(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("pm-northgate")
    res = client.post(
        "/api/agent/turn",
        headers=h,
        json={"text": "Who has 04465-06135?", "view": "parts_desk", "offline": True},
    )
    assert res.status_code == 200, res.text
    import json

    events = [json.loads(line) for line in res.text.splitlines()]
    reply = " ".join(str(e.get("delta", "")) for e in events if e["type"] == "text")
    assert "04465-06135" in reply and "on hand" in reply, events[-3:]


def test_a_declined_transfer_says_so_and_cant_be_undone(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    w = d.world
    client.post("/api/scenario/script/book-brakes", headers=h)
    act = next(
        a for a in w.actions.values() if a.status == ActionStatus.PENDING_APPROVAL and a.ro_number == "4485"
    )
    client.post(f"/api/actions/{act.id}/decision", headers=h, json={"decision": "approve"})
    xfer = next(x for x in w.transfers.values() if x.ro_id == act.ro_id)
    client.post(
        f"/api/transfers/{xfer.id}/decision", headers=d.seat("pm-northgate"), json={"decision": "decline"}
    )
    asked = w.actions[act.id]
    assert asked.result.startswith("Northgate declined.") and not asked.reversible


def test_the_bell_rings_when_nothing_is_drafted(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    w = d.world
    session = client.app.state.sessions.get(d.sid)  # type: ignore[attr-defined]
    policy = client.get("/api/stores/downtown/policy", headers=h).json()["policy"]
    policy["tier"] = "advise"
    policy["dispatch"]["mode"] = "off"
    assert client.put("/api/stores/downtown/policy", headers=h, json=policy).status_code == 200
    session.dispatcher._note(w.events[-1])  # live, the dispatcher hears each event as it happens
    before = len(w.events)
    client.post("/api/scenario/script/book-brakes", headers=h)  # a shortage caught at booking
    client.post("/api/sim/disruptions", headers=h, json={"kind": "no_show"})
    for e in w.events[before:]:
        session.dispatcher._note(e)
    titles = [n.title for n in w.notifications]
    assert any("is short" in x for x in titles), titles[:5]
    assert any("didn't show" in x for x in titles), titles[:5]


def test_the_day_closes_out(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    w = d.world
    session = client.app.state.sessions.get(d.sid)  # type: ignore[attr-defined]
    res = client.post("/api/stores/downtown/plan", headers=h, json={})
    assert res.status_code == 200
    session.runner.advance(session.runner.close)
    closed = next(n for n in w.notifications if n.title.startswith("Day closed"))
    assert "promises kept" in closed.body
    assert not [
        a
        for a in w.actions.values()
        if a.type.value == "schedule_commit" and a.status.value == "pending_approval"
    ]


def test_chat_can_tell_a_customer_the_plan_runs_late(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    w = d.world
    ro = w.repair_orders["ro-do-4460"]
    pin = {"ro_id": ro.id, "bay_id": ro.bay_id, "start": 14 * 60}
    plan = client.post("/api/stores/downtown/plan", headers=h, json={"pins": [pin]}).json()
    client.post(f"/api/plans/{plan['id']}/apply", headers=h)
    for a in list(w.actions.values()):  # set aside the automatic draft: ask for one in chat
        if a.dedupe_key == f"msg:delay:{ro.id}":
            a.status = ActionStatus.EXPIRED
    res = client.post(
        "/api/agent/turn",
        headers=h,
        json={
            "text": "Text the customer about the delay on RO 4460",
            "view": "control_tower",
            "offline": True,
        },
    )
    assert res.status_code == 200
    assert any(a.dedupe_key.startswith("chat-msg:delay:") for a in w.actions.values()), res.text[-400:]


def test_undo_is_not_offered_once_it_cant_work(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    ro = d.world.repair_orders["ro-do-4460"]
    pin = {"ro_id": ro.id, "bay_id": ro.bay_id, "start": 14 * 60}
    plan = client.post("/api/stores/downtown/plan", headers=h, json={"pins": [pin]}).json()
    applied = client.post(f"/api/plans/{plan['id']}/apply", headers=h).json()
    action_id = applied.get("action", {}).get("id") if isinstance(applied.get("action"), dict) else None
    rows = client.get("/api/stores/downtown/actions", headers=h).json()
    mine = next(
        a for a in rows if a["type"] == "schedule_commit" and (action_id is None or a["id"] == action_id)
    )
    assert mine["undo_note"] is None  # still undoable right after
    d.jump(13 * 60)  # 4460's old slot is in the past now
    rows = client.get("/api/stores/downtown/actions", headers=h).json()
    mine = next(a for a in rows if a["id"] == mine["id"])
    assert mine["undo_note"] and "undo" in mine["undo_note"]
