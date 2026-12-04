"""PartsPilot as an MCP server: any agent platform (Tekion's own included) can ask what's at risk,
where a part is, what a re-plan would do, and prepare the fix, through the same tools the
built-in agent uses.

Same guarantees as the chat: every call runs as the signed-in staff seat behind the bearer token
(a PartsPilot session token; customers are refused), outputs are scrubbed of customer identity, and
nothing executes. Transfers, orders, texts and plans come back as prepared items that a person
approves in PartsPilot; approval is not a tool here either.

    POST /mcp/  (Streamable HTTP, JSON responses, stateless)   Authorization: Bearer <session token>
"""

from __future__ import annotations

import inspect
from typing import Annotated, Any
from urllib.parse import urlsplit

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import Field
from pydantic_core import PydanticUndefined
from starlette.applications import Starlette

from app.agent.tools import TOOLS, Tool, ToolContext, ToolError, call, customer_names, scrub
from app.config import get_settings
from app.domain.agent import ActionCard, AgentCard, BookingCard, ConfirmLineCard, LotUpdateCard, PlanCard
from app.domain.models import Role
from app.security import PERSONAS, InvalidToken, verify_token
from app.sessions import SessionManager

UI_ONLY = {"navigate"}  # moves the PartsPilot screen; meaningless to another agent
SCOPE = "partspilot"


class SessionTokens:
    """Bearer tokens are PartsPilot session tokens: signed, expiring, tied to one sandbox and seat."""

    def __init__(self, manager: SessionManager) -> None:
        self.manager = manager

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            claims = verify_token(token)
        except InvalidToken:
            return None
        persona = PERSONAS.get(claims.persona)
        if self.manager.get(claims.sid) is None or persona is None or persona.role == Role.CUSTOMER:
            return None
        return AccessToken(
            token=token, client_id=persona.id, scopes=[SCOPE], expires_at=claims.exp, subject=persona.id
        )


def _card(card: AgentCard, names: Any) -> dict[str, Any] | None:
    if isinstance(card, ActionCard):
        a = card.action
        return {
            "kind": a.type.value,
            "action_id": a.id,
            "summary": scrub(a.summary, names),
            "status": a.status.value,
            "next": "A person approves or rejects it in PartsPilot's inbox.",
        }
    if isinstance(card, PlanCard):
        return {
            "kind": "plan",
            "plan_id": card.plan_id,
            "headline": card.headline,
            "changes": card.changes,
            "next": "A service manager or advisor applies or discards it on the PartsPilot board.",
        }
    if isinstance(card, LotUpdateCard):
        return {
            "kind": "lot_update",
            "stock_no": card.stock_no,
            "vehicle": card.label,
            "work": card.work,
            "next": "The lot associate or an advisor logs it in PartsPilot.",
        }
    if isinstance(card, BookingCard):
        return {
            "kind": "visit_quote",
            "quote_id": card.quote.id,
            "vehicle": card.quote.vehicle_label,
            "offer": card.label,
            "next": "An advisor books it in PartsPilot (a quote changes nothing until then).",
        }
    if isinstance(card, ConfirmLineCard):
        return {
            "kind": "new_work",
            "ro_number": card.ro_number,
            "work": card.description,
            "parts": card.parts,
            "next": "The technician or advisor confirms it in PartsPilot.",
        }
    return None


def _handler(manager: SessionManager, tool: Tool) -> Any:
    async def run(**kwargs: Any) -> dict[str, Any]:
        access = get_access_token()
        if access is None:  # the transport already refuses this; never run without a seat
            raise ToolError("not signed in")
        claims = verify_token(access.token)
        session = manager.get(claims.sid)
        persona = PERSONAS[claims.persona]
        if session is None:
            raise ToolError("that PartsPilot session has ended")
        session.touch()
        ctx = ToolContext(world=session.world, persona=persona, session=session)
        args = {k: v for k, v in kwargs.items() if v is not None}
        try:
            result = await call(ctx, tool.name, args)
        except ToolError as exc:
            return {"error": str(exc)}
        names = customer_names(session.world)
        prepared = [c for c in (_card(card, names) for card in result.cards) if c is not None]
        out: dict[str, Any] = {"result": result.data, "summary": scrub(result.summary, names)}
        if prepared:
            out["prepared"] = prepared
        return out

    # A real signature, so MCP clients see the same argument schema the built-in agent does.
    params = []
    hints: dict[str, Any] = {}
    for name, field in tool.args.model_fields.items():
        hint = (
            Annotated[field.annotation, Field(description=field.description)]
            if field.description
            else field.annotation
        )
        default = inspect.Parameter.empty if field.is_required() else field.default
        if default is PydanticUndefined:
            default = None
        params.append(
            inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY, default=default, annotation=hint)
        )
        hints[name] = hint
    run.__signature__ = inspect.Signature(params, return_annotation=dict[str, Any])  # type: ignore[attr-defined]
    run.__annotations__ = {**hints, "return": dict[str, Any]}
    run.__name__ = tool.name
    run.__doc__ = tool.description
    return run


def build(manager: SessionManager) -> tuple[MCPServer[Any], Starlette]:
    s = get_settings()
    origin = f"http://{s.host}:{s.port}"
    server: MCPServer[Any] = MCPServer(
        name="PartsPilot",
        instructions=(
            "Service parts shortage resolver for a car dealer group (Tekion ARC). Ask what's at risk, "
            "explain a repair order, find sources for a part, compare options, and prepare transfers, "
            "orders, customer texts or a re-plan. Nothing you prepare runs until a person approves it "
            "in PartsPilot. Customer names and contact details are never returned."
        ),
        token_verifier=SessionTokens(manager),
        auth=AuthSettings(
            issuer_url=origin,
            resource_server_url=f"{origin}/mcp",
            required_scopes=[SCOPE],
            validate_token_resource=False,
        ),
    )
    for tool in TOOLS.values():
        if tool.name not in UI_ONLY:
            server.add_tool(_handler(manager, tool), name=tool.name, description=tool.description)
    # Loopback on any port (the server may run on another port than the configured one), plus any
    # names configured for a deployment. Other hosts stay refused: DNS-rebinding protection holds.
    hosts = [f"{h}:*" for h in ("127.0.0.1", "localhost")] + list(s.mcp_hosts)
    hosts += [urlsplit(o).netloc for o in s.cors_origins]  # the frontend's own proxy
    app = server.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=hosts,
            allowed_origins=[*s.cors_origins, origin, "http://127.0.0.1:*", "http://localhost:*"],
        ),
        host=s.host,
    )
    return server, app
