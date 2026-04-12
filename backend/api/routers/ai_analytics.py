"""
AI Analytics endpoints — spending anomalies, subscription audit,
cash-flow forecast, and portfolio health score.
"""
from __future__ import annotations

import uuid
import datetime
from collections import defaultdict

from fastapi import APIRouter
from sqlalchemy import select, func as sqlfunc

from db.base import get_db_session
from db.models import (
    Account,
    Transaction,
    TransactionClean,
    MonthlySpending,
    PortfolioPosition,
    PortfolioAllocation,
)

router = APIRouter(tags=["ai-analytics"])
_DEV_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@router.get("/ai/spending-anomalies")
async def get_spending_anomalies():
    """
    Compare current month's per-category spending against a 3-month rolling average.
    Flags anomalous categories and individual high-value transactions.
    Returns AI categorization confidence breakdown.
    """
    today = datetime.date.today()
    current_m, current_y = today.month, today.year

    async with get_db_session() as db:
        # ── historical monthly spending (3 months back) ──────────────────────
        historical_cats: dict[str, list[float]] = defaultdict(list)
        for delta in range(1, 4):
            m = current_m - delta
            y = current_y
            if m <= 0:
                m += 12
                y -= 1
            result = await db.execute(
                select(MonthlySpending).where(
                    MonthlySpending.user_id == _DEV_USER_ID,
                    MonthlySpending.year == y,
                    MonthlySpending.month == m,
                )
            )
            row = result.scalar_one_or_none()
            if row and row.by_category:
                for cat, amt in row.by_category.items():
                    if cat not in ("income", "transfer"):
                        historical_cats[cat].append(abs(float(amt)))

        # ── current month spending ───────────────────────────────────────────
        result = await db.execute(
            select(MonthlySpending).where(
                MonthlySpending.user_id == _DEV_USER_ID,
                MonthlySpending.year == current_y,
                MonthlySpending.month == current_m,
            )
        )
        current_row = result.scalar_one_or_none()
        current_cats: dict[str, float] = {}
        if current_row and current_row.by_category:
            current_cats = {
                k: abs(float(v))
                for k, v in current_row.by_category.items()
                if k not in ("income", "transfer")
            }

        # ── category-level anomalies ─────────────────────────────────────────
        category_anomalies = []
        for cat, current_amt in current_cats.items():
            hist = historical_cats.get(cat, [])
            if hist:
                avg = sum(hist) / len(hist)
                pct_change = ((current_amt - avg) / avg * 100) if avg > 0 else 0
                if pct_change > 25 and current_amt > 15:
                    category_anomalies.append({
                        "category": cat,
                        "current_amount": round(current_amt, 2),
                        "historical_avg": round(avg, 2),
                        "pct_change": round(pct_change, 1),
                        "severity": "high" if pct_change > 75 else "medium",
                    })
            elif current_amt > 10:
                category_anomalies.append({
                    "category": cat,
                    "current_amount": round(current_amt, 2),
                    "historical_avg": 0.0,
                    "pct_change": 100.0,
                    "severity": "info",
                })
        category_anomalies.sort(key=lambda x: x["pct_change"], reverse=True)

        # ── anomalous individual transactions ────────────────────────────────
        end_m = current_m + 1 if current_m < 12 else 1
        end_y = current_y if current_m < 12 else current_y + 1
        start = datetime.date(current_y, current_m, 1)
        end = datetime.date(end_y, end_m, 1)

        txn_result = await db.execute(
            select(
                Transaction.id,
                Transaction.date,
                Transaction.amount,
                Transaction.description,
                Transaction.merchant_name,
                TransactionClean.ai_category,
                TransactionClean.confidence,
            )
            .join(TransactionClean, TransactionClean.transaction_id == Transaction.id)
            .join(Account, Transaction.account_id == Account.id)
            .where(
                Account.user_id == _DEV_USER_ID,
                Transaction.date >= start,
                Transaction.date < end,
                TransactionClean.is_income == False,  # noqa: E712
                TransactionClean.is_transfer == False,  # noqa: E712
            )
            .order_by(Transaction.amount.desc())
            .limit(50)
        )
        txns = txn_result.all()

        anomalous_txns = []
        for t in txns:
            hist = historical_cats.get(t.ai_category, [])
            if hist:
                per_txn_avg = (sum(hist) / len(hist)) / 5
                if float(t.amount) > per_txn_avg * 1.8 and float(t.amount) > 30:
                    anomalous_txns.append({
                        "id": str(t.id),
                        "date": str(t.date),
                        "amount": float(t.amount),
                        "description": t.description,
                        "merchant": t.merchant_name,
                        "category": t.ai_category,
                        "confidence": round(float(t.confidence) * 100, 1) if t.confidence else None,
                        "expected_approx": round(per_txn_avg, 2),
                        "ratio": round(float(t.amount) / per_txn_avg, 1) if per_txn_avg > 0 else None,
                    })
        anomalous_txns = anomalous_txns[:6]

        # ── AI confidence breakdown ──────────────────────────────────────────
        conf_result = await db.execute(
            select(
                TransactionClean.ai_category,
                sqlfunc.avg(TransactionClean.confidence).label("avg_conf"),
                sqlfunc.count(TransactionClean.id).label("cnt"),
            )
            .join(Transaction, TransactionClean.transaction_id == Transaction.id)
            .join(Account, Transaction.account_id == Account.id)
            .where(
                Account.user_id == _DEV_USER_ID,
                Transaction.date >= start,
                Transaction.date < end,
            )
            .group_by(TransactionClean.ai_category)
        )
        confidence_breakdown = [
            {
                "category": r.ai_category,
                "avg_confidence": round(float(r.avg_conf) * 100, 1) if r.avg_conf else None,
                "transaction_count": r.cnt,
            }
            for r in conf_result.all()
        ]

    return {
        "month": {"year": current_y, "month": current_m},
        "category_anomalies": category_anomalies,
        "anomalous_transactions": anomalous_txns,
        "confidence_breakdown": confidence_breakdown,
    }


@router.get("/ai/subscription-audit")
async def get_subscription_audit():
    """
    Analyze all subscription-flagged transactions.
    Groups by merchant, computes monthly/annual costs.
    Flags merchants not charged recently as potentially unused.
    """
    today = datetime.date.today()
    one_year_ago = today - datetime.timedelta(days=365)

    async with get_db_session() as db:
        result = await db.execute(
            select(
                Transaction.date,
                Transaction.amount,
                Transaction.merchant_name,
                Transaction.description,
                TransactionClean.normalized_merchant,
            )
            .join(TransactionClean, TransactionClean.transaction_id == Transaction.id)
            .join(Account, Transaction.account_id == Account.id)
            .where(
                Account.user_id == _DEV_USER_ID,
                TransactionClean.is_subscription == True,  # noqa: E712
                Transaction.date >= one_year_ago,
                TransactionClean.is_income == False,  # noqa: E712
            )
            .order_by(Transaction.merchant_name, Transaction.date.desc())
        )
        rows = result.all()

    merchant_data: dict[str, list] = defaultdict(list)
    for r in rows:
        key = r.normalized_merchant or r.merchant_name or r.description[:30]
        merchant_data[key].append({"date": r.date, "amount": float(r.amount)})

    subscriptions = []
    for merchant, charges in merchant_data.items():
        amounts = [c["amount"] for c in charges]
        dates = sorted([c["date"] for c in charges])
        latest = max(dates)
        days_since_last = (today - latest).days
        span_days = max(1, (today - dates[0]).days)
        monthly_cost = sum(amounts) / max(1, span_days / 30)
        annual_cost = monthly_cost * 12

        if len(dates) >= 2:
            gaps = [(dates[i + 1] - dates[i]).days for i in range(len(dates) - 1)]
            avg_gap = sum(gaps) / len(gaps)
            frequency = "weekly" if avg_gap < 10 else "annual" if avg_gap > 200 else "monthly"
        else:
            frequency = "unknown"

        subscriptions.append({
            "merchant": merchant,
            "charge_count": len(charges),
            "avg_charge": round(sum(amounts) / len(amounts), 2),
            "monthly_cost": round(monthly_cost, 2),
            "annual_cost": round(annual_cost, 2),
            "last_charged": str(latest),
            "days_since_last_charge": days_since_last,
            "frequency": frequency,
            "is_potentially_unused": days_since_last > 45 and frequency == "monthly",
        })

    subscriptions.sort(key=lambda x: x["annual_cost"], reverse=True)
    total_annual = sum(s["annual_cost"] for s in subscriptions)
    wasted = sum(s["annual_cost"] for s in subscriptions if s["is_potentially_unused"])

    return {
        "subscriptions": subscriptions,
        "total_annual_cost": round(total_annual, 2),
        "total_monthly_cost": round(total_annual / 12, 2),
        "potentially_wasted_annual": round(wasted, 2),
        "unused_count": sum(1 for s in subscriptions if s["is_potentially_unused"]),
    }


@router.get("/ai/cash-flow-forecast")
async def get_cash_flow_forecast():
    """
    Predict next month's income and expenses using a 3-month rolling average.
    Returns category-level forecasts with trend directions and projected savings.
    """
    today = datetime.date.today()

    async with get_db_session() as db:
        monthly_rows = []
        for delta in range(1, 4):
            m = today.month - delta
            y = today.year
            if m <= 0:
                m += 12
                y -= 1
            result = await db.execute(
                select(MonthlySpending).where(
                    MonthlySpending.user_id == _DEV_USER_ID,
                    MonthlySpending.year == y,
                    MonthlySpending.month == m,
                )
            )
            row = result.scalar_one_or_none()
            if row:
                monthly_rows.append(row)

    if not monthly_rows:
        return {"error": "Insufficient data for forecast"}

    cat_samples: dict[str, list[float]] = defaultdict(list)
    income_samples: list[float] = []
    for row in monthly_rows:
        if not row.by_category:
            continue
        for cat, amt in row.by_category.items():
            val = abs(float(amt))
            if cat == "income":
                income_samples.append(val)
            elif cat != "transfer":
                cat_samples[cat].append(val)

    category_forecasts = []
    total_expense = 0.0
    for cat, vals in cat_samples.items():
        avg = sum(vals) / len(vals)
        trend = "stable"
        if len(vals) >= 2:
            if vals[0] > avg * 1.1:
                trend = "increasing"
            elif vals[0] < avg * 0.9:
                trend = "decreasing"
        category_forecasts.append({
            "category": cat,
            "forecast_amount": round(avg, 2),
            "trend": trend,
        })
        total_expense += avg

    category_forecasts.sort(key=lambda x: x["forecast_amount"], reverse=True)
    forecast_income = sum(income_samples) / len(income_samples) if income_samples else 0.0
    projected_savings = forecast_income - total_expense
    savings_rate = round(projected_savings / forecast_income * 100, 1) if forecast_income > 0 else 0.0

    next_m = today.month + 1 if today.month < 12 else 1
    next_y = today.year if today.month < 12 else today.year + 1

    return {
        "forecast_month": {"year": next_y, "month": next_m},
        "forecast_income": round(forecast_income, 2),
        "forecast_total_expense": round(total_expense, 2),
        "projected_savings": round(projected_savings, 2),
        "projected_savings_rate": savings_rate,
        "category_forecasts": category_forecasts,
        "based_on_months": len(monthly_rows),
    }


@router.get("/ai/portfolio-health")
async def get_portfolio_health():
    """
    Compute a portfolio health score (0–100) across 4 dimensions:
    diversification, allocation drift, concentration risk, and performance.
    Returns actionable AI-driven recommendations.
    """
    async with get_db_session() as db:
        pos_result = await db.execute(
            select(PortfolioPosition).where(PortfolioPosition.user_id == _DEV_USER_ID)
        )
        positions = pos_result.scalars().all()

        alloc_result = await db.execute(
            select(PortfolioAllocation).where(PortfolioAllocation.user_id == _DEV_USER_ID)
        )
        allocations = alloc_result.scalars().all()

    if not positions:
        return {"error": "No portfolio data available"}

    total_value = sum(float(p.market_value or 0) for p in positions)
    if total_value == 0:
        return {"error": "Portfolio value is zero"}

    # ── Diversification (0–25) ───────────────────────────────────────────────
    asset_classes = {p.asset_class for p in positions if p.asset_class}
    diversification_score = min(25.0, (len(asset_classes) / 6) * 15 + (min(len(positions), 10) / 10) * 10)

    # ── Allocation drift (0–25) ──────────────────────────────────────────────
    avg_drift = 0.0
    if allocations:
        avg_drift = sum(abs(float(a.drift_pct or 0)) for a in allocations) / len(allocations)
    drift_score = max(0.0, 25.0 - avg_drift * 1.5)

    # ── Concentration risk (0–25) ────────────────────────────────────────────
    max_position_pct = max(float(p.market_value or 0) / total_value * 100 for p in positions)
    concentration_score = max(0.0, 25.0 - max(0.0, (max_position_pct - 20) * 0.5))

    # ── Performance (0–25) ──────────────────────────────────────────────────
    total_gl = sum(float(p.unrealized_gain_loss or 0) for p in positions)
    gl_ratio = total_gl / total_value * 100
    performance_score = min(25.0, max(0.0, 12.5 + gl_ratio * 0.4))

    overall = int(round(diversification_score + drift_score + concentration_score + performance_score))

    if overall >= 80:
        rating, color = "Excellent", "green"
    elif overall >= 65:
        rating, color = "Good", "blue"
    elif overall >= 50:
        rating, color = "Fair", "yellow"
    else:
        rating, color = "Needs Attention", "red"

    # ── Recommendations ──────────────────────────────────────────────────────
    recs = []
    if allocations and avg_drift > 8:
        for a in sorted(allocations, key=lambda x: abs(float(x.drift_pct or 0)), reverse=True)[:3]:
            drift = float(a.drift_pct or 0)
            if abs(drift) > 5:
                verb = "Reduce" if drift > 0 else "Increase"
                recs.append({
                    "type": "rebalance",
                    "severity": "warning" if abs(drift) > 10 else "info",
                    "title": f"{verb} {a.asset_class.replace('_', ' ').title()}",
                    "detail": f"Currently {float(a.actual_pct or 0):.1f}% vs {float(a.target_pct or 0):.1f}% target ({drift:+.1f}% drift)",
                })

    if max_position_pct > 30:
        top = max(positions, key=lambda p: float(p.market_value or 0))
        top_label = top.security_name or top.ticker_symbol or "Unknown Security"
        recs.append({
            "type": "concentration",
            "severity": "warning",
            "title": f"High concentration in {top_label}",
            "detail": f"{max_position_pct:.1f}% of portfolio in one position — consider trimming",
        })

    if len(asset_classes) < 3:
        recs.append({
            "type": "diversification",
            "severity": "warning",
            "title": "Expand asset class exposure",
            "detail": f"Only {len(asset_classes)} asset class detected — broader diversification reduces risk",
        })

    if gl_ratio > 15:
        recs.append({
            "type": "tax",
            "severity": "info",
            "title": "Review for tax-loss harvesting",
            "detail": f"Unrealized gain of {gl_ratio:.1f}% — evaluate tax optimization before year end",
        })

    if not recs:
        recs.append({
            "type": "positive",
            "severity": "success",
            "title": "Portfolio is well-balanced",
            "detail": "No significant rebalancing actions needed at this time",
        })

    return {
        "overall_score": overall,
        "rating": rating,
        "rating_color": color,
        "score_breakdown": {
            "diversification": round(diversification_score, 1),
            "allocation_drift": round(drift_score, 1),
            "concentration_risk": round(concentration_score, 1),
            "performance": round(performance_score, 1),
        },
        "metrics": {
            "num_positions": len(positions),
            "num_asset_classes": len(asset_classes),
            "avg_drift_pct": round(avg_drift, 2),
            "max_position_pct": round(max_position_pct, 2),
            "unrealized_gain_loss_pct": round(gl_ratio, 2),
            "total_value": round(total_value, 2),
        },
        "recommendations": recs,
    }
