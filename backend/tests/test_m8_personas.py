"""M8: the technician's phone (own jobs only, scan to confirm, empty bin) and the customer's status
page (nothing internal, replies that change the schedule)."""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient

from app.domain.governance import MessageIntent
from app.domain.models import ROStatus
from app.engine.actions import message_action, propose
from app.sim.handlers import ingest
from app.sim.world import World
from tests.conftest import auth


class Day:
    """One demo session with a token per seat."""

    def __init__(self, client: TestClient) -> None:
        self.c = client
        body = client.post("/api/sessions", json={"persona_id": "sm-downtown"}).json()
        self.sid, self.mgr = body["session_id"], body["token"]
        self.tokens = {"sm-downtown": self.mgr}

    def seat(self, persona: str) -> dict[str, str]:
        if persona not in self.tokens:
            res = self.c.post("/api/sessions/persona", headers=auth(self.mgr), json={"persona_id": persona})
            self.tokens[persona] = res.json()["token"]
        return auth(self.tokens[persona])

    @property
    def world(self) -> World:
        world: World = self.c.app.state.sessions.get(self.sid).world  # type: ignore[attr-defined]
        return world

    def jump(self, to: int) -> None:
        self.c.post("/api/sim/clock", headers=auth(self.mgr), json={"action": "jump", "to": to})

    def post(self, persona: str, path: str, body: Any = None) -> Any:
        return self.c.post(path, headers=self.seat(persona), json=body)


def test_tech_day_is_mine_and_only_mine(client: TestClient) -> None:
    d = Day(client)
    day = client.get("/api/tech/day", headers=d.seat("tech-maria")).json()
    jobs = ([day["current"]] if day["current"] else []) + day["queue"]
    assert day["name"] == "Maria Gonzalez" and jobs
    assert all(d.world.repair_orders[j["ro_id"]].tech_id == "t-maria" for j in jobs)
    assert jobs[0]["ro_number"] == "4460" and jobs[0]["next"]["kind"] == "arrives"
    assert client.get("/api/tech/day", headers=d.seat("sm-downtown")).status_code == 403
    assert client.get("/api/tech/day", headers=d.seat("cust-elena")).status_code == 403
    # Another technician can't touch Maria's job, in either direction.
    assert d.post("tech-ravi", "/api/tech/jobs/ro-do-4460/start").status_code == 403
    assert d.post("tech-ravi", "/api/tech/jobs/ro-do-4460/scan", {"code": "90915-25100"}).status_code == 403
    ravi_job = next(ro for ro in d.world.ros_for("downtown") if ro.tech_id == "t-ravi")
    assert d.post("tech-maria", f"/api/tech/jobs/{ravi_job.id}/finish").status_code == 403


def test_start_scan_and_finish(client: TestClient) -> None:
    d = Day(client)
    assert d.post("tech-maria", "/api/tech/jobs/ro-do-4460/start").status_code == 409  # car not here yet
    d.jump(482)
    day = client.get("/api/tech/day", headers=d.seat("tech-maria")).json()
    first = day["queue"][0]
    assert first["can_start"] and first["next"]["kind"] == "pick" and first["next"]["bins"]
    started = d.post("tech-maria", "/api/tech/jobs/ro-do-4460/start").json()
    assert started["status"] == "in_progress" and started["can_finish"]

    right = d.post("tech-maria", "/api/tech/jobs/ro-do-4460/scan", {"code": "90915 25100"}).json()
    assert right["result"] == "right" and right["line"]
    ro = d.world.repair_orders["ro-do-4460"]
    assert any(lp.verified for ln in ro.lines for lp in ln.parts if lp.part_no == "90915-25100")
    wrong = d.post("tech-maria", "/api/tech/jobs/ro-do-4460/scan", {"code": "04465-06135"}).json()
    assert wrong["result"] == "wrong" and wrong["needs"]
    assert any(e.kind == "pick.mismatch" for e in d.world.audit)
    other = next(j for j in day["queue"] if j["ro_number"] != "4460" and j["lines"][0]["parts"])
    other_part = other["lines"][0]["parts"][0]["part_no"]
    if not any(lp.part_no == other_part for ln in ro.lines for lp in ln.parts):
        res = d.post("tech-maria", "/api/tech/jobs/ro-do-4460/scan", {"code": other_part}).json()
        assert res["result"] == "other_job" and res["other_ro"] == other["ro_number"]
    unknown = d.post("tech-maria", "/api/tech/jobs/ro-do-4460/scan", {"code": "NOPE-123"}).json()
    assert unknown["result"] == "unknown"

    done = d.post("tech-maria", "/api/tech/jobs/ro-do-4460/finish").json()
    assert done["status"] == "done"
    after = client.get("/api/tech/day", headers=d.seat("tech-maria")).json()
    assert [j["ro_number"] for j in after["done"]] == ["4460"] and after["flagged_hours"] > 0


def test_empty_bin_starts_the_shortage_flow(client: TestClient) -> None:
    d = Day(client)
    d.jump(482)
    job = client.get("/api/tech/day", headers=d.seat("tech-maria")).json()["queue"][0]
    part = job["lines"][0]["parts"][0]
    lot = d.world.inventory[("downtown", part["part_no"])]
    before = lot.on_hand
    res = d.post("tech-maria", f"/api/tech/jobs/{job['ro_id']}/bin-empty", {"part_no": part["part_no"]})
    assert before > 0 and res.status_code == 200 and lot.on_hand == 0  # an empty bin is empty
    after = res.json()
    left = [p for ln in after["lines"] for p in ln["parts"] if p["part_no"] == part["part_no"]]
    assert left and all(p["state"] != "staged" for p in left), "the same empty bin isn't offered again"
    bad = d.post("tech-maria", f"/api/tech/jobs/{job['ro_id']}/bin-empty", {"part_no": "04465-06135"})
    assert bad.status_code == 400


def _finding(d: Day) -> None:
    d.jump(482)
    d.post("tech-maria", "/api/tech/jobs/ro-do-4460/start")
    d.post(
        "tech-maria",
        "/api/events",
        {
            "type": "RO_LINE_ADDED",
            "store_id": "downtown",
            "payload": {"ro_id": "ro-do-4460", "op": "WATER-PUMP", "found_by": "t-maria"},
        },
    )


def test_customer_sees_only_their_own_story(client: TestClient) -> None:
    d = Day(client)
    _finding(d)
    assert client.get("/api/status", headers=d.seat("sm-downtown")).status_code == 403
    assert client.get("/api/status", headers=d.seat("tech-maria")).status_code == 403
    s = client.get("/api/status", headers=d.seat("cust-elena")).json()
    assert s["ro_number"] == "4460" and s["reason"] == "needs_ok"
    assert any(ln["state"] == "needs_ok" and ln["found_today"] for ln in s["lines"])
    blob = json.dumps(s)
    for internal in ("t-maria", "Maria", "Bay 1", "downtown-b1", "cost", "risk"):
        assert internal not in blob, internal
    # The approval text arrives once a person sends it; the customer answers it here.
    for a in client.get("/api/stores/downtown/actions?state=open", headers=d.seat("sm-downtown")).json():
        if a["type"] == "customer_msg":
            d.post("sm-downtown", f"/api/actions/{a['id']}/decision", {"decision": "approve"})
    s = client.get("/api/status", headers=d.seat("cust-elena")).json()
    ask = next(m for m in s["messages"] if m["intent"] == "additional_work")
    assert ask["status"] == "delivered" and ask["options"]
    assert d.post("cust-elena", f"/api/messages/{ask['id']}/reply", {"option": 0}).status_code == 200
    s = client.get("/api/status", headers=d.seat("cust-elena")).json()
    assert all(ln["state"] != "needs_ok" for ln in s["lines"])
    assert s["reason"] in (None, "waiting_part") and (s["reason"] is None or s["reason_part"])


def _delay_text(d: Day, ro_number: str) -> str:
    w = d.world
    ro = w.ro_by_number(ro_number)
    assert ro is not None
    action = message_action(
        w, ro, MessageIntent.DELAY, w.clock.t, "Tell the customer", "test", arrives=w.clock.t + 120,
        ready=ro.promise_time + 75,
    )  # fmt: skip
    msg = w.messages[str(action.executes["payload"]["message_id"])]  # type: ignore[index]
    msg.status, msg.sent_at = "delivered", w.clock.t
    return msg.id


def test_loaner_changes_what_the_planner_optimizes(client: TestClient) -> None:
    d = Day(client)
    _finding(d)
    msg = _delay_text(d, "4460")
    ro = d.world.repair_orders["ro-do-4460"]
    ro.waiter = True
    assert d.post("cust-elena", f"/api/messages/{msg}/reply", {"option": 1}).status_code == 200
    assert ro.loaner and not ro.waiter
    s = client.get("/api/status", headers=d.seat("cust-elena")).json()
    assert s["loaner"]
    notes = [n for n in d.world.notifications if n.kind == "customer" and n.ro_id == ro.id]
    assert notes and "loaner" in notes[-1].body.lower()
    drafted = [a for a in d.world.actions.values() if a.type.value == "schedule_commit"]
    assert drafted and "took a loaner" in drafted[-1].rationale  # Assist: a re-plan card for the manager
    assert drafted[-1].status.value == "pending_approval"


def test_reschedule_moves_pickup_and_frees_today(client: TestClient) -> None:
    d = Day(client)
    _finding(d)
    ro = d.world.repair_orders["ro-do-4460"]
    msg = _delay_text(d, "4460")
    assert d.post("cust-elena", f"/api/messages/{msg}/reply", {"option": 2}).status_code == 200
    assert ro.rescheduled_to is not None and ro.rescheduled_to >= 1440
    assert ro.promise_time == ro.rescheduled_to
    assert ro.status != ROStatus.CANCELLED  # the car is on the lift: only the pickup moves
    s = client.get("/api/status", headers=d.seat("cust-elena")).json()
    assert s["rescheduled_to"] == ro.rescheduled_to and not s["late"]
    kpis = client.get("/api/stores/downtown/kpis", headers=d.seat("sm-downtown"))
    if kpis.status_code == 200:
        assert kpis.json()["promises_due"] >= 0


def test_the_office_sees_the_customers_answer_on_the_text_it_sent(client: TestClient) -> None:
    """Elena answers on her phone; Alex's inbox shows her answer on the text he sent."""
    d = Day(client)
    w = d.world
    ro = w.ro_by_number("4460")
    assert ro is not None
    action = message_action(
        w, ro, MessageIntent.DELAY, w.clock.t, "Tell the customer", "test", arrives=w.clock.t + 120,
        ready=ro.promise_time + 75,
    )  # fmt: skip
    for event in propose(w, action, w.clock.t):
        ingest(w, event)
    if w.actions[action.id].status.value == "pending_approval":
        assert (
            d.post("sm-downtown", f"/api/actions/{action.id}/decision", {"decision": "approve"}).status_code
            == 200
        )
    msg = str(action.executes["payload"]["message_id"])  # type: ignore[index]
    assert w.messages[msg].status == "delivered"
    assert d.post("cust-elena", f"/api/messages/{msg}/reply", {"option": 1}).status_code == 200
    listed = client.get("/api/stores/downtown/actions", headers=d.seat("sm-downtown")).json()
    sent = next(a for a in listed if a["id"] == action.id)
    assert sent["status"] == "executed" and sent["customer_reply"] == "Elena replied: “Loaner car”"
