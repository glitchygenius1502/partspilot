from __future__ import annotations

import jwt
from fastapi.testclient import TestClient

from app.domain.models import Role
from tests.conftest import auth


def test_health_reports_llm_config(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["llm_models"], "fallback chain must not be empty"


def test_personas_cover_every_role(client: TestClient) -> None:
    roles = {p["role"] for p in client.get("/api/personas").json()}
    assert roles == {r.value for r in Role}  # every role has a seat to try it from


def test_session_world_has_group_shape(client: TestClient, session: dict[str, object]) -> None:
    h = auth(session["token"])
    stores = client.get("/api/stores", headers=h).json()
    assert {s["id"] for s in stores if s["group_id"] == "summit"} == {"downtown", "northgate", "westside"}
    assert {s["id"] for s in stores if s["group_id"] == "network"} == {"roundrock", "hillcountry"}
    bays = client.get("/api/stores/downtown/bays", headers=h).json()
    assert len(bays) == 12
    assert {b["type"] for b in bays} == {"general", "express", "alignment", "ev_hv"}
    techs = client.get("/api/stores/downtown/technicians", headers=h).json()
    assert len(techs) == 8


def test_requests_without_valid_token_are_rejected(client: TestClient, session: dict[str, object]) -> None:
    assert client.get("/api/stores").status_code == 401
    assert client.get("/api/stores", headers=auth("not-a-token")).status_code == 401
    forged = jwt.encode(
        {"sid": session["session_id"], "persona": "sm-downtown", "exp": 9999999999},
        "a-different-secret-that-is-long-enough-for-hs256",
        algorithm="HS256",
    )
    assert client.get("/api/stores", headers=auth(forged)).status_code == 401


def test_sessions_are_isolated(client: TestClient) -> None:
    a = client.post("/api/sessions", json={"persona_id": "sm-downtown"}).json()
    b = client.post("/api/sessions", json={"persona_id": "sm-downtown"}).json()
    client.post(
        "/api/events",
        headers=auth(a["token"]),
        json={
            "type": "VENDOR_ETA_CHANGED",
            "store_id": "downtown",
            "payload": {"inbound_id": "in-ls-1400-pads", "eta_p50": 870, "eta_p80": 900},
        },
    )
    assert client.get("/api/sessions/me", headers=auth(a["token"])).json()["event_count"] == 1
    assert client.get("/api/sessions/me", headers=auth(b["token"])).json()["event_count"] == 0


def test_persona_switch_keeps_the_same_world(client: TestClient, session: dict[str, object]) -> None:
    res = client.post(
        "/api/sessions/persona", headers=auth(session["token"]), json={"persona_id": "pm-northgate"}
    )
    assert res.status_code == 200
    switched = res.json()
    assert switched["session_id"] == session["session_id"]
    assert switched["persona"]["role"] == "parts_manager"


def test_event_ingestion_broadcasts_over_websocket(client: TestClient, session: dict[str, object]) -> None:
    token = session["token"]
    with client.websocket_connect("/api/ws", subprotocols=["partspilot", f"auth.{token}"]) as ws:
        assert ws.receive_json()["kind"] == "hello"
        assert ws.receive_json()["kind"] == "clock"
        res = client.post(
            "/api/events",
            headers=auth(token),
            json={
                "type": "RO_LINE_ADDED",
                "store_id": "downtown",
                "t": 620,
                "payload": {"ro_no": "4460", "op": "WATER-PUMP"},
            },
        )
        assert res.status_code == 202
        msg = ws.receive_json()
        assert msg["kind"] == "event"
        assert msg["event"]["type"] == "RO_LINE_ADDED"
        delta = ws.receive_json()
        assert delta["kind"] == "delta"
        assert any(
            r["number"] == "4460" and r["status"] == "waiting_on_parts" for r in delta["repair_orders"]
        )
        ws.send_text("ping")
        assert ws.receive_json()["kind"] == "pong"


def test_websocket_rejects_bad_token(client: TestClient) -> None:
    import pytest
    from starlette.websockets import WebSocketDisconnect

    for protocols in (["partspilot", "auth.bad"], ["partspilot"], []):
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect("/api/ws", subprotocols=protocols) as ws,
        ):
            ws.receive_json()


def test_websocket_never_accepts_token_in_url(client: TestClient, session: dict[str, object]) -> None:
    import pytest
    from starlette.websockets import WebSocketDisconnect

    url = f"/api/ws?token={session['token']}"
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(url) as ws:
        ws.receive_json()


def test_session_token_outlives_idle_window(client: TestClient, session: dict[str, object]) -> None:
    import time

    from app.config import get_settings

    remaining_h = (int(str(session["expires_at"])) - time.time()) / 3600
    assert remaining_h > get_settings().session_ttl_minutes / 60


def test_publish_from_worker_thread_reaches_subscriber() -> None:
    """Engines run in threads; their publishes must be marshalled onto the loop safely."""
    import asyncio
    import threading

    from app.data.scenario import build_world
    from app.domain.ws import WsPong

    async def scenario() -> str:
        world = build_world()
        queue = world.subscribe()
        threading.Thread(target=lambda: world.publish(WsPong())).start()
        message = await asyncio.wait_for(queue.get(), timeout=2)
        return message.kind

    assert asyncio.run(scenario()) == "pong"


def test_slow_subscriber_gets_resync_instead_of_going_stale() -> None:
    import asyncio

    from app.data.scenario import build_world
    from app.domain.ws import WsPong
    from app.sim.world import SUBSCRIBER_BUFFER

    async def scenario() -> list[str]:
        world = build_world()
        queue = world.subscribe()
        for _ in range(SUBSCRIBER_BUFFER + 5):
            world.publish(WsPong())
        return [queue.get_nowait().kind for _ in range(queue.qsize())]

    kinds = asyncio.run(scenario())
    assert "resync" in kinds and len(kinds) < SUBSCRIBER_BUFFER
