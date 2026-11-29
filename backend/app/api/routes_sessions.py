from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel

from app.api.deps import Ctx, Manager
from app.config import get_settings
from app.domain.base import ApiModel
from app.domain.models import Minute, Role
from app.security import PERSONAS, Persona, issue_token
from app.sessions import SessionLimitReached

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


class SessionCreate(BaseModel):
    persona_id: str
    scenario: str = "demo_day"
    seed: int = 42


class PersonaSwitch(BaseModel):
    persona_id: str


class SessionOut(ApiModel):
    token: str
    expires_at: int
    session_id: str
    persona: Persona
    scenario: str
    seed: int
    clock: Minute


def _persona_or_404(persona_id: str) -> Persona:
    persona = PERSONAS.get(persona_id)
    if persona is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown persona '{persona_id}'")
    return persona


@router.post("", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
async def create_session(body: SessionCreate, manager: Manager, request: Request) -> SessionOut:
    persona = _persona_or_404(body.persona_id)
    client = request.client.host if request.client else "unknown"
    wait = request.app.state.session_limit.check(client)
    if wait is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "too many new demo sessions from here; try again in a minute",
            headers={"Retry-After": str(int(wait))},
        )
    try:
        session = manager.create(body.scenario, body.seed)
    except SessionLimitReached as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "demo is at capacity; try again shortly"
        ) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    settings = get_settings()
    if settings.dispatcher_live:
        session.dispatcher.start()
    token, exp = issue_token(session.id, persona, settings.session_token_hours * 60)
    w = session.world
    return SessionOut(
        token=token,
        expires_at=exp,
        session_id=session.id,
        persona=persona,
        scenario=w.scenario,
        seed=w.seed,
        clock=w.clock.t,
    )


@router.post("/persona", response_model=SessionOut)
async def switch_persona(body: PersonaSwitch, ctx: Ctx) -> SessionOut:
    """Same world, different seat: the parts manager sees the request the service manager just sent."""
    persona = _persona_or_404(body.persona_id)
    token, exp = issue_token(ctx.session.id, persona, get_settings().session_token_hours * 60)
    w = ctx.session.world
    return SessionOut(
        token=token,
        expires_at=exp,
        session_id=ctx.session.id,
        persona=persona,
        scenario=w.scenario,
        seed=w.seed,
        clock=w.clock.t,
    )


class SessionInfo(ApiModel):
    session_id: str
    persona: Persona
    role: Role
    store_id: str
    scenario: str
    seed: int
    clock: Minute
    event_count: int


@router.get("/me", response_model=SessionInfo)
async def me(ctx: Ctx) -> SessionInfo:
    w = ctx.session.world
    return SessionInfo(
        session_id=ctx.session.id,
        persona=ctx.persona,
        role=ctx.persona.role,
        store_id=ctx.persona.store_id,
        scenario=w.scenario,
        seed=w.seed,
        clock=w.clock.t,
        event_count=len(w.events),
    )
