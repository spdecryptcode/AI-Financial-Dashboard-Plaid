from __future__ import annotations
import datetime
from typing import Optional, Annotated
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from db.base import get_async_session
from db.models import Transaction

router = APIRouter(tags=["transactions"])
DB = Annotated[AsyncSession, Depends(get_async_session)]


@router.get("/transactions")
async def list_transactions(
    db: DB,
    limit: int = 50,
    offset: int = 0,
    since: Optional[datetime.date] = None,
    category: Optional[str] = None,
):
    q = (
        select(Transaction)
        .order_by(Transaction.date.desc())
        .limit(limit)
        .offset(offset)
    )
    if since:
        q = q.where(Transaction.date >= since)
    result = await db.execute(q)
    rows = result.scalars().all()
    return [
        {
            "id": str(r.id),
            "date": r.date.isoformat(),
            "amount": float(r.amount),
            "description": r.description,
            "merchant_name": r.merchant_name,
            "pending": r.pending,
        }
        for r in rows
    ]
