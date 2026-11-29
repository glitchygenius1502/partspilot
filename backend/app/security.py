"""Demo personas and signed session tokens.

This is not user authentication: the demo is a public showcase for judges with synthetic data only.
The token binds a browser to one sandbox session and persona, and is signed so a client can't forge
another session's id or switch itself into a role it wasn't given.
"""

from __future__ import annotations

import secrets
import time
from typing import Any

import jwt

from app.config import get_settings
from app.domain.base import ApiModel
from app.domain.models import Role

_ALGORITHM = "HS256"
_process_secret = secrets.token_urlsafe(48)


class Persona(ApiModel):
    id: str
    name: str
    title: str
    role: Role
    store_id: str
    technician_id: str | None = None
    ro_number: str | None = None  # the customer's own repair order
    description: str


PERSONAS: dict[str, Persona] = {
    p.id: p
    for p in [
        Persona(
            id="sm-downtown",
            name="Alex Rivera",
            title="Service Manager",
            role=Role.SERVICE_MANAGER,
            store_id="downtown",
            description="Runs the Downtown service drive. Approves plans, transfers and customer updates.",
        ),
        Persona(
            id="pm-northgate",
            name="Nora Chen",
            title="Parts Manager",
            role=Role.PARTS_MANAGER,
            store_id="northgate",
            description="Northgate parts desk. Answers transfer requests from sister stores.",
        ),
        Persona(
            id="adv-downtown",
            name="Sam Patel",
            title="Service Advisor",
            role=Role.ADVISOR,
            store_id="downtown",
            description="Writes up ROs and keeps customers informed.",
        ),
        Persona(
            id="tech-maria",
            name="Maria Gonzalez",
            title="Master Technician",
            role=Role.TECHNICIAN,
            store_id="downtown",
            technician_id="t-maria",
            description="Bay 1 at Downtown. Reports findings hands-free and scans parts at the pick.",
        ),
        Persona(
            id="tech-ravi",
            name="Ravi Menon",
            title="Master Technician (EV)",
            role=Role.TECHNICIAN,
            store_id="downtown",
            technician_id="t-ravi",
            description="Works the EV bay. Reports issues hands-free from the bay.",
        ),
        Persona(
            id="lot-jordan",
            name="Jordan Lee",
            title="Lot & Recon Associate",
            role=Role.LOT_ASSOCIATE,
            store_id="downtown",
            description="Walks the Downtown lot: confirms where each car is and logs what it needs.",
        ),
        Persona(
            id="cust-elena",
            name="Elena",
            title="Customer",
            role=Role.CUSTOMER,
            store_id="downtown",
            ro_number="4460",
            description="Opens the repair status link from a text message.",
        ),
    ]
}


class TokenClaims(ApiModel):
    sid: str
    persona: str
    role: Role
    store_id: str
    exp: int


def _secret() -> str:
    configured = get_settings().session_secret.get_secret_value()
    return configured or _process_secret


def issue_token(session_id: str, persona: Persona, ttl_minutes: int) -> tuple[str, int]:
    exp = int(time.time()) + ttl_minutes * 60
    claims: dict[str, Any] = {
        "sid": session_id,
        "persona": persona.id,
        "role": persona.role.value,
        "store_id": persona.store_id,
        "exp": exp,
    }
    return jwt.encode(claims, _secret(), algorithm=_ALGORITHM), exp


class InvalidToken(Exception):
    pass


def verify_token(token: str) -> TokenClaims:
    try:
        data = jwt.decode(token, _secret(), algorithms=[_ALGORITHM], options={"require": ["exp", "sid"]})
    except jwt.PyJWTError as exc:
        raise InvalidToken(str(exc)) from exc
    return TokenClaims.model_validate(data)
