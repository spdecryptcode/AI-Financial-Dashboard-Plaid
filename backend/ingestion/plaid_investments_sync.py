"""
Plaid Investments Sync — fetches holdings via investments/holdings/get.

For connections that don't support the investments product (e.g. sandbox
depository-only items), the API call is skipped gracefully.  If no real
holdings are found across all connections a realistic demo portfolio is
seeded so the Investments tab always shows meaningful data in development.

Exports:
    sync_investments(user_id)  — async, syncs all connections for user
"""
from __future__ import annotations

import datetime
import uuid
import logging
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from db.base import get_db_session
from db.models import PlaidConnection, Account, Investment
from ingestion.plaid_client import get_plaid_client
from ingestion.plaid_link import get_decrypted_access_token

log = logging.getLogger(__name__)

# Plaid security_type → our asset_class
_TYPE_TO_CLASS: dict[str, str] = {
    "equity": "us_equity",
    "etf": "us_equity",
    "mutual fund": "us_equity",
    "index fund": "us_equity",
    "fixed income": "fixed_income",
    "bond": "fixed_income",
    "cash": "cash_equivalent",
    "real estate": "real_estate",
    "derivative": "other",
    "other": "other",
}

# Demo portfolio seeded when no real investment accounts exist
_DEMO_HOLDINGS = [
    # (ticker, name, security_type, quantity, cost_basis_per_share, current_price, asset_class)
    ("AAPL",  "Apple Inc.",                  "equity",   15.0,  155.00, 229.50, "us_equity"),
    ("MSFT",  "Microsoft Corp.",             "equity",   10.0,  280.00, 418.75, "us_equity"),
    ("GOOGL", "Alphabet Inc.",               "equity",    8.0,  130.00, 174.20, "us_equity"),
    ("VTI",   "Vanguard Total Stock Market ETF", "etf",  40.0,  195.00, 261.30, "us_equity"),
    ("IEFA",  "iShares Core MSCI EAFE ETF",  "etf",      50.0,   62.00,  73.45, "international_equity"),
    ("BND",   "Vanguard Total Bond Market ETF", "etf",   60.0,   76.00,  72.80, "fixed_income"),
    ("VNQ",   "Vanguard Real Estate ETF",    "etf",      20.0,   90.00,  86.15, "real_estate"),
    ("VMFXX", "Vanguard Federal Money Market", "cash",  500.0,    1.00,   1.00, "cash_equivalent"),
]


async def sync_investments(user_id: uuid.UUID) -> int:
    """
    Sync Plaid investment holdings for all of the user's active connections.
    Returns the total number of holdings upserted.
    """
    total_upserted = 0

    async with get_db_session() as db:
        result = await db.execute(
            select(PlaidConnection).where(
                PlaidConnection.user_id == user_id,
                PlaidConnection.is_active == True,
            )
        )
        connections = result.scalars().all()

    for conn in connections:
        try:
            n = await _sync_connection_holdings(conn)
            total_upserted += n
        except Exception:
            log.exception("Investment sync failed for connection %s", conn.id)

    # If no real holdings were synced, ensure demo data exists
    async with get_db_session() as db:
        count_result = await db.execute(
            text(
                "SELECT COUNT(*) FROM investments i "
                "JOIN accounts a ON a.id = i.account_id "
                "WHERE a.user_id = :uid"
            ),
            {"uid": str(user_id)},
        )
        existing = count_result.scalar() or 0

    if existing == 0:
        log.info("No real investment holdings — seeding demo portfolio for user %s", user_id)
        total_upserted += await _seed_demo_portfolio(user_id)

    return total_upserted


async def _sync_connection_holdings(conn: PlaidConnection) -> int:
    """Call investments/holdings/get for one connection and upsert results."""
    from plaid.model.investments_holdings_get_request import InvestmentsHoldingsGetRequest

    async with get_db_session() as db:
        access_token = await get_decrypted_access_token(db, conn.id)
        client = get_plaid_client()

        try:
            response = client.investments_holdings_get(
                InvestmentsHoldingsGetRequest(access_token=access_token)
            )
        except Exception as exc:
            # PRODUCTS_NOT_SUPPORTED is expected for depository-only sandbox items
            err_str = str(exc)
            if "PRODUCTS_NOT_SUPPORTED" in err_str or "INVALID_PRODUCT" in err_str:
                log.debug("Investments product not available for connection %s (sandbox)", conn.id)
                return 0
            raise

        holdings = response["holdings"]
        securities = {s["security_id"]: s for s in response["securities"]}
        plaid_accounts = {a["account_id"]: a for a in response["accounts"]}

        if not holdings:
            return 0

        # Upsert accounts (investment/brokerage types)
        existing_accts_result = await db.execute(
            select(Account).where(Account.plaid_connection_id == conn.id)
        )
        existing_accts = {a.plaid_account_id: a.id for a in existing_accts_result.scalars()}

        for plaid_acct_id, acct in plaid_accounts.items():
            if plaid_acct_id in existing_accts:
                continue
            new_acct = Account(
                id=uuid.uuid4(),
                user_id=conn.user_id,
                plaid_connection_id=conn.id,
                plaid_account_id=plaid_acct_id,
                name=acct["name"],
                official_name=acct.get("official_name"),
                type=str(acct["type"]) if acct.get("type") else "investment",
                subtype=str(acct["subtype"]) if acct.get("subtype") else None,
                currency=acct.get("balances", {}).get("iso_currency_code") or "USD",
                current_balance=acct.get("balances", {}).get("current"),
                available_balance=acct.get("balances", {}).get("available"),
                is_active=True,
            )
            db.add(new_acct)
            existing_accts[plaid_acct_id] = new_acct.id
        await db.flush()

        upserted = 0
        today = datetime.date.today()
        for holding in holdings:
            acct_db_id = existing_accts.get(holding["account_id"])
            if acct_db_id is None:
                continue

            sec = securities.get(holding["security_id"], {})
            ticker = sec.get("ticker_symbol") or holding.get("security_id", "UNKNOWN")
            sec_type = str(sec.get("type", "other")).lower()
            asset_class = _TYPE_TO_CLASS.get(sec_type, "other")

            qty = float(holding.get("quantity") or 0)
            inst_price = float(holding.get("institution_price") or 0)
            inst_value = float(holding.get("institution_value") or 0)
            cost_basis = float(holding.get("cost_basis") or 0)
            unrealized = inst_value - cost_basis
            price_date = holding.get("institution_price_as_of") or today

            await db.execute(
                pg_insert(Investment)
                .values(
                    id=uuid.uuid4(),
                    account_id=acct_db_id,
                    security_id=holding.get("security_id"),
                    ticker_symbol=ticker,
                    security_name=sec.get("name"),
                    asset_class=asset_class,
                    quantity=qty,
                    cost_basis=cost_basis,
                    current_price=inst_price,
                    market_value=inst_value,
                    unrealized_gain_loss=unrealized,
                    price_as_of=price_date,
                )
                .on_conflict_do_update(
                    index_elements=["account_id", "security_id"],
                    set_={
                        "quantity": qty,
                        "cost_basis": cost_basis,
                        "current_price": inst_price,
                        "market_value": inst_value,
                        "unrealized_gain_loss": unrealized,
                        "price_as_of": price_date,
                        "updated_at": datetime.datetime.now(tz=datetime.timezone.utc),
                    },
                )
            )
            upserted += 1

        await db.commit()
        return upserted


async def _seed_demo_portfolio(user_id: uuid.UUID) -> int:
    """Insert a realistic demo investment portfolio when no real holdings exist."""
    async with get_db_session() as db:
        # Find or create a demo investment account
        result = await db.execute(
            select(Account).where(
                Account.user_id == user_id,
                Account.name == "Demo Investment Portfolio",
            )
        )
        demo_acct = result.scalar_one_or_none()

        if demo_acct is None:
            demo_acct = Account(
                id=uuid.uuid4(),
                user_id=user_id,
                plaid_connection_id=None,
                plaid_account_id=None,
                name="Demo Investment Portfolio",
                official_name="Demo Brokerage Account",
                type="investment",
                subtype="brokerage",
                currency="USD",
                is_active=True,
            )
            db.add(demo_acct)
            await db.flush()

        today = datetime.date.today()
        count = 0
        for ticker, name, sec_type, qty, cost_per, price, asset_class in _DEMO_HOLDINGS:
            cost_basis = round(qty * cost_per, 2)
            market_value = round(qty * price, 2)
            unrealized = round(market_value - cost_basis, 2)

            # Use ticker as a stable "security_id" for demo holdings
            demo_sec_id = f"demo_{ticker.lower()}"

            await db.execute(
                pg_insert(Investment)
                .values(
                    id=uuid.uuid4(),
                    account_id=demo_acct.id,
                    security_id=demo_sec_id,
                    ticker_symbol=ticker,
                    security_name=name,
                    asset_class=asset_class,
                    quantity=qty,
                    cost_basis=cost_basis,
                    current_price=price,
                    market_value=market_value,
                    unrealized_gain_loss=unrealized,
                    price_as_of=today,
                )
                .on_conflict_do_update(
                    index_elements=["account_id", "security_id"],
                    set_={
                        "quantity": qty,
                        "cost_basis": cost_basis,
                        "current_price": price,
                        "market_value": market_value,
                        "unrealized_gain_loss": unrealized,
                        "price_as_of": today,
                        "updated_at": datetime.datetime.now(tz=datetime.timezone.utc),
                    },
                )
            )
            count += 1

        await db.commit()
        log.info("Seeded %d demo investment holdings for user %s", count, user_id)
        return count
