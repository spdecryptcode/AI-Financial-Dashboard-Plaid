from __future__ import annotations
import uuid
import datetime
from fastapi import APIRouter
from analytics.spending_engine import (
    compute_monthly_spending,
    compute_category_trends,
    get_annual_spending,
    get_spending_by_account,
)

router = APIRouter(tags=["spending"])

_DEV_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@router.get("/spending/summary")
async def get_spending_summary(year: int | None = None, month: int | None = None):
    now = datetime.date.today()
    return await compute_monthly_spending(
        _DEV_USER_ID,
        year or now.year,
        month or now.month,
    )


@router.get("/spending/trends")
async def get_spending_trends(year: int | None = None, month: int | None = None):
    now = datetime.date.today()
    return await compute_category_trends(
        _DEV_USER_ID,
        year or now.year,
        month or now.month,
    )


@router.get("/spending/annual")
async def get_spending_annual(year: int | None = None):
    now = datetime.date.today()
    return await get_annual_spending(_DEV_USER_ID, year or now.year)


@router.get("/spending/by-account")
async def get_spending_by_account_endpoint(
    year: int | None = None, month: int | None = None
):
    now = datetime.date.today()
    y = year or now.year
    if month:
        start = datetime.date(y, month, 1)
        end_month = month + 1 if month < 12 else 1
        end_year = y if month < 12 else y + 1
        end = datetime.date(end_year, end_month, 1) - datetime.timedelta(days=1)
    else:
        start = datetime.date(y, 1, 1)
        end = datetime.date(y, 12, 31)
    return await get_spending_by_account(_DEV_USER_ID, start, end)
