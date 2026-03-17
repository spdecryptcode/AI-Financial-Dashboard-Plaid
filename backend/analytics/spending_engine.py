"""
Spending analytics engine.

Computes MonthlySpending and CategoryTrend rows from TransactionClean data.

Exports:
    compute_monthly_spending(user_id, year, month) — async
    compute_category_trends(user_id, year, month)  — async
"""
import uuid
import datetime
from typing import Optional

from sqlalchemy import select, func, extract
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from db.base import get_db_session
from db.models import Account, Transaction, TransactionClean, MonthlySpending, CategoryTrend


async def compute_monthly_spending(
    user_id: uuid.UUID, year: int, month: int
) -> dict:
    """
    Aggregate spending for year/month from TransactionClean.
    Writes / updates one MonthlySpending row (with by_category JSON) and returns summary dict.
    """
    async with get_db_session() as db:
        start = datetime.date(year, month, 1)
        end_month = month + 1 if month < 12 else 1
        end_year = year if month < 12 else year + 1
        end = datetime.date(end_year, end_month, 1)

        result = await db.execute(
            select(
                TransactionClean.ai_category,
                func.sum(Transaction.amount).label("total"),
                func.count(Transaction.id).label("cnt"),
            )
            .join(Transaction, TransactionClean.transaction_id == Transaction.id)
            .join(Account, Transaction.account_id == Account.id)
            .where(Transaction.date >= start)
            .where(Transaction.date < end)
            .where(Account.user_id == user_id)
            .where(TransactionClean.is_income == False)  # noqa: E712
            .where(TransactionClean.is_transfer == False)  # noqa: E712
            .group_by(TransactionClean.ai_category)
        )
        rows = result.all()

        by_category = {r.ai_category: float(r.total) for r in rows}
        total_amount = sum(by_category.values())

        # Upsert ONE MonthlySpending row per user/year/month with by_category JSON
        stmt = pg_insert(MonthlySpending).values(
            id=uuid.uuid4(),
            user_id=user_id,
            year=year,
            month=month,
            total_amount=total_amount,
            by_category=by_category,
        ).on_conflict_do_update(
            constraint="uq_monthly_spending_user_ym",
            set_={"total_amount": total_amount, "by_category": by_category},
        )
        await db.execute(stmt)
        await db.commit()

    return {"year": year, "month": month, "total_amount": total_amount, "by_category": by_category}


async def compute_category_trends(
    user_id: uuid.UUID, year: int, month: int
) -> list[dict]:
    """
    Compute CategoryTrend rows comparing current month vs prior month.
    Returns a list of trend dicts suitable for the /spending/trends endpoint.
    """
    async with get_db_session() as db:
        current = await compute_monthly_spending(user_id, year, month)
        prev_month = month - 1 if month > 1 else 12
        prev_year = year if month > 1 else year - 1
        previous = await _get_monthly_by_category(db, user_id, prev_year, prev_month)

        trends = []
        all_categories = set(current["by_category"]) | set(previous)
        for cat in all_categories:
            cur_amt = current["by_category"].get(cat, 0.0)
            prev_amt = previous.get(cat, 0.0)
            if prev_amt > 0:
                pct_change = ((cur_amt - prev_amt) / prev_amt) * 100
            else:
                pct_change = 100.0 if cur_amt > 0 else 0.0
            direction = "up" if pct_change > 5 else "down" if pct_change < -5 else "stable"

            stmt = pg_insert(CategoryTrend).values(
                id=uuid.uuid4(),
                user_id=user_id,
                year=year,
                month=month,
                category=cat,
                total_amount=cur_amt,
                transaction_count=None,
                prev_month_amount=prev_amt,
                pct_change=round(pct_change, 2),
                trend_direction=direction,
            ).on_conflict_do_update(
                constraint="uq_category_trends_user_ymc",
                set_={
                    "total_amount": cur_amt,
                    "prev_month_amount": prev_amt,
                    "pct_change": round(pct_change, 2),
                    "trend_direction": direction,
                },
            )
            await db.execute(stmt)
            trends.append(
                {
                    "category": cat,
                    "total_amount": cur_amt,
                    "prev_month_amount": prev_amt,
                    "pct_change": round(pct_change, 2),
                    "trend_direction": direction,
                }
            )
        await db.commit()

    return trends


async def get_annual_spending(user_id: uuid.UUID, year: int) -> dict:
    """
    Aggregate spending for every month of year from TransactionClean.
    Returns: {year, total_amount, by_category, months: [{month, month_name, total_amount, by_category}]}
    """
    import calendar
    async with get_db_session() as db:
        start = datetime.date(year, 1, 1)
        end = datetime.date(year + 1, 1, 1)
        result = await db.execute(
            select(
                extract("month", Transaction.date).label("month_num"),
                TransactionClean.ai_category,
                func.sum(Transaction.amount).label("total"),
            )
            .join(TransactionClean, TransactionClean.transaction_id == Transaction.id)
            .join(Account, Transaction.account_id == Account.id)
            .where(Transaction.date >= start)
            .where(Transaction.date < end)
            .where(Account.user_id == user_id)
            .where(TransactionClean.is_income == False)  # noqa: E712
            .where(TransactionClean.is_transfer == False)  # noqa: E712
            .group_by("month_num", TransactionClean.ai_category)
            .order_by("month_num")
        )
        rows = result.all()

    monthly: dict[int, dict] = {}
    annual_by_category: dict[str, float] = {}
    for row in rows:
        m = int(row.month_num)
        if m not in monthly:
            monthly[m] = {
                "month": m,
                "month_name": calendar.month_abbr[m],
                "total_amount": 0.0,
                "by_category": {},
            }
        amt = float(row.total)
        monthly[m]["by_category"][row.ai_category] = amt
        monthly[m]["total_amount"] += amt
        annual_by_category[row.ai_category] = annual_by_category.get(row.ai_category, 0.0) + amt

    months_list = []
    for m in range(1, 13):
        if m in monthly:
            months_list.append(monthly[m])
        else:
            months_list.append({
                "month": m,
                "month_name": calendar.month_abbr[m],
                "total_amount": 0.0,
                "by_category": {},
            })

    return {
        "year": year,
        "total_amount": sum(annual_by_category.values()),
        "by_category": annual_by_category,
        "months": months_list,
    }


async def get_spending_by_account(
    user_id: uuid.UUID, start_date: datetime.date, end_date: datetime.date
) -> list:
    """
    Aggregate spending per account for the given inclusive date range.
    Returns list of {account_id, account_name, account_type, total_amount, by_category}.
    """
    end_exclusive = end_date + datetime.timedelta(days=1)
    async with get_db_session() as db:
        result = await db.execute(
            select(
                Account.id.label("account_id"),
                Account.name.label("account_name"),
                Account.official_name.label("official_name"),
                Account.type.label("account_type"),
                TransactionClean.ai_category,
                func.sum(Transaction.amount).label("total"),
            )
            .join(Account, Transaction.account_id == Account.id)
            .join(TransactionClean, TransactionClean.transaction_id == Transaction.id)
            .where(Transaction.date >= start_date)
            .where(Transaction.date < end_exclusive)
            .where(Account.user_id == user_id)
            .where(TransactionClean.is_income == False)  # noqa: E712
            .where(TransactionClean.is_transfer == False)  # noqa: E712
            .group_by(
                Account.id, Account.name, Account.official_name,
                Account.type, TransactionClean.ai_category,
            )
            .order_by(Account.name)
        )
        rows = result.all()

    accounts: dict[str, dict] = {}
    for row in rows:
        aid = str(row.account_id)
        if aid not in accounts:
            accounts[aid] = {
                "account_id": aid,
                "account_name": row.account_name,
                "official_name": row.official_name,
                "account_type": row.account_type,
                "total_amount": 0.0,
                "by_category": {},
            }
        amt = float(row.total)
        accounts[aid]["by_category"][row.ai_category] = amt
        accounts[aid]["total_amount"] += amt

    return sorted(accounts.values(), key=lambda x: x["total_amount"], reverse=True)


async def get_spending_by_date_range(
    user_id: uuid.UUID, start_date: datetime.date, end_date: datetime.date
) -> dict:
    """
    Aggregate spending between start_date (inclusive) and end_date (inclusive)
    from TransactionClean. Returns total_amount and by_category breakdown.
    Excludes income and transfer transactions.
    """
    async with get_db_session() as db:
        # end_date is inclusive, so query up to the next day
        end_exclusive = end_date + datetime.timedelta(days=1)

        result = await db.execute(
            select(
                TransactionClean.ai_category,
                func.sum(Transaction.amount).label("total"),
                func.count(Transaction.id).label("cnt"),
            )
            .join(Transaction, TransactionClean.transaction_id == Transaction.id)
            .join(Account, Transaction.account_id == Account.id)
            .where(Transaction.date >= start_date)
            .where(Transaction.date < end_exclusive)
            .where(Account.user_id == user_id)
            .where(TransactionClean.is_income == False)  # noqa: E712
            .where(TransactionClean.is_transfer == False)  # noqa: E712
            .group_by(TransactionClean.ai_category)
        )
        rows = result.all()

    by_category = {r.ai_category: float(r.total) for r in rows}
    total_amount = sum(by_category.values())
    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "total_amount": total_amount,
        "by_category": by_category,
    }


async def _get_monthly_by_category(
    db: AsyncSession, user_id: uuid.UUID, year: int, month: int
) -> dict:
    result = await db.execute(
        select(MonthlySpending).where(
            MonthlySpending.user_id == user_id,
            MonthlySpending.year == year,
            MonthlySpending.month == month,
        )
    )
    row = result.scalar_one_or_none()
    if row is None or row.by_category is None:
        return {}
    return {k: float(v) for k, v in row.by_category.items()}

