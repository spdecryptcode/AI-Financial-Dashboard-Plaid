from __future__ import annotations
import uuid
from typing import Annotated, Optional
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from db.base import get_async_session
from db.models import ScenarioResult
from simulation.retirement_simulator import run_scenario

router = APIRouter(tags=["scenarios"])
DB = Annotated[AsyncSession, Depends(get_async_session)]
_DEV_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


class ScenarioRequest(BaseModel):
    name: str
    monthly_contribution_delta: float = 0
    retirement_age_delta: int = 0
    expected_return_override: Optional[float] = None


@router.get("/scenarios")
async def list_scenarios(db: DB):
    result = await db.execute(
        select(ScenarioResult)
        .where(ScenarioResult.user_id == _DEV_USER_ID)
        .order_by(ScenarioResult.created_at.desc())
    )
    rows = result.scalars().all()
    return [
        {
            "id": str(r.id),
            "name": r.name,
            "monthly_contribution_delta": float(r.monthly_contribution_delta or 0),
            "retirement_age_delta": int(r.retirement_age_delta or 0),
            "expected_return_override": float(r.expected_return_override) if r.expected_return_override else None,
            "median_outcome": float(r.median_outcome) if r.median_outcome else None,
            "p10_outcome": float(r.p10_outcome) if r.p10_outcome else None,
            "p90_outcome": float(r.p90_outcome) if r.p90_outcome else None,
        }
        for r in rows
    ]


@router.post("/scenarios")
async def create_scenario(body: ScenarioRequest):
    return await run_scenario(
        _DEV_USER_ID,
        name=body.name,
        monthly_contribution_delta=body.monthly_contribution_delta,
        retirement_age_delta=body.retirement_age_delta,
        expected_return_override=body.expected_return_override,
    )
