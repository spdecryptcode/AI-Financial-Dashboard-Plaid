from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from db.base import get_async_session
from db.models import PlaidConnection
from ingestion.plaid_link import create_link_token, exchange_public_token
from ingestion.plaid_sync import sync_connection

router = APIRouter(prefix="/plaid", tags=["plaid"])

DB = Annotated[AsyncSession, Depends(get_async_session)]

# Hard-coded user_id sentinel until auth is wired up.
# Replace with real user extraction once authentication is implemented.
_DEV_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


class ExchangeTokenRequest(BaseModel):
    public_token: str
    institution_id: str
    institution_name: str


@router.post("/link-token")
async def get_link_token():
    """Generate a Plaid Link token for the frontend."""
    token = await create_link_token(str(_DEV_USER_ID))
    return {"link_token": token}


@router.post("/exchange-token")
async def exchange_token(body: ExchangeTokenRequest, db: DB):
    """Exchange a public token for a persistent access token."""
    # Check for an existing active connection for this institution to prevent duplicates
    existing = await db.execute(
        select(PlaidConnection)
        .where(PlaidConnection.user_id == _DEV_USER_ID)
        .where(PlaidConnection.institution_id == body.institution_id)
        .where(PlaidConnection.is_active == True)
    )
    existing_conn = existing.scalars().first()
    if existing_conn:
        return {"connection_id": str(existing_conn.id), "institution_name": existing_conn.institution_name}

    conn = await exchange_public_token(
        db,
        public_token=body.public_token,
        institution_id=body.institution_id,
        institution_name=body.institution_name,
        user_id=_DEV_USER_ID,
    )
    return {"connection_id": str(conn.id), "institution_name": conn.institution_name}


@router.get("/connections")
async def list_connections(db: DB):
    """List all active Plaid connections."""
    result = await db.execute(
        select(PlaidConnection)
        .where(PlaidConnection.user_id == _DEV_USER_ID)
        .where(PlaidConnection.is_active == True)
    )
    rows = result.scalars().all()
    return [
        {
            "id": str(r.id),
            "institution_id": r.institution_id,
            "institution_name": r.institution_name,
            "last_synced_at": r.last_synced_at,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.delete("/connections/{connection_id}", status_code=204)
async def delete_connection(connection_id: str, db: DB):
    """Soft-delete a Plaid connection (sets is_active=False)."""
    try:
        cid = uuid.UUID(connection_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid connection_id")

    result = await db.execute(
        select(PlaidConnection)
        .where(PlaidConnection.id == cid)
    )
    conn = result.scalar_one_or_none()
    if conn is None:
        raise HTTPException(status_code=404, detail="Connection not found")

    conn.is_active = False
    await db.commit()


@router.post("/sync/{connection_id}")
async def trigger_sync(connection_id: str):
    """Manually trigger a Plaid sync for one connection."""
    try:
        cid = uuid.UUID(connection_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid connection_id")

    counts = await sync_connection(cid)
    return counts
