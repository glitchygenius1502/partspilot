"""v3 Phase E: security headers, the session-creation rate limit, the packaged app's static
serving (SPA fallback, CSP, no traversal) and session isolation."""

from __future__ import annotations

import time
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app
from tests.conftest import auth


def test_every_response_carries_the_security_headers(client: TestClient) -> None:
    for path in ("/api/health", "/api/personas", "/api/public/summary"):
        res = client.get(path)
        assert res.headers["x-content-type-options"] == "nosniff"
        assert res.headers["x-frame-options"] == "DENY"
        assert res.headers["referrer-policy"] == "strict-origin-when-cross-origin"
        assert "microphone=(self)" in res.headers["permissions-policy"]
    assert client.get("/api/health").headers["cache-control"] == "no-store"
    assert "public" in client.get("/api/public/summary").headers["cache-control"]  # its own choice wins


def test_starting_sessions_is_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PP_SESSION_RATE_PER_CLIENT", "3")
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as c:
            for _ in range(3):
                assert c.post("/api/sessions", json={"persona_id": "sm-downtown"}).status_code == 201
            limited = c.post("/api/sessions", json={"persona_id": "sm-downtown"})
            assert limited.status_code == 429 and int(limited.headers["retry-after"]) >= 1
    finally:
        get_settings.cache_clear()


def test_the_packaged_app_serves_the_frontend_with_a_strict_csp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        '<!doctype html><html><head><script>document.documentElement.classList.add("dark")</script>'
        '<script type="module" src="/assets/app.js"></script></head><body><div id="root"></div></body></html>'
    )
    (dist / "assets" / "app.js").write_text("console.log('app')")
    (tmp_path / "secret.txt").write_text("not for you")
    monkeypatch.setenv("PP_STATIC_DIR", str(dist))
    monkeypatch.setenv("PP_CORS_ORIGINS", "https://partspilot.example.com")
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as c:
            page = c.get("/app/lot")  # a client-side route, as on a reload
            assert page.status_code == 200 and 'id="root"' in page.text
            csp = page.headers["content-security-policy"]
            assert (
                "script-src 'self' 'sha256-" in csp
                and "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]
            )
            assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp
            # The site's own live socket is named outright; nothing else is allowed to connect.
            assert "connect-src 'self' wss://partspilot.example.com;" in csp
            asset = c.get("/assets/app.js")
            assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]
            assert c.get("/assets/missing.js").status_code == 404  # files don't fall back to the page
            assert c.get("/api/nope").status_code == 404 and "root" not in c.get("/api/nope").text
            for bare in ("/api", "/api/", "/mcp"):  # API paths never get the page
                assert 'id="root"' not in c.get(bare, follow_redirects=False).text, bare
            for sneaky in ("/../secret.txt", "/%2e%2e/secret.txt", "/assets/..%2f..%2fsecret.txt"):
                res = c.get(sneaky)
                assert "not for you" not in res.text, sneaky
            assert c.get("/api/health").json()["status"] == "ok"  # the API still wins
    finally:
        get_settings.cache_clear()


def test_one_sessions_token_never_reaches_another_session(client: TestClient) -> None:
    a = client.post("/api/sessions", json={"persona_id": "sm-downtown"}).json()
    b = client.post("/api/sessions", json={"persona_id": "sm-downtown"}).json()
    assert a["session_id"] != b["session_id"]
    # Change A's day; B's is untouched.
    assert client.post("/api/scenario/script/book-brakes", headers=auth(a["token"])).status_code == 200
    a_ros = {
        r["number"]
        for r in client.get("/api/stores/downtown/board", headers=auth(a["token"])).json()["repair_orders"]
    }
    b_ros = {
        r["number"]
        for r in client.get("/api/stores/downtown/board", headers=auth(b["token"])).json()["repair_orders"]
    }
    assert "4485" in a_ros and "4485" not in b_ros
    # A token claiming B's session but not signed by the server is refused.
    forged = jwt.encode(
        {
            "sid": b["session_id"],
            "persona": "sm-downtown",
            "role": "service_manager",
            "store_id": "downtown",
            "exp": int(time.time()) + 600,
        },
        "a-guessed-secret-that-is-long-enough-to-sign",
        algorithm="HS256",
    )
    assert client.get("/api/stores/downtown/board", headers=auth(forged)).status_code == 401
    # The live feed says which session it belongs to, and it's the token's own.
    with client.websocket_connect("/api/ws", subprotocols=["partspilot", f"auth.{a['token']}"]) as ws:
        assert ws.receive_json()["session_id"] == a["session_id"]


def test_the_deployed_site_knows_its_own_address_and_fits_its_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.config import Settings
    from app.sessions import room_for

    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://partspilot.onrender.com")
    assert "https://partspilot.onrender.com" in Settings().cors_origins
    limit = tmp_path / "memory.max"
    limit.write_text(str(512 * 1024 * 1024))  # a 512 MB plan
    assert room_for((str(limit),)) == 7
    limit.write_text(str(2 * 1024**3))  # 2 GB
    assert room_for((str(limit),)) == 45
    limit.write_text("max")  # no limit
    assert room_for((str(limit),)) > 1000


def test_a_full_demo_lets_a_newcomer_in_and_a_pasted_key_is_trimmed(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    from app.config import Settings
    from app.sessions import IDLE_MAKE_ROOM_S, SessionLimitReached, SessionManager

    monkeypatch.setenv("GEMINI_API_KEY", "  abc123\n")
    assert Settings().gemini_api_key.get_secret_value() == "abc123"
    manager = SessionManager(ttl_minutes=30, max_sessions=2)
    first, second = manager.create(), manager.create()
    with pytest.raises(SessionLimitReached):  # both busy: nobody is pushed out
        manager.create()
    first.last_seen = time.time() - IDLE_MAKE_ROOM_S - 1  # idle a while: it makes room
    third = manager.create()
    assert manager.get(first.id) is None and manager.get(second.id) and manager.get(third.id)
