"""Session WebSocket: pushes world events and clock ticks; answers pings.

Auth travels in the `Sec-WebSocket-Protocol` header (`partspilot`, `auth.<token>`), never in the
URL, so session tokens don't end up in access logs or browser history.
"""

from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.api.deps import resolve_context
from app.domain.ws import WsClock, WsHello, WsPong
from app.sessions import SessionManager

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


@router.websocket("/api/ws")
async def session_socket(websocket: WebSocket) -> None:
    manager: SessionManager = websocket.app.state.sessions
    token = token_from_protocols(websocket.headers.get("sec-websocket-protocol"))
    try:
        if token is None:
            raise HTTPException(401)
        ctx = resolve_context(token, manager)
    except HTTPException:
        # Reject before accepting: no session, no socket.
        await websocket.close(code=_POLICY_VIOLATION)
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
            message = await queue.get()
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
