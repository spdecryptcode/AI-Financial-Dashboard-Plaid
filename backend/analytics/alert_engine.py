"""
Rule-based alert engine — runs automatically after every sync.

Checks:
  1. Large transaction  — any single debit > $500
  2. Spending spike     — this month's spend > 150% of last month's
  3. Low balance        — any depository account balance < $100
  4. High credit usage  — credit card balance > 80% of credit limit

Deduplicates: won't re-fire the same alert_type in the same calendar month.
"""
from __future__ import annotations
import uuid
import datetime
import logging

from sqlalchemy import select, and_, extract
from db.base import get_db_session
from db.models import Alert, Account, Transaction

log = logging.getLogger(__name__)

_LARGE_TXN_THRESHOLD = 500.0   # USD
_SPENDING_SPIKE_RATIO = 1.5    # 150% of last month
_LOW_BALANCE_THRESHOLD = 100.0 # USD
_CREDIT_USAGE_LIMIT = 0.80     # 80%


async def run_alert_checks(user_id: uuid.UUID) -> int:
    """Run all rule checks and persist new alerts. Returns count of alerts fired."""
    fired = 0
    fired += await _check_large_transactions(user_id)
    fired += await _check_spending_spike(user_id)
    fired += await _check_low_balance(user_id)
    fired += await _check_credit_usage(user_id)
    log.info("Alert checks complete for user %s: %d alert(s) fired", user_id, fired)
    return fired


async def _already_fired(user_id: uuid.UUID, alert_type: str) -> bool:
    """Return True if this alert_type already fired this calendar month."""
    now = datetime.datetime.now(datetime.timezone.utc)
    async with get_db_session() as db:
        result = await db.execute(
            select(Alert).where(
                and_(
                    Alert.user_id == user_id,
                    Alert.alert_type == alert_type,
                    extract("year", Alert.triggered_at) == now.year,
                    extract("month", Alert.triggered_at) == now.month,
                )
            )
        )
        return result.scalar_one_or_none() is not None


async def _fire(user_id: uuid.UUID, alert_type: str, severity: str, title: str, description: str) -> None:
    async with get_db_session() as db:
        db.add(Alert(
            id=uuid.uuid4(),
            user_id=user_id,
            alert_type=alert_type,
            severity=severity,
            title=title,
            description=description,
            is_read=False,
            is_dismissed=False,
        ))
        await db.commit()
    log.info("Fired alert [%s] %s — %s", severity, alert_type, title)


async def _check_large_transactions(user_id: uuid.UUID) -> int:
    """Alert on any debit transaction > $500 in the last 7 days."""
    fired = 0
    since = datetime.date.today() - datetime.timedelta(days=7)

    async with get_db_session() as db:
        # Get account IDs for this user
        acct_result = await db.execute(
            select(Account.id).where(Account.user_id == user_id, Account.is_active == True)
        )
        account_ids = [r[0] for r in acct_result.all()]
        if not account_ids:
            return 0

        txn_result = await db.execute(
            select(Transaction).where(
                and_(
                    Transaction.account_id.in_(account_ids),
                    Transaction.amount > _LARGE_TXN_THRESHOLD,
                    Transaction.date >= since,
                    Transaction.pending == False,
                )
            ).order_by(Transaction.amount.desc()).limit(1)
        )
        txn = txn_result.scalar_one_or_none()

    if txn and not await _already_fired(user_id, "large_transaction"):
        await _fire(
            user_id,
            alert_type="large_transaction",
            severity="medium",
            title=f"Large transaction: ${txn.amount:,.2f}",
            description=(
                f"A transaction of ${txn.amount:,.2f} was recorded on {txn.date} "
                f"at {txn.merchant_name or txn.description}. "
                "Review this charge if it was unexpected."
            ),
        )
        fired += 1
    return fired


async def _check_spending_spike(user_id: uuid.UUID) -> int:
    """Alert if this month's total spending is > 150% of last month's."""
    from analytics.spending_engine import compute_monthly_spending
    today = datetime.date.today()
    last_month_dt = today.replace(day=1) - datetime.timedelta(days=1)

    this_spending = await compute_monthly_spending(user_id, today.year, today.month)
    last_spending = await compute_monthly_spending(user_id, last_month_dt.year, last_month_dt.month)

    this_amt = this_spending.get("total_amount", 0) or 0
    last_amt = last_spending.get("total_amount", 0) or 0

    # Only fire if both months have meaningful data and this month is higher
    if last_amt > 0 and this_amt > 0 and this_amt > last_amt * _SPENDING_SPIKE_RATIO:
        if not await _already_fired(user_id, "budget_exceeded"):
            pct = ((this_amt / last_amt) - 1) * 100
            await _fire(
                user_id,
                alert_type="budget_exceeded",
                severity="high",
                title=f"Spending up {pct:.0f}% vs last month",
                description=(
                    f"You've spent ${this_amt:,.2f} this month, which is {pct:.0f}% more "
                    f"than the ${last_amt:,.2f} you spent in {last_month_dt.strftime('%B')}. "
                    "Consider reviewing your spending categories."
                ),
            )
            return 1
    return 0


async def _check_low_balance(user_id: uuid.UUID) -> int:
    """Alert if any checking/savings account drops below $100."""
    async with get_db_session() as db:
        result = await db.execute(
            select(Account).where(
                and_(
                    Account.user_id == user_id,
                    Account.is_active == True,
                    Account.type.in_(["checking", "savings", "depository"]),
                    Account.current_balance < _LOW_BALANCE_THRESHOLD,
                )
            )
        )
        low_accounts = result.scalars().all()

    if low_accounts and not await _already_fired(user_id, "anomaly"):
        names = ", ".join(a.name for a in low_accounts)
        lowest = min(a.current_balance for a in low_accounts)
        await _fire(
            user_id,
            alert_type="anomaly",
            severity="high",
            title=f"Low balance: ${lowest:,.2f}",
            description=(
                f"Account(s) {names} have a balance below ${_LOW_BALANCE_THRESHOLD:.0f}. "
                "Consider transferring funds to avoid overdraft fees."
            ),
        )
        return 1
    return 0


async def _check_credit_usage(user_id: uuid.UUID) -> int:
    """Alert if any credit card is above 80% utilization."""
    async with get_db_session() as db:
        result = await db.execute(
            select(Account).where(
                and_(
                    Account.user_id == user_id,
                    Account.is_active == True,
                    Account.type == "credit",
                    Account.credit_limit != None,
                    Account.credit_limit > 0,
                )
            )
        )
        credit_accounts = result.scalars().all()

    for acct in credit_accounts:
        usage = float(acct.current_balance) / float(acct.credit_limit)
        if usage >= _CREDIT_USAGE_LIMIT:
            alert_type = "portfolio_drift"  # reuse for credit usage
            if not await _already_fired(user_id, alert_type):
                await _fire(
                    user_id,
                    alert_type=alert_type,
                    severity="medium",
                    title=f"High credit usage: {usage*100:.0f}% on {acct.name}",
                    description=(
                        f"{acct.name} is at {usage*100:.0f}% utilization "
                        f"(${acct.current_balance:,.2f} of ${acct.credit_limit:,.2f} limit). "
                        "High utilization can negatively impact your credit score."
                    ),
                )
                return 1
    return 0
