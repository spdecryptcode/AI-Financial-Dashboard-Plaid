from __future__ import annotations
import uuid
from fastapi import APIRouter
from analytics.networth_engine import compute_networth_snapshot, get_networth_history as _history

router = APIRouter(tags=["net-worth"])

_DEV_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@router.get("/net-worth")
async def get_net_worth():
    return await compute_networth_snapshot(_DEV_USER_ID)


@router.get("/net-worth/history")
async def get_net_worth_history(days: int = 90):
    return await _history(_DEV_USER_ID, limit=days)
