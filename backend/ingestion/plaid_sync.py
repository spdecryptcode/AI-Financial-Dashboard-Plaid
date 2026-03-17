"""
Plaid Transactions Sync — cursor-based incremental sync.

Exports:
    sync_connection(conn_id)  — sync a single PlaidConnection (async)
    sync_all_connections()    — sync all active connections (async, called by scheduler)
"""
import uuid
import datetime
import logging
from typing import Optional

from sqlalchemy import select, delete, update, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from plaid.model.transactions_sync_request import TransactionsSyncRequest

from db.base import get_db_session
from db.models import PlaidConnection, Account, Transaction, PlaidSyncLog
from ingestion.plaid_client import get_plaid_client
from ingestion.plaid_link import get_decrypted_access_token

log = logging.getLogger(__name__)


async def sync_connection(connection_id: uuid.UUID) -> dict:
    """
    Perform a cursor-based Plaid Transactions Sync for one connection.
    Returns a dict with added/modified/removed counts.
    """
    async with get_db_session() as db:
        return await _sync(db, connection_id)


async def sync_all_connections() -> None:
    """Iterate all active PlaidConnections and sync each one."""
    async with get_db_session() as db:
        result = await db.execute(
            select(PlaidConnection).where(PlaidConnection.is_active == True)
        )
        connections = result.scalars().all()

    for conn in connections:
        try:
            await sync_connection(conn.id)
        except Exception:
            log.exception("Error syncing connection %s", conn.id)


async def _sync(db: AsyncSession, connection_id: uuid.UUID) -> dict:
    result = await db.execute(
        select(PlaidConnection).where(PlaidConnection.id == connection_id)
    )
    conn: PlaidConnection = result.scalar_one()

    access_token = await get_decrypted_access_token(db, connection_id)
    client = get_plaid_client()

    log_row = PlaidSyncLog(
        id=uuid.uuid4(),
        connection_id=connection_id,
        status="running",
    )
    db.add(log_row)
    await db.flush()

    added_count = modified_count = removed_count = 0
    cursor: Optional[str] = conn.cursor
    has_more = True

    try:
        while has_more:
            kwargs = {"access_token": access_token}
            if cursor:
                kwargs["cursor"] = cursor

            request = TransactionsSyncRequest(**kwargs)
            response = client.transactions_sync(request)

            added_txns = response["added"]
            modified_txns = response["modified"]
            removed_txns = response["removed"]
            has_more = response["has_more"]
            next_cursor = response["next_cursor"]

            account_ids = {t["account_id"] for t in added_txns + modified_txns}
            account_map = await _ensure_accounts(db, conn, account_ids, access_token, client)

            # Insert added transactions (skip existing plaid_transaction_ids)
            if added_txns:
                plaid_ids = [t["transaction_id"] for t in added_txns if t.get("transaction_id")]
                existing_result = await db.execute(
                    text("SELECT plaid_transaction_id FROM transactions WHERE plaid_transaction_id = ANY(:ids)"),
                    {"ids": plaid_ids},
                )
                existing_plaid_ids = {row[0] for row in existing_result}

                for t in added_txns:
                    acct_id = account_map.get(t["account_id"])
                    if acct_id is None or t.get("transaction_id") in existing_plaid_ids:
                        continue
                    await db.execute(
                        pg_insert(Transaction).values(
                            id=uuid.uuid4(),
                            account_id=acct_id,
                            plaid_transaction_id=t["transaction_id"],
                            date=t["date"],
                            amount=t["amount"],
                            currency=t.get("iso_currency_code") or "USD",
                            description=t.get("name") or "",
                            merchant_name=t.get("merchant_name"),
                            category=t.get("category"),
                            type=t.get("transaction_type"),
                            pending=t.get("pending", False),
                        )
                    )
                    added_count += 1

            # Update modified transactions (UPDATE by plaid_transaction_id)
            for t in modified_txns:
                await db.execute(
                    update(Transaction)
                    .where(Transaction.plaid_transaction_id == t["transaction_id"])
                    .values(
                        amount=t["amount"],
                        pending=t.get("pending", False),
                        merchant_name=t.get("merchant_name"),
                        date=t["date"],
                    )
                )
                modified_count += 1

            # Remove removed transactions
            for r in removed_txns:
                await db.execute(
                    delete(Transaction).where(
                        Transaction.plaid_transaction_id == r["transaction_id"]
                    )
                )
                removed_count += 1

            cursor = next_cursor

        # Commit only after all pages processed successfully
        conn.cursor = cursor
        conn.last_synced_at = datetime.datetime.now(tz=datetime.timezone.utc)

        log_row.finished_at = datetime.datetime.now(tz=datetime.timezone.utc)
        log_row.status = "success"
        log_row.added_count = added_count
        log_row.modified_count = modified_count
        log_row.removed_count = removed_count

        await db.commit()

    except Exception as exc:
        await db.rollback()
        log_row.finished_at = datetime.datetime.now(tz=datetime.timezone.utc)
        log_row.status = "error"
        log_row.error_message = str(exc)
        # Re-open a new session to save the error log since we rolled back
        async with get_db_session() as err_db:
            err_log = PlaidSyncLog(
                id=uuid.uuid4(),
                connection_id=connection_id,
                status="error",
                finished_at=datetime.datetime.now(tz=datetime.timezone.utc),
                added_count=0,
                modified_count=0,
                removed_count=0,
                error_message=str(exc),
            )
            err_db.add(err_log)
            await err_db.commit()
        raise

    return {
        "added": added_count,
        "modified": modified_count,
        "removed": removed_count,
    }


async def _ensure_accounts(
    db: AsyncSession,
    conn: PlaidConnection,
    plaid_account_ids: set,
    access_token: str,
    client,
) -> dict:
    """
    Ensure Account rows exist for each plaid_account_id.
    Returns a mapping {plaid_account_id → Account.id (UUID)}.
    """
    from plaid.model.accounts_get_request import AccountsGetRequest

    result = await db.execute(
        select(Account).where(Account.plaid_connection_id == conn.id)
    )
    existing = {a.plaid_account_id: a.id for a in result.scalars().all()}

    missing = plaid_account_ids - set(existing.keys())
    if missing:
        acct_response = client.accounts_get(AccountsGetRequest(access_token=access_token))
        for acct in acct_response["accounts"]:
            if acct["account_id"] not in missing:
                continue
            new_acct = Account(
                id=uuid.uuid4(),
                user_id=conn.user_id,
                plaid_connection_id=conn.id,
                plaid_account_id=acct["account_id"],
                name=acct["name"],
                official_name=acct.get("official_name"),
                type=str(acct["type"]) if acct.get("type") is not None else None,
                subtype=str(acct["subtype"]) if acct.get("subtype") is not None else None,
                currency=(
                    acct.get("balances", {}).get("iso_currency_code") or "USD"
                ),
                current_balance=acct.get("balances", {}).get("current"),
                available_balance=acct.get("balances", {}).get("available"),
                credit_limit=acct.get("balances", {}).get("limit"),
                is_active=True,
            )
            db.add(new_acct)
            existing[acct["account_id"]] = new_acct.id
        await db.flush()

    return existing
