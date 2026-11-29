"""What the store's history teaches: stocking, aging stock, shortage patterns and learned rates."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.api.deps import Ctx
from app.domain.models import Role
from app.learning.insights import Insights, store_insights

router = APIRouter(prefix="/api", tags=["insights"])
VIEWERS = {Role.SERVICE_MANAGER, Role.PARTS_MANAGER, Role.ADVISOR}


@router.get("/stores/{store_id}/insights", response_model=Insights)
async def insights(store_id: str, ctx: Ctx) -> Insights:
    if ctx.persona.role not in VIEWERS or ctx.persona.store_id != store_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"{ctx.persona.title} can't see {store_id}'s insights")
    return store_insights(ctx.session.world, store_id)
