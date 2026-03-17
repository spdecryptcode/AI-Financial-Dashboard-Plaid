"""
Plaid Link helpers:
- create_link_token  — generates a link_token for the frontend
- exchange_public_token — exchanges a public_token for an access_token,
  AES-256-GCM encrypts it, and persists a PlaidConnection row
- get_decrypted_access_token — fetches + decrypts the stored token
"""
import os
import uuid
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy.ext.asyncio import AsyncSession

import plaid
from plaid.model.link_token_create_request import LinkTokenCreateRequest
from plaid.model.link_token_create_request_user import LinkTokenCreateRequestUser
from plaid.model.item_public_token_exchange_request import ItemPublicTokenExchangeRequest
from plaid.model.products import Products
from plaid.model.country_code import CountryCode

from config import get_settings
from db.models import PlaidConnection
from ingestion.plaid_client import get_plaid_client

_settings = get_settings()


def _encrypt(plaintext: str) -> bytes:
    """AES-256-GCM encrypt; returns nonce || ciphertext."""
    key = _settings.secret_key_bytes
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)
    ct = aesgcm.encrypt(nonce, plaintext.encode(), None)
    return nonce + ct


def _decrypt(blob: bytes) -> str:
    """Decrypt nonce || ciphertext produced by _encrypt."""
    key = _settings.secret_key_bytes
    aesgcm = AESGCM(key)
    nonce, ct = blob[:12], blob[12:]
    return aesgcm.decrypt(nonce, ct, None).decode()


async def create_link_token(user_id: str) -> str:
    """Return a Plaid link_token for the given user_id."""
    client = get_plaid_client()
    request = LinkTokenCreateRequest(
        user=LinkTokenCreateRequestUser(client_user_id=str(user_id)),
        client_name="AI Financial Dashboard",
        products=[Products("transactions")],
        country_codes=[CountryCode("US")],
        language="en",
    )
    response = client.link_token_create(request)
    return response["link_token"]


async def exchange_public_token(
    db: AsyncSession,
    public_token: str,
    institution_id: str,
    institution_name: str,
    user_id: uuid.UUID,
) -> PlaidConnection:
    """
    Exchange public_token → access_token, encrypt and persist PlaidConnection.
    Returns the newly created connection row.
    """
    client = get_plaid_client()
    exchange_request = ItemPublicTokenExchangeRequest(public_token=public_token)
    exchange_response = client.item_public_token_exchange(exchange_request)

    access_token: str = exchange_response["access_token"]
    item_id: str = exchange_response["item_id"]

    encrypted = _encrypt(access_token)

    connection = PlaidConnection(
        id=uuid.uuid4(),
        user_id=user_id,
        institution_id=institution_id,
        institution_name=institution_name,
        access_token_enc=encrypted,
        item_id=item_id,
        is_active=True,
    )
    db.add(connection)
    await db.commit()
    await db.refresh(connection)
    return connection


async def get_decrypted_access_token(db: AsyncSession, connection_id: uuid.UUID) -> str:
    """Fetch a PlaidConnection and return the decrypted access_token."""
    from sqlalchemy import select
    result = await db.execute(
        select(PlaidConnection).where(PlaidConnection.id == connection_id)
    )
    conn = result.scalar_one()
    return _decrypt(bytes(conn.access_token_enc))
