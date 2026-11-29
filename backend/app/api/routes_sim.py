"""The simulator: the shop clock and the disruption menu (demo controls, staff seats only)."""

from __future__ import annotations

import random
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.api.deps import Ctx, SessionContext
from app.domain.base import ApiModel
from app.domain.events import Event
from app.domain.models import Minute, Role
from app.domain.sim import ClockState
from app.sim.disruptions import MENU, NoTarget, inject, menu_state
from app.sim.handlers import EventError

router = APIRouter(prefix="/api/sim", tags=["simulator"])
STAFF = {Role.SERVICE_MANAGER, Role.ADVISOR, Role.PARTS_MANAGER, Role.TECHNICIAN}


def _staff(ctx: SessionContext) -> None:
    if ctx.persona.role not in STAFF:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "the simulator is run from a staff seat")


@router.get("/clock", response_model=ClockState)
async def get_clock(ctx: Ctx) -> ClockState:
    return ctx.session.runner.state()


class ClockIn(BaseModel):
    action: Literal["play", "pause", "step", "jump", "disruptions"]
    speed: float | None = Field(None, gt=0, le=600)
    minutes: int | None = Field(None, ge=1, le=240)
    to: Minute | None = Field(None, ge=0, le=24 * 60)
    on: bool | None = None


@router.post("/clock", response_model=ClockState)
async def control_clock(body: ClockIn, ctx: Ctx) -> ClockState:
    _staff(ctx)
    runner = ctx.session.runner
    match body.action:
        case "play":
            runner.play(body.speed)
        case "pause":
            runner.pause()
        case "step":
            runner.step(body.minutes or 15)
        case "jump":
            if body.to is None or body.to <= ctx.session.world.clock.t:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "the clock only moves forward")
            runner.advance(body.to)
        case "disruptions":
            runner.set_disruptions(bool(body.on))
    return runner.state()


class Disruption(ApiModel):
    kind: str
    label: str
    detail: str
    available: bool
    why: str = ""


@router.get("/disruptions", response_model=list[Disruption])
async def disruptions(ctx: Ctx) -> list[Disruption]:
    _staff(ctx)
    return [Disruption(**d) for d in menu_state(ctx.session.world)]


class DisruptIn(BaseModel):
    kind: str = Field(max_length=40)


class DisruptOut(ApiModel):
    kind: str
    label: str
    text: str
    event: Event


@router.post("/disruptions", response_model=DisruptOut)
async def disrupt(body: DisruptIn, ctx: Ctx) -> DisruptOut:
    _staff(ctx)
    if body.kind not in MENU:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown disruption")
    world = ctx.session.world
    try:
        event, text = inject(world, body.kind, random.Random(f"{world.seed}:{world.version}:{body.kind}"))
        ctx.session.arc.ingest(event)
    except (NoTarget, EventError) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return DisruptOut(kind=body.kind, label=MENU[body.kind][0], text=text, event=event)
