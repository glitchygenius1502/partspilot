"""M9: PartsPilot's tools over MCP: the bearer token is a staff session, outputs are scrubbed, and
prepared work waits for a person exactly as it does in chat."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest

from app.domain.models import ActionStatus
from app.main import create_app
from app.security import PERSONAS

ACCEPT = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


class Mcp:
    def __init__(self, http: httpx.AsyncClient, token: str | None) -> None:
        self.http, self.n = http, 0
        self.headers = {**ACCEPT, **({"Authorization": f"Bearer {token}"} if token else {})}

    async def rpc(self, method: str, params: dict[str, Any] | None = None, **headers: str) -> httpx.Response:
        self.n += 1
        body = {"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}}
        return await self.http.post("/mcp/", json=body, headers={**self.headers, **headers})

    async def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        res = await self.rpc("tools/call", {"name": name, "arguments": args})
        payload: dict[str, Any] = json.loads(res.json()["result"]["content"][0]["text"])
        return payload


@asynccontextmanager
async def running() -> AsyncIterator[tuple[httpx.AsyncClient, Any]]:
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
            yield client, app


async def _token(http: httpx.AsyncClient, persona: str) -> str:
    return str((await http.post("/api/sessions", json={"persona_id": persona})).json()["token"])


@pytest.mark.anyio
async def test_mcp_needs_a_staff_session() -> None:
    async with running() as (client, _):
        assert (await Mcp(client, None).rpc("tools/list")).status_code == 401
        assert (await Mcp(client, "not-a-token").rpc("tools/list")).status_code == 401
        assert (await Mcp(client, await _token(client, "cust-elena")).rpc("tools/list")).status_code == 401
        staff = Mcp(client, await _token(client, "sm-downtown"))
        res = await staff.rpc("tools/list")
        names = {t["name"] for t in res.json()["result"]["tools"]}
        assert "list_at_risk_ros" in names and "propose_plan" in names and "navigate" not in names
        # DNS rebinding: a page on another host can't drive the loopback server through the browser.
        assert (await staff.rpc("tools/list", Host="evil.example")).status_code >= 400


@pytest.mark.anyio
async def test_mcp_prepares_but_never_executes_and_never_names_customers() -> None:
    async with running() as (client, app):
        body = (await client.post("/api/sessions", json={"persona_id": "sm-downtown"})).json()
        agent = Mcp(client, body["token"])
        world = app.state.sessions.get(body["session_id"]).world
        step = next(s for s in world.script if s.id == "book-brakes")
        await client.post(
            f"/api/scenario/script/{step.id}", headers={"Authorization": f"Bearer {body['token']}"}
        )
        risks = await agent.call("list_at_risk_ros", {})
        assert any(r["ro"] == "4485" for r in risks["result"]["at_risk"])
        prepared = await agent.call("propose_sourcing", {"ro_number": "4485"})
        item = prepared["prepared"][0]
        assert item["kind"] == "transfer_request" and "approves" in item["next"]
        assert world.actions[item["action_id"]].status == ActionStatus.PENDING_APPROVAL
        plan = await agent.call("propose_plan", {})
        assert (
            plan["prepared"][0]["kind"] == "plan"
            and world.plans[plan["prepared"][0]["plan_id"]].status == "proposed"
        )
        text = json.dumps([risks, prepared, plan, await agent.call("explain_ro", {"ro_number": "4485"})])
        staff = {n for p in PERSONAS.values() for n in p.name.split()} | {
            n for t in world.technicians.values() for n in t.name.split()
        }
        for c in world.customers.values():
            if c.first_name not in staff:  # a technician called Daniel stays Daniel
                assert not re.search(rf"\b{re.escape(c.first_name)}\b", text), c.first_name
        bad = await agent.call("explain_ro", {"ro_number": "9999"})
        assert "error" in bad


@pytest.mark.anyio
async def test_mcp_answers_on_any_loopback_port() -> None:
    async with running() as (http, _):
        token = await _token(http, "sm-downtown")
        mcp = Mcp(http, token)
        res = await mcp.rpc("tools/list", Host="127.0.0.1:5190")  # served through another port
        assert res.status_code == 200
        bad = await mcp.rpc("tools/list", Host="evil.example:5190")  # DNS rebinding stays refused
        assert bad.status_code == 421
