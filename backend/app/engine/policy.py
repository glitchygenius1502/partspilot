"""Policy engine: decide whether an action runs on its own, waits for a human, or is blocked.

Advise  PartsPilot recommends (on the RO); it drafts nothing on its own.
Assist  PartsPilot drafts actions into the inbox; humans approve them. Low-risk tasks run.
Auto    PartsPilot runs actions that match the store's rules; everything else waits.
Customer-facing messages always wait for a human unless a rule explicitly allows them.
Block rules apply in every tier.

The Dispatcher agent's re-plans follow the store's dispatcher guardrails instead of the tier rules:
internal moves within the limits run, anything a customer would notice waits for a person.
"""

from __future__ import annotations

from app.domain.governance import DispatchRules, PolicyRule, StorePolicy
from app.domain.models import Action, ActionType, AutonomyTier, PolicyDecision, PolicyMode
from app.money import rupees

LOW_RISK = {ActionType.VERIFY_PICK}
DISPATCHER = "Dispatcher agent"

DEFAULT_RULES: list[PolicyRule] = [
    PolicyRule(
        id="group-transfers",
        action_type=ActionType.TRANSFER_REQUEST,
        mode=PolicyMode.AUTO,
        max_cost=5000,
        max_distance_km=30,
        group_only=True,
        note="Group transfers up to ₹5,000 within 30 km",
    ),
    PolicyRule(
        id="small-vendor-orders",
        action_type=ActionType.VENDOR_PO,
        mode=PolicyMode.AUTO,
        max_cost=4000,
        note="Vendor orders up to ₹4,000",
    ),
    # Re-plans have their own guardrails: StorePolicy.dispatch (the Dispatcher agent's limits).
    PolicyRule(
        id="verify-picks", action_type=ActionType.VERIFY_PICK, mode=PolicyMode.AUTO, note="Shelf-count checks"
    ),
]

TIER_LABEL = {AutonomyTier.ADVISE: "Advise", AutonomyTier.ASSIST: "Assist", AutonomyTier.AUTO: "Auto"}


def default_policy(store_id: str, tier: AutonomyTier) -> StorePolicy:
    return StorePolicy(
        store_id=store_id,
        tier=tier,
        rules=[r.model_copy() for r in DEFAULT_RULES],
        dispatch=DispatchRules(mode="off" if tier == AutonomyTier.ADVISE else "auto"),
    )


def _matches(rule: PolicyRule, action: Action) -> bool:
    if rule.action_type != action.type:
        return False
    if rule.max_cost is not None and action.cost > rule.max_cost:
        return False
    if rule.max_distance_km is not None and (action.distance_km or 0) > rule.max_distance_km:
        return False
    if rule.group_only and not action.same_group:
        return False
    return not (rule.max_changes is not None and action.changes > rule.max_changes)


_KIND = {
    ActionType.TRANSFER_REQUEST: "Store transfers",
    ActionType.VENDOR_PO: "Vendor orders",
    ActionType.VERIFY_PICK: "Shelf-count checks",
    ActionType.CUSTOMER_MSG: "Customer texts",
    ActionType.SCHEDULE_COMMIT: "Re-plans",
}


def describe_rule(rule: PolicyRule) -> str:
    """What a rule covers, from its current limits (so an edited limit is never described by the
    old one): "Store transfers in our group, up to ₹2,000 within 30 km"."""
    bits = [_KIND.get(rule.action_type, rule.action_type.value.replace("_", " ").capitalize())]
    if rule.group_only:
        bits.append("in our group")
    limits = []
    if rule.max_cost is not None:
        limits.append(f"up to {rupees(rule.max_cost)}")
    if rule.max_distance_km is not None:
        limits.append(f"within {rule.max_distance_km:.0f} km")
    if rule.max_changes is not None:
        limits.append(f"with at most {rule.max_changes} changes")
    text = " ".join(bits) + (f", {' '.join(limits)}" if limits else "")
    return text


def _limits_missed(rule: PolicyRule, action: Action) -> str:
    bits = []
    if rule.max_cost is not None and action.cost > rule.max_cost:
        bits.append(f"{rupees(action.cost)} is over the {rupees(rule.max_cost)} limit")
    if rule.max_distance_km is not None and (action.distance_km or 0) > rule.max_distance_km:
        bits.append(f"{action.distance_km:.0f} km is beyond {rule.max_distance_km:.0f} km")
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
    if action.type == ActionType.SCHEDULE_COMMIT and action.proposed_by == DISPATCHER:
        return _dispatch(policy, action)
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
                reason=f"Auto-approved by rule: {describe_rule(rule)}.",
            )
    near = next((r for r in policy.rules if r.action_type == action.type and r.mode == PolicyMode.AUTO), None)
    why = _limits_missed(near, action) if near else "no auto rule covers this kind of action"
    return PolicyDecision(
        mode=PolicyMode.APPROVE, matched_rule=near.id if near else None, reason=f"Needs approval: {why}."
    )


def _dispatch(policy: StorePolicy, action: Action) -> PolicyDecision:
    rules = policy.dispatch

    def ask(reason: str) -> PolicyDecision:
        return PolicyDecision(mode=PolicyMode.APPROVE, matched_rule="dispatcher", reason=reason)

    if policy.tier == AutonomyTier.ADVISE:
        return ask("Advise mode: PartsPilot recommends, you decide.")
    if rules.mode != "auto":
        return ask("The dispatcher is set to suggest: it drafts re-plans for you to approve.")
    if action.customer_visible:
        n = action.customer_visible
        return ask(f"Needs approval: {n} customer{'s' if n != 1 else ''} would notice.")
    if action.changes > rules.max_moves:
        return ask(
            f"Needs approval: {action.changes} moves is more than the {rules.max_moves} the dispatcher "
            "makes on its own."
        )
    if action.ask_first:
        return ask(action.ask_first)
    n = action.changes
    moved = f"{n} job move{'s' if n != 1 else ''}" if n else "backlog work only"
    return PolicyDecision(
        mode=PolicyMode.AUTO,
        matched_rule="dispatcher",
        reason=f"Within the dispatcher's guardrails: {moved}, and no customer would notice.",
    )
