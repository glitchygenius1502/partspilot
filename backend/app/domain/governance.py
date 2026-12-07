"""Governance: store policies and autonomy tiers, customer messages, notifications."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field

from app.domain.models import ActionType, AutonomyTier, Minute, Model, PolicyMode


class PolicyRule(Model):
    """First matching rule wins; anything unmatched falls back to the tier default."""

    id: str
    action_type: ActionType
    mode: PolicyMode
    max_cost: float | None = None  # rule applies only at or below this landed cost
    max_distance_km: float | None = None
    group_only: bool = False  # only stores in our own dealer group
    max_changes: int | None = None  # schedule commits with at most this many moves
    note: str = ""


DispatchMode = Literal["off", "suggest", "auto"]


class DispatchRules(Model):
    """Guardrails for the Dispatcher agent, which re-plans the day when something changes.

    `auto` applies plans of internal moves only (bay and tech swaps, earlier starts, backlog fills)
    within these limits; anything a customer would notice becomes a card for a person.
    """

    mode: DispatchMode = "auto"
    max_moves: int = Field(4, ge=1, le=20)  # automatic plans move at most this many jobs
    protect_waiters: bool = True  # never delay someone waiting in the lounge without asking
    quiet_minutes: int = Field(15, ge=0, le=120)  # after a person changes the schedule, ask first


class StorePolicy(Model):
    store_id: str
    tier: AutonomyTier
    rules: list[PolicyRule]
    dispatch: DispatchRules = Field(default_factory=DispatchRules)
    updated_by: str = "default"
    updated_at: Minute = 0


class MessageIntent(StrEnum):
    ADDITIONAL_WORK = "additional_work"
    DELAY = "delay"
    SCHEDULE_CHANGE = "schedule_change"
    BACK_ON_TRACK = "back_on_track"
    READY = "ready"
    CONFIRMATION = "confirmation"  # the store's automatic reply to a customer's choice


class CustomerMessage(Model):
    id: str
    store_id: str
    ro_id: str
    ro_number: str
    customer_id: str
    first_name: str
    language: str
    intent: MessageIntent
    body: str
    options: list[str] = Field(default_factory=list)
    status: Literal["draft", "delivered", "replied", "discarded"] = "draft"
    line_id: str | None = None  # the RO line an additional-work request is about
    ready_by: Minute | None = None  # the ready time this text promised
    created_at: Minute
    edited_by: str | None = None
    sent_at: Minute | None = None
    sent_by: str | None = None
    reply: str | None = None
    reply_index: int | None = None
    replied_at: Minute | None = None


NoticeKind = Literal["approval_needed", "auto_action", "transfer", "arrival", "stall", "customer", "info"]


class Notification(Model):
    id: str
    store_id: str
    t: Minute
    kind: NoticeKind
    title: str
    body: str = ""
    ro_id: str | None = None
    action_id: str | None = None
    read: bool = False


class ChainCheck(Model):
    ok: bool
    entries: int
    broken_at: int | None = None
    head: str


class ShelfCheck(Model):
    """A count task for the parts counter: PartsPilot can't see the shelf, people can."""

    id: str
    store_id: str
    part_no: str
    description: str
    bin: str
    expected: int
    ro_id: str | None = None
    ro_number: str | None = None
    status: Literal["open", "done"] = "open"
    requested_at: Minute
    found: int | None = None
    done_at: Minute | None = None
    done_by: str | None = None
