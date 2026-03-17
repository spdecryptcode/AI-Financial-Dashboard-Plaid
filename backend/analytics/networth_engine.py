"""
Net-worth analytics engine.

Computes a NetWorthHistory snapshot (assets, liabilities, net worth) for
the current date and updates AssetSummary / LiabilitySummary breakdowns.

Exports:
    compute_networth_snapshot() — async, idempotent for today
"""
import uuid
import datetime
from decimal import Decimal

from sqlalchemy import select, func
from sqlalchemy.dialects.postgresql import insert as pg_insert

from db.base import get_db_session
from db.models import (
    Account,
    Investment,
    NetWorthHistory,
    AssetSummary,
    LiabilitySummary,
)


async def compute_networth_snapshot(user_id: uuid.UUID) -> dict:
    today = datetime.date.today()

    async with get_db_session() as db:
        # --- aggregate balances from user's accounts ---
        acct_result = await db.execute(
            select(Account).where(
                Account.user_id == user_id,
                Account.is_active == True,
            )
        )
        accounts = acct_result.scalars().all()

        cash = Decimal(0)
        investments_value = Decimal(0)
        credit_card_debt = Decimal(0)
        loan_debt = Decimal(0)

        for acct in accounts:
            bal = Decimal(str(acct.current_balance or 0))
            acct_type = (acct.type or "").lower()
            acct_subtype = (acct.subtype or "").lower()
            if acct_type in ("checking", "savings") or (acct_type == "depository"):
                cash += bal
            elif acct_type in ("investment", "brokerage"):
                investments_value += bal
            elif acct_type == "credit":
                credit_card_debt += abs(bal)
            elif acct_type in ("loan", "mortgage"):
                loan_debt += abs(bal)

        # Override investment value from actual holdings if available
        inv_result = await db.execute(
            select(func.sum(Investment.market_value))
            .join(Account, Investment.account_id == Account.id)
            .where(Account.user_id == user_id)
        )
        inv_sum = inv_result.scalar()
        if inv_sum is not None:
            investments_value = Decimal(str(inv_sum))

        total_assets = cash + investments_value
        total_liabilities = credit_card_debt + loan_debt
        net_worth = total_assets - total_liabilities

        # Upsert NetWorthHistory — one row per user/snapshot_date
        stmt = pg_insert(NetWorthHistory).values(
            id=uuid.uuid4(),
            user_id=user_id,
            snapshot_date=today,
            total_assets=float(total_assets),
            total_liabilities=float(total_liabilities),
            net_worth=float(net_worth),
        ).on_conflict_do_update(
            constraint="uq_net_worth_user_date",
            set_={
                "total_assets": float(total_assets),
                "total_liabilities": float(total_liabilities),
                "net_worth": float(net_worth),
            },
        )
        await db.execute(stmt)

        # Upsert AssetSummary — one row per user/snapshot_date
        stmt2 = pg_insert(AssetSummary).values(
            id=uuid.uuid4(),
            user_id=user_id,
            snapshot_date=today,
            cash=float(cash),
            investments=float(investments_value),
            real_estate=0.0,
            other_assets=0.0,
        ).on_conflict_do_update(
            constraint="uq_asset_summary_user_date",
            set_={
                "cash": float(cash),
                "investments": float(investments_value),
            },
        )
        await db.execute(stmt2)

        # Upsert LiabilitySummary — one row per user/snapshot_date
        stmt3 = pg_insert(LiabilitySummary).values(
            id=uuid.uuid4(),
            user_id=user_id,
            snapshot_date=today,
            credit_card_debt=float(credit_card_debt),
            loans=float(loan_debt),
            mortgage=0.0,
            other_liabilities=0.0,
        ).on_conflict_do_update(
            constraint="uq_liabilities_summary_user_date",
            set_={
                "credit_card_debt": float(credit_card_debt),
                "loans": float(loan_debt),
            },
        )
        await db.execute(stmt3)

        await db.commit()

    return {
        "snapshot_date": today.isoformat(),
        "total_assets": float(total_assets),
        "total_liabilities": float(total_liabilities),
        "net_worth": float(net_worth),
        "cash": float(cash),
        "investments": float(investments_value),
        "credit_card_debt": float(credit_card_debt),
        "loans": float(loan_debt),
    }


async def get_networth_history(user_id: uuid.UUID, limit: int = 90) -> list[dict]:
    """Return the last `limit` net-worth snapshots for the user."""
    async with get_db_session() as db:
        result = await db.execute(
            select(NetWorthHistory)
            .where(NetWorthHistory.user_id == user_id)
            .order_by(NetWorthHistory.snapshot_date.desc())
            .limit(limit)
        )
        rows = result.scalars().all()

    return [
        {
            "snapshot_date": r.snapshot_date.isoformat(),
            "total_assets": float(r.total_assets or 0),
            "total_liabilities": float(r.total_liabilities or 0),
            "net_worth": float(r.net_worth or 0),
        }
        for r in reversed(rows)
    ]
