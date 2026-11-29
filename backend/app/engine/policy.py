"""Policy engine: decide whether an action runs on its own, waits for a human, or is blocked.

Advise  PartsPilot recommends (on the RO); it drafts nothing on its own.
Assist  PartsPilot drafts actions into the inbox; humans approve them. Low-risk tasks run.
Auto    PartsPilot runs actions that match the store's rules; everything else waits.
Customer-facing messages always wait for a human unless a rule explicitly allows them.
Block rules apply in every tier.
"""

from __future__ import annotations

from app.domain.governance import PolicyRule, StorePolicy
from app.domain.models import Action, ActionType, AutonomyTier, PolicyDecision, PolicyMode

LOW_RISK = {ActionType.VERIFY_PICK}

DEFAULT_RULES: list[PolicyRule] = [
    PolicyRule(
        id="group-transfers",
        action_type=ActionType.TRANSFER_REQUEST,
        mode=PolicyMode.AUTO,
        max_cost=150,
        max_distance_mi=20,
        group_only=True,
        note="Group transfers up to $150 within 20 miles",
    ),
    PolicyRule(
        id="small-vendor-orders",
        action_type=ActionType.VENDOR_PO,
        mode=PolicyMode.AUTO,
        max_cost=120,
        note="Vendor orders up to $120",
    ),
    PolicyRule(
        id="light-replans",
        action_type=ActionType.SCHEDULE_COMMIT,
        mode=PolicyMode.AUTO,
        max_changes=3,
        note="Re-plans with at most 3 changes",
    ),
    PolicyRule(
        id="verify-picks", action_type=ActionType.VERIFY_PICK, mode=PolicyMode.AUTO, note="Shelf-count checks"
    ),
]

TIER_LABEL = {AutonomyTier.ADVISE: "Advise", AutonomyTier.ASSIST: "Assist", AutonomyTier.AUTO: "Auto"}


def default_policy(store_id: str, tier: AutonomyTier) -> StorePolicy:
    return StorePolicy(store_id=store_id, tier=tier, rules=[r.model_copy() for r in DEFAULT_RULES])


def _matches(rule: PolicyRule, action: Action) -> bool:
    if rule.action_type != action.type:
        return False
    if rule.max_cost is not None and action.cost > rule.max_cost:
        return False
    if rule.max_distance_mi is not None and (action.distance_mi or 0) > rule.max_distance_mi:
        return False
    if rule.group_only and not action.same_group:
        return False
    return not (rule.max_changes is not None and action.changes > rule.max_changes)


def _limits_missed(rule: PolicyRule, action: Action) -> str:
    bits = []
    if rule.max_cost is not None and action.cost > rule.max_cost:
        bits.append(f"${action.cost:,.2f} is over the ${rule.max_cost:,.0f} limit")
    if rule.max_distance_mi is not None and (action.distance_mi or 0) > rule.max_distance_mi:
        bits.append(f"{action.distance_mi:.0f} mi is beyond {rule.max_distance_mi:.0f} mi")
    if rule.group_only and not action.same_group:
        bits.append("the other store is outside our group")
    if rule.max_changes is not None and action.changes > rule.max_changes:
        bits.append(f"{action.changes} changes is more than {rule.max_changes}")
    return "; ".join(bits)


def decide(policy: StorePolicy, action: Action, human: str | None = None) -> PolicyDecision:
    """`human` is set when a person initiated the action directly (their click is the approval)."""
    for rule in policy.rules:
        if rule.mode == PolicyMode.BLOCK and _matches(rule, action):
            return PolicyDecision(
                mode=PolicyMode.BLOCK,
                matched_rule=rule.id,
                reason=f"Blocked by policy: {rule.note or rule.id}.",
            )
    if human:
        return PolicyDecision(mode=PolicyMode.AUTO, matched_rule=None, reason=f"Approved by {human}.")
    if action.type == ActionType.CUSTOMER_MSG:
        allowed = next((r for r in policy.rules if r.mode == PolicyMode.AUTO and _matches(r, action)), None)
        if allowed is None or policy.tier != AutonomyTier.AUTO:
            return PolicyDecision(
                mode=PolicyMode.APPROVE,
                matched_rule=None,
                reason="Customer messages wait for a person to review them.",
            )
    if policy.tier == AutonomyTier.ADVISE:
        return PolicyDecision(
            mode=PolicyMode.APPROVE,
            matched_rule=None,
            reason="Advise mode: PartsPilot recommends, you decide.",
        )
    if policy.tier == AutonomyTier.ASSIST:
        if action.type in LOW_RISK:
            return PolicyDecision(
                mode=PolicyMode.AUTO,
                matched_rule=None,
                reason="Assist mode runs low-risk tasks like shelf checks on its own.",
            )
        return PolicyDecision(
            mode=PolicyMode.APPROVE,
            matched_rule=None,
            reason="Assist mode: PartsPilot drafted this for your approval.",
        )
    for rule in policy.rules:
        if rule.mode == PolicyMode.AUTO and _matches(rule, action):
            return PolicyDecision(
                mode=PolicyMode.AUTO,
                matched_rule=rule.id,
                reason=f"Auto-approved by rule: {rule.note or rule.id}.",
            )
    near = next((r for r in policy.rules if r.action_type == action.type and r.mode == PolicyMode.AUTO), None)
    why = _limits_missed(near, action) if near else "no auto rule covers this kind of action"
    return PolicyDecision(
        mode=PolicyMode.APPROVE, matched_rule=near.id if near else None, reason=f"Needs approval: {why}."
    )
