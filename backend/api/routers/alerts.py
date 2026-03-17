from __future__ import annotations
import uuid
from typing import Annotated
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from db.base import get_async_session
from db.models import Alert

router = APIRouter(tags=["alerts"])
DB = Annotated[AsyncSession, Depends(get_async_session)]
_DEV_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@router.get("/alerts")
async def list_alerts(db: DB, unread_only: bool = False):
    q = select(Alert).where(Alert.user_id == _DEV_USER_ID).order_by(Alert.triggered_at.desc())
    if unread_only:
        q = q.where(Alert.is_read == False)  # noqa: E712
    result = await db.execute(q)
    rows = result.scalars().all()
    return [
        {
            "id": r.id,
            "alert_type": r.alert_type,
            "severity": r.severity,
            "title": r.title,
            "message": r.description,
            "is_read": r.is_read,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/alerts/{alert_id}/read", status_code=204)
async def mark_alert_read(alert_id: uuid.UUID, db: DB):
    result = await db.execute(
        select(Alert).where(Alert.id == alert_id)
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    row.is_read = True
    await db.commit()
