"""Request dependencies: resolve the caller's sandbox session from the signed token.

Everything here and every route that touches a World is `async`, so world state is only ever
mutated on the event-loop thread (sync handlers would run in a thread pool).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.security import PERSONAS, InvalidToken, Persona, TokenClaims, verify_token
from app.sessions import Session, SessionManager

_bearer = HTTPBearer(auto_error=False)


async def get_manager(request: Request) -> SessionManager:
    manager: SessionManager = request.app.state.sessions
    return manager


@dataclass
class SessionContext:
    session: Session
    claims: TokenClaims
    persona: Persona


def resolve_context(token: str, manager: SessionManager) -> SessionContext:
    try:
        claims = verify_token(token)
    except InvalidToken as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or expired session token") from exc
    session = manager.get(claims.sid)
    persona = PERSONAS.get(claims.persona)
    if session is None or persona is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "session expired; start a new demo session")
    return SessionContext(session=session, claims=claims, persona=persona)


async def get_context(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    manager: Annotated[SessionManager, Depends(get_manager)],
) -> SessionContext:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing session token")
    return resolve_context(credentials.credentials, manager)


Ctx = Annotated[SessionContext, Depends(get_context)]
Manager = Annotated[SessionManager, Depends(get_manager)]
