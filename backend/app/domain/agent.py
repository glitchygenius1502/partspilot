"""The agent's wire format: streamed turn events, UI cards, the trace, and briefings."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field

from app.domain.base import ApiModel
from app.domain.intake import Quote
from app.domain.lot import LotUpdateIn
from app.domain.models import Action, Minute


class ToolTrace(ApiModel):
    """One tool call: what the model asked for, what it got back (summarized), how long it took."""

    id: str
    name: str
    args: dict[str, Any] = Field(default_factory=dict)
    ok: bool = True
    summary: str = ""
    ms: int = 0
    model: str | None = None  # the model that asked (None in offline mode)


class ActionCard(ApiModel):
    kind: Literal["action"] = "action"
    action: Action


class PlanCard(ApiModel):
    kind: Literal["plan"] = "plan"
    plan_id: str
    store_id: str
    headline: str
    changes: int


class ConfirmLineCard(ApiModel):
    """A finding to add to an RO; only the person's click adds it."""

    kind: Literal["confirm_line"] = "confirm_line"
    ro_id: str
    ro_number: str
    op_code: str
    description: str
    note: str = ""
    parts: list[str] = Field(default_factory=list)


class NavigateCard(ApiModel):
    kind: Literal["navigate"] = "navigate"
    to: str  # an in-app path from a fixed allowlist
    label: str
    store_id: str | None = None


class BookingCard(ApiModel):
    """A quoted visit, ready to book: only the person's click (or spoken confirm) books it."""

    kind: Literal["booking"] = "booking"
    quote: Quote
    option_id: str  # the option read back (and booked by a spoken confirm)
    label: str  # the read-back, e.g. "Book the 2019 Camry for 9:30 AM, ready by 11:00 AM"


class LotUpdateCard(ApiModel):
    """A lot-walk update, ready to log: only the person's tap (or spoken confirm) logs it."""

    kind: Literal["lot"] = "lot"
    store_id: str
    stock_no: str
    label: str  # "2019 Camry SE · Super White · B1-01"
    update: LotUpdateIn
    work: list[str] = Field(default_factory=list)  # what becomes recon work
    cosmetic: list[str] = Field(default_factory=list)  # noted for the body shop
    move: str = ""  # "B1-01 → B3-07"
    readback: str  # what PartsPilot reads back before "confirm"


AgentCard = Annotated[
    ActionCard | PlanCard | ConfirmLineCard | NavigateCard | BookingCard | LotUpdateCard,
    Field(discriminator="kind"),
]


class TextDelta(ApiModel):
    type: Literal["text"] = "text"
    delta: str


class ToolStarted(ApiModel):
    type: Literal["tool_start"] = "tool_start"
    id: str
    name: str
    label: str


class ToolFinished(ApiModel):
    type: Literal["tool_end"] = "tool_end"
    trace: ToolTrace


class CardEvent(ApiModel):
    type: Literal["card"] = "card"
    card: AgentCard


class TurnDone(ApiModel):
    type: Literal["done"] = "done"
    turn_id: str
    model: str | None  # None = answered by the offline engine
    offline: bool
    ms: int
    notice: str = ""  # e.g. why it fell back


class TurnError(ApiModel):
    type: Literal["error"] = "error"
    message: str


AgentEvent = Annotated[
    TextDelta | ToolStarted | ToolFinished | CardEvent | TurnDone | TurnError, Field(discriminator="type")
]


class TurnRecord(ApiModel):
    """A finished exchange, for the transcript and the trace panel."""

    id: str
    at: Minute
    user: str
    reply: str
    tools: list[ToolTrace] = Field(default_factory=list)
    cards: list[AgentCard] = Field(default_factory=list)
    model: str | None = None
    offline: bool = False
    ms: int = 0  # text: the whole turn; voice: from hearing the person to the first audio back
    notice: str = ""
    via: Literal["text", "voice"] = "text"


class AgentStatus(ApiModel):
    llm_enabled: bool
    models: list[str]
    healthy_models: list[str]
    turns_left: int
    suggestions: list[str]
    voice_live: bool = False  # Gemini Live is reachable; otherwise the browser's own speech is used
    voice_model: str | None = None


# --- Voice (the /api/voice/ws socket also carries the turn events above, plus these) ------------


class VoiceReady(ApiModel):
    type: Literal["voice_ready"] = "voice_ready"
    model: str


class TurnStart(ApiModel):
    """A new exchange began: the person started talking (or typed while voice was on)."""

    type: Literal["turn_start"] = "turn_start"
    turn_id: str
    typed: str = ""


class Heard(ApiModel):
    """What the person said, as it is transcribed."""

    type: Literal["heard"] = "heard"
    delta: str


class Interrupted(ApiModel):
    """The person talked over the reply: stop playing what's queued."""

    type: Literal["interrupted"] = "interrupted"


class ArmedNotice(ApiModel):
    """Something is waiting for a spoken "confirm" or "cancel" (it can still be clicked)."""

    type: Literal["armed"] = "armed"
    kind: Literal["action", "plan", "line"]
    ref: str
    label: str
    store_id: str = ""


class Disarmed(ApiModel):
    type: Literal["disarmed"] = "disarmed"


class Decided(ApiModel):
    """The outcome of a spoken answer."""

    type: Literal["decided"] = "decided"
    kind: Literal["action", "plan", "line"]
    ref: str
    outcome: Literal["done", "cancelled", "failed"]
    message: str


class VoiceClosed(ApiModel):
    type: Literal["voice_closed"] = "voice_closed"
    reason: Literal["bye", "idle", "time", "limit", "replaced", "unavailable", "error"]
    message: str = ""


VoiceEvent = Annotated[
    TextDelta
    | ToolStarted
    | ToolFinished
    | CardEvent
    | TurnDone
    | TurnError
    | VoiceReady
    | TurnStart
    | Heard
    | Interrupted
    | ArmedNotice
    | Disarmed
    | Decided
    | VoiceClosed,
    Field(discriminator="type"),
]


class BriefingItem(ApiModel):
    tone: Literal["ok", "warn", "danger", "info"]
    text: str
    ro_id: str | None = None


class Briefing(ApiModel):
    kind: Literal["morning", "end_of_day"]
    at: Minute
    title: str
    headline: str
    items: list[BriefingItem] = Field(default_factory=list)
