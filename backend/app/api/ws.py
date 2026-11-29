"""Session WebSocket: pushes world events and clock ticks; answers pings.

Auth travels in the `Sec-WebSocket-Protocol` header (`partspilot`, `auth.<token>`), never in the
URL, so session tokens don't end up in access logs or browser history.
"""

from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.api.deps import resolve_context
from app.domain.models import Role
from app.domain.ws import WsClock, WsDelta, WsEvent, WsHello, WsPong
from app.security import Persona
from app.sessions import SessionManager
from app.sim.world import WsOutbound

router = APIRouter()

PROTOCOL = "partspilot"
_AUTH_PREFIX = "auth."
_POLICY_VIOLATION = 1008


def token_from_protocols(header: str | None) -> str | None:
    if not header:
        return None
    offered = [p.strip() for p in header.split(",")]
    if PROTOCOL not in offered:
        return None
    for proto in offered:
        if proto.startswith(_AUTH_PREFIX):
            return proto[len(_AUTH_PREFIX) :]
    return None


def scoped(message: WsOutbound, persona: Persona) -> WsOutbound | None:
    """What this seat may see. Staff see the group's shop floor but only their own store's inbox,
    notifications and policy; a customer sees their own repair order and the texts sent to them."""
    if isinstance(message, WsEvent):
        return None if persona.role == Role.CUSTOMER else message
    if not isinstance(message, WsDelta):
        return message
    if persona.role == Role.CUSTOMER:
        mine = {ro.id for ro in message.repair_orders if ro.number == persona.ro_number}
        return message.model_copy(
            update={
                "store_ids": [],
                "repair_orders": [ro for ro in message.repair_orders if ro.id in mine],
                "risks": [],
                "removed_risks": [],
                "transfers": [],
                "inbound": [],
                "actions": [],
                "messages": [
                    m
                    for m in message.messages
                    if m.ro_number == persona.ro_number and m.status in ("delivered", "replied")
                ],
                "shelf_checks": [],
                "notifications": [],
                "policies": [],
                "audit_seq": 0,
            }
        )
    own = persona.store_id
    return message.model_copy(
        update={
            "actions": [a for a in message.actions if a.store_id == own],
            "notifications": [n for n in message.notifications if n.store_id == own],
            "shelf_checks": [c for c in message.shelf_checks if c.store_id == own],
            "policies": [p for p in message.policies if p.store_id == own],
        }
    )


@router.websocket("/api/ws")
async def session_socket(websocket: WebSocket) -> None:
    manager: SessionManager = websocket.app.state.sessions
    token = token_from_protocols(websocket.headers.get("sec-websocket-protocol"))
    try:
        if token is None:
            raise HTTPException(401)
        ctx = resolve_context(token, manager)
    except HTTPException:
        # Accept only to close with a clear code: browsers report a refused handshake as 1006, which
        # looks like a network blip and would make the client retry forever. Nothing is sent.
        await websocket.accept(subprotocol=PROTOCOL)
        await websocket.close(code=_POLICY_VIOLATION, reason="session expired")
        return

    await websocket.accept(subprotocol=PROTOCOL)
    world = ctx.session.world
    queue = world.subscribe()
    # Every outbound frame goes through the queue, so only one task ever writes to the socket.
    queue.put_nowait(
        WsHello(
            session_id=ctx.session.id,
            persona=ctx.persona.id,
            role=ctx.persona.role,
            store_id=ctx.persona.store_id,
            clock=world.clock.t,
        )
    )
    queue.put_nowait(WsClock(clock=world.clock.t, running=world.clock.running, speed=world.clock.speed))

    async def pump() -> None:
        while True:
            message = scoped(await queue.get(), ctx.persona)
            if message is not None:
                await websocket.send_text(message.model_dump_json())

    sender = asyncio.create_task(pump())
    try:
        while True:
            text = await websocket.receive_text()
            ctx.session.touch()
            if text == "ping" and not queue.full():
                queue.put_nowait(WsPong())
    except WebSocketDisconnect:
        pass
    finally:
        sender.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await sender
        world.unsubscribe(queue)
