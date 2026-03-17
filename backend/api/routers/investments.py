from __future__ import annotations
import uuid
from fastapi import APIRouter
from analytics.investment_engine import refresh_portfolio, get_portfolio_summary

router = APIRouter(tags=["investments"])
_DEV_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@router.get("/portfolio")
async def get_portfolio():
    await refresh_portfolio(_DEV_USER_ID)
    return await get_portfolio_summary(_DEV_USER_ID)


@router.get("/investment-allocation")
async def get_investment_allocation():
    summary = await get_portfolio_summary(_DEV_USER_ID)
    return summary.get("allocations", [])
