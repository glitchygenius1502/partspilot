"""Ask PartsPilot: streamed agent turns (NDJSON), the transcript, status and briefings."""

from __future__ import annotations

from collections.abc import AsyncIterator
from functools import lru_cache, partial
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent.briefing import build
from app.agent.provider import GeminiProvider
from app.agent.runtime import SUGGESTIONS, Conversation, run_turn
from app.agent.tools import ToolContext
from app.agent.voice import live_available
from app.api.deps import Ctx, SessionContext
from app.api.spoken import execute
from app.config import get_settings
from app.domain.agent import AgentStatus, Briefing, TurnError, TurnRecord
from app.domain.models import Role

router = APIRouter(prefix="/api/agent", tags=["agent"])
AGENT_ROLES = {Role.SERVICE_MANAGER, Role.ADVISOR, Role.PARTS_MANAGER, Role.TECHNICIAN, Role.LOT_ASSOCIATE}
Screen = Literal[
    "control_tower", "parts_desk", "impact", "policies", "audit", "repair_order", "tech", "lot", "other"
]


@lru_cache
def provider() -> GeminiProvider:
    return GeminiProvider(get_settings())


def _seat(ctx: SessionContext) -> Conversation:
    if ctx.persona.role not in AGENT_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "PartsPilot chat is for store staff")
    return ctx.session.agent.setdefault(ctx.persona.id, Conversation())


@router.get("/status", response_model=AgentStatus)
async def agent_status(ctx: Ctx) -> AgentStatus:
    convo = _seat(ctx)
    settings = get_settings()
    return AgentStatus(
        llm_enabled=settings.llm_enabled,
        models=list(settings.llm_models) if settings.llm_enabled else [],
        healthy_models=provider().available(),
        turns_left=convo.turns_left(),
        suggestions=SUGGESTIONS.get(ctx.persona.role.value, []),
        voice_live=live_available(),
        voice_model=settings.live_model if settings.llm_enabled else None,
    )


class TurnIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    view: Screen | None = None
    via: Literal["text", "voice"] = "text"  # voice: the browser's own speech recognition (fallback)
    offline: bool = False  # answer with the offline engine (story mode: the same answer every time)


class _Offline:
    """No language model: the turn is answered by PartsPilot's offline engine."""

    def available(self) -> list[str]:
        return []

    def step(self, *_: object) -> AsyncIterator[str]:
        raise RuntimeError("the offline engine never calls a model")


@router.post("/turn")
async def turn(body: TurnIn, ctx: Ctx) -> StreamingResponse:
    """Streams one turn as newline-delimited JSON events (see `AgentEvent`)."""
    convo = _seat(ctx)
    tool_ctx = ToolContext(world=ctx.session.world, persona=ctx.persona, session=ctx.session)
    turn_id = f"turn-{uuid4().hex[:10]}"

    async def lines() -> AsyncIterator[str]:
        try:
            async for event in run_turn(
                tool_ctx,
                convo,
                _Offline() if body.offline else provider(),
                body.text.strip(),
                body.view,
                turn_id,
                via=body.via,
                execute=partial(execute, ctx),
            ):
                yield event.model_dump_json() + "\n"
        except Exception:
            yield (
                TurnError(message="Something went wrong on our side. Try asking again.").model_dump_json()
                + "\n"
            )

    return StreamingResponse(
        lines(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.get("/turns", response_model=list[TurnRecord])
async def turns(ctx: Ctx) -> list[TurnRecord]:
    return _seat(ctx).turns[-40:]


@router.delete("/turns", status_code=status.HTTP_204_NO_CONTENT)
async def reset(ctx: Ctx) -> None:
    ctx.session.agent[ctx.persona.id] = Conversation()
    relay = ctx.session.agent.get(f"voice:{ctx.persona.id}")
    if relay is not None:
        relay.convo = ctx.session.agent[ctx.persona.id]


@router.get("/briefing", response_model=Briefing)
async def briefing(ctx: Ctx, kind: Literal["morning", "end_of_day"] = "morning") -> Briefing:
    _seat(ctx)
    return build(ctx.session.world, ctx.persona.store_id, kind)
