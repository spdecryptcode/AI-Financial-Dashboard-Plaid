from __future__ import annotations
import uuid
from fastapi import APIRouter
from simulation.retirement_simulator import run_projection

router = APIRouter(tags=["retirement"])
_DEV_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@router.get("/retirement/projection")
async def get_retirement_projection():
    return await run_projection(_DEV_USER_ID)
