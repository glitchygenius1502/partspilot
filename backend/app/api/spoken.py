"""Run something a person confirmed out loud, through the same code as its on-screen button.

The role, store, policy and staleness checks are the button's own; the only difference is the
audit label ("Maya Chen (by voice)"). See `app.agent.confirm` for when a spoken answer counts.
"""

from __future__ import annotations

from fastapi import HTTPException

from app.agent.confirm import Armed
from app.api.deps import SessionContext
from app.api.routes_governance import decide_as
from app.api.routes_intake import BookIn, book
from app.api.routes_lot import update as lot_update
from app.api.routes_plan import apply_plan
from app.api.routes_world import report
from app.domain.agent import ConfirmLineCard, LotUpdateCard
from app.domain.events import EventIn, EventType
from app.domain.models import ActionStatus, ActionType

LEAD = {
    ActionType.TRANSFER_REQUEST: "Request sent.",
    ActionType.VENDOR_PO: "Order placed.",
    ActionType.CUSTOMER_MSG: "Text sent.",
    ActionType.SCHEDULE_COMMIT: "Plan applied.",
    ActionType.VERIFY_PICK: "Count requested.",
}


async def execute(ctx: SessionContext, armed: Armed) -> tuple[bool, str]:
    """(ok, what happened), in words for the person and the model."""
    by = f"{ctx.persona.name} (by voice)"
    try:
        if armed.kind == "action":
            if await ctx.session.dispatcher.refresh(armed.ref) == "changed":
                return False, "The day changed, so this re-plan was updated. Have a look on screen first."
            action = decide_as(ctx, armed.ref, "approve", note="Confirmed by voice in PartsPilot.", by=by)
            if action.status in (ActionStatus.EXECUTED, ActionStatus.APPROVED):
                lead = LEAD.get(action.type, "Done.")
                return True, f"{lead} {action.result}" if action.result else f"{lead} {action.summary}."
            return False, action.result or f"It's {action.status.value.replace('_', ' ')}."
        if armed.kind == "plan":
            plan = apply_plan(ctx, armed.ref, by=by)
            return True, f"Plan applied: {plan.headline}"
        if armed.kind == "lot":
            lot_card = armed.card
            assert isinstance(lot_card, LotUpdateCard)
            out = lot_update(ctx, lot_card.store_id, lot_card.update, by=by)
            parts = f" {'; '.join(out.parts)}." if out.parts else ""
            return True, f"{out.summary}{parts}"
        if armed.kind == "booking":
            quote_id, _, option_id = armed.ref.partition(":")
            store_id = armed.store_id or ctx.persona.store_id
            choice = BookIn.model_validate({"quote_id": quote_id, "option_id": option_id})
            booked = await book(ctx, store_id, choice, by=by)
            return True, f"{booked.summary} {booked.dispatcher}".strip()
        card = armed.card
        assert isinstance(card, ConfirmLineCard)
        ro = ctx.session.world.repair_orders.get(card.ro_id)
        if ro is not None and any(ln.op_code == card.op_code for ln in ro.lines):
            return False, f"RO {card.ro_number} already has {card.description.lower()}."  # e.g. clicked
        report(
            ctx,
            EventIn(
                type=EventType.RO_LINE_ADDED,
                store_id=ctx.persona.store_id,
                payload={
                    "ro_id": card.ro_id,
                    "op": card.op_code,
                    "note": card.note,
                    **({"found_by": ctx.persona.technician_id} if ctx.persona.technician_id else {}),
                },
            ),
            by=by,
        )
        return True, f"Added {card.description.lower()} to RO {card.ro_number}."
    except HTTPException as exc:
        return False, str(exc.detail)
