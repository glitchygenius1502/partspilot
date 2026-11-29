"""The agent's wire format: streamed turn events, UI cards, the trace, and briefings."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field

from app.domain.base import ApiModel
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


AgentCard = Annotated[ActionCard | PlanCard | ConfirmLineCard | NavigateCard, Field(discriminator="kind")]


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
    ms: int = 0
    notice: str = ""


class AgentStatus(ApiModel):
    llm_enabled: bool
    models: list[str]
    healthy_models: list[str]
    turns_left: int
    suggestions: list[str]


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
