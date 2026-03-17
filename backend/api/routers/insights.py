from __future__ import annotations
from typing import Annotated
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import uuid
from db.base import get_async_session
from db.models import FinancialInsight

router = APIRouter(tags=["insights"])
DB = Annotated[AsyncSession, Depends(get_async_session)]


@router.get("/insights")
async def list_insights(db: DB, limit: int = 10):
    result = await db.execute(
        select(FinancialInsight)
        .where(FinancialInsight.user_id == uuid.UUID("00000000-0000-0000-0000-000000000001"))
        .order_by(FinancialInsight.created_at.desc())
        .limit(limit)
    )
    rows = result.scalars().all()
    return [
        {
            "id": str(r.id),
            "insight_type": r.insight_type,
            "title": r.title,
            "body": r.body,
            "is_verified": r.is_verified,
            "created_at": r.created_at,
        }
        for r in rows
    ]
