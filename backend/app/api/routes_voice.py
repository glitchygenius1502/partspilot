"""Voice socket: the browser's mic in, PartsPilot's spoken replies out (relayed through Gemini Live).

Auth is the session token in `Sec-WebSocket-Protocol`, as on the session socket. Tokens aren't
cookies, so another site can't ride a signed-in tab; the Origin is still checked as a second
line. Binary frames are audio (16 kHz PCM in, 24 kHz PCM out); text frames are JSON events.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from functools import partial
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, WebSocket
from starlette.websockets import WebSocketState

from app.agent.runtime import Conversation
from app.agent.tools import ToolContext
from app.agent.voice import VoiceRelay, VoiceUnavailable, close_message, gemini_connect, live_available
from app.api.deps import SessionContext, resolve_context
from app.api.routes_agent import AGENT_ROLES
from app.api.spoken import execute
from app.api.ws import PROTOCOL, token_from_protocols
from app.config import get_settings
from app.domain.agent import VoiceClosed
from app.domain.base import ApiModel
from app.sessions import SessionManager

router = APIRouter()
_POLICY_VIOLATION = 1008


def origin_ok(websocket: WebSocket) -> bool:
    """No Origin (not a browser), the app's own host, or a configured frontend origin."""
    origin = websocket.headers.get("origin")
    if not origin:
        return True
    if origin in get_settings().cors_origins:
        return True
    return urlsplit(origin).netloc == websocket.headers.get("host", "")


class _Out:
    """Serializes writes: audio, transcripts and tool events come from different tasks."""

    def __init__(self, websocket: WebSocket) -> None:
        self.ws = websocket
        self.lock = asyncio.Lock()

    async def json(self, event: ApiModel) -> None:
        async with self.lock:
            await self.ws.send_text(event.model_dump_json())

    async def audio(self, data: bytes) -> None:
        async with self.lock:
            await self.ws.send_bytes(data)


async def _refuse(websocket: WebSocket, reason: str) -> None:
    # Accept only to close with a clear code (a refused handshake looks like a network blip).
    await websocket.accept(subprotocol=PROTOCOL)
    await websocket.close(code=_POLICY_VIOLATION, reason=reason)


@router.websocket("/api/voice/ws")
async def voice_socket(websocket: WebSocket) -> None:
    manager: SessionManager = websocket.app.state.sessions
    token = token_from_protocols(websocket.headers.get("sec-websocket-protocol"))
    if not origin_ok(websocket):
        await _refuse(websocket, "origin not allowed")
        return
    try:
        if token is None:
            raise HTTPException(401)
        ctx: SessionContext = resolve_context(token, manager)
    except HTTPException:
        await _refuse(websocket, "session expired")
        return
    if ctx.persona.role not in AGENT_ROLES:
        await _refuse(websocket, "PartsPilot voice is for store staff")
        return

    await websocket.accept(subprotocol=PROTOCOL)
    out = _Out(websocket)
    settings = get_settings()
    if not live_available():
        await out.json(VoiceClosed(reason="unavailable", message=close_message("unavailable")))
        await websocket.close()
        return

    session = ctx.session
    convo: Conversation = session.agent.setdefault(ctx.persona.id, Conversation())
    seat = f"voice:{ctx.persona.id}"
    previous: VoiceRelay | None = session.agent.get(seat)
    if previous is not None:
        previous.stop("replaced")
    relay = VoiceRelay(
        ctx=ToolContext(world=session.world, persona=ctx.persona, session=session),
        convo=convo,
        out=out,
        connect=gemini_connect,
        model=settings.live_model,
        execute=partial(execute, ctx),
    )
    session.agent[seat] = relay

    async def inbound() -> AsyncIterator[bytes | str]:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return
            session.touch()
            if message.get("bytes") is not None:
                yield message["bytes"]
            elif message.get("text") is not None:
                yield message["text"]

    closed = VoiceClosed(reason="bye")
    try:
        reason = await relay.run(inbound())
        closed = VoiceClosed(reason=reason, message=close_message(reason))
    except VoiceUnavailable as exc:
        closed = VoiceClosed(reason="unavailable", message=f"{exc}. {close_message('unavailable')}")
    except Exception:
        closed = VoiceClosed(reason="error", message=close_message("error"))
    finally:
        if session.agent.get(seat) is relay:
            session.agent.pop(seat, None)
        if websocket.client_state == WebSocketState.CONNECTED:
            with contextlib.suppress(Exception):
                await out.json(closed)
                await websocket.close()
