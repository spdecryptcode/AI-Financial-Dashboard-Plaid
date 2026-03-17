"""
Investment analytics engine.

Builds / refreshes PortfolioPosition and PortfolioAllocation rows from
the Investment table (populated by Plaid Investments product).

Exports:
    refresh_portfolio(user_id)     — async
    get_portfolio_summary(user_id) — async, returns dict for API
"""
import uuid
import datetime
from decimal import Decimal

from sqlalchemy import select, func
from sqlalchemy.dialects.postgresql import insert as pg_insert

from db.base import get_db_session
from db.models import Investment, Account, PortfolioPosition, PortfolioAllocation, InvestmentHistory

# Target allocation percentages (user-configurable later)
_DEFAULT_TARGET: dict[str, float] = {
    "us_equity": 40.0,
    "international_equity": 20.0,
    "fixed_income": 25.0,
    "real_estate": 5.0,
    "cash_equivalent": 5.0,
    "other": 5.0,
}


async def refresh_portfolio(user_id: uuid.UUID) -> None:
    """Aggregate Investment rows → PortfolioPosition + PortfolioAllocation + InvestmentHistory."""
    today = datetime.date.today()

    async with get_db_session() as db:
        result = await db.execute(
            select(Investment)
            .join(Account, Investment.account_id == Account.id)
            .where(Account.user_id == user_id)
        )
        investments = result.scalars().all()

        if not investments:
            return

        # Aggregate by ticker
        by_ticker: dict[str, dict] = {}
        for inv in investments:
            ticker = inv.ticker_symbol or "UNKNOWN"
            if ticker not in by_ticker:
                by_ticker[ticker] = {
                    "security_name": inv.security_name,
                    "asset_class": inv.asset_class or "other",
                    "quantity": Decimal(0),
                    "cost_basis_total": Decimal(0),
                    "market_value": Decimal(0),
                    "current_price": inv.current_price,
                    "price_as_of": inv.price_as_of,
                }
            entry = by_ticker[ticker]
            qty = Decimal(str(inv.quantity or 0))
            cb = Decimal(str(inv.cost_basis or 0))
            mv = Decimal(str(inv.market_value or 0))
            entry["quantity"] += qty
            entry["cost_basis_total"] += cb
            entry["market_value"] += mv
            if inv.current_price:
                entry["current_price"] = inv.current_price
            if inv.price_as_of:
                entry["price_as_of"] = inv.price_as_of

        total_mv = sum(e["market_value"] for e in by_ticker.values())
        total_cb = sum(e["cost_basis_total"] for e in by_ticker.values())

        for ticker, data in by_ticker.items():
            avg_cb = (
                data["cost_basis_total"] / data["quantity"]
                if data["quantity"] > 0
                else Decimal(0)
            )
            weight_pct = (data["market_value"] / total_mv) if total_mv > 0 else Decimal(0)
            unrealized = data["market_value"] - data["cost_basis_total"]

            stmt = pg_insert(PortfolioPosition).values(
                id=uuid.uuid4(),
                user_id=user_id,
                ticker_symbol=ticker,
                security_name=data["security_name"],
                asset_class=data["asset_class"],
                quantity=float(data["quantity"]),
                avg_cost_basis=float(avg_cb),
                current_price=float(data["current_price"] or 0),
                market_value=float(data["market_value"]),
                unrealized_gain_loss=float(unrealized),
                weight_pct=float(weight_pct),
                price_as_of=data["price_as_of"],
            ).on_conflict_do_update(
                constraint="uq_portfolio_positions_user_ticker",
                set_={
                    "quantity": float(data["quantity"]),
                    "avg_cost_basis": float(avg_cb),
                    "current_price": float(data["current_price"] or 0),
                    "market_value": float(data["market_value"]),
                    "unrealized_gain_loss": float(unrealized),
                    "weight_pct": float(weight_pct),
                },
            )
            await db.execute(stmt)

        # Compute allocation by asset_class
        class_mv: dict[str, float] = {}
        for data in by_ticker.values():
            ac = data["asset_class"]
            class_mv[ac] = class_mv.get(ac, 0.0) + float(data["market_value"])

        for ac, mv in class_mv.items():
            actual_pct = (mv / float(total_mv)) if total_mv > 0 else 0.0
            target_pct = _DEFAULT_TARGET.get(ac, 0.0) / 100.0
            drift_pct = actual_pct - target_pct
            stmt2 = pg_insert(PortfolioAllocation).values(
                id=uuid.uuid4(),
                user_id=user_id,
                asset_class=ac,
                actual_pct=round(actual_pct, 4),
                target_pct=round(target_pct, 4),
                drift_pct=round(drift_pct, 4),
                market_value=mv,
            ).on_conflict_do_update(
                constraint="uq_portfolio_allocations_user_class",
                set_={
                    "actual_pct": round(actual_pct, 4),
                    "target_pct": round(target_pct, 4),
                    "drift_pct": round(drift_pct, 4),
                    "market_value": mv,
                },
            )
            await db.execute(stmt2)

        # Upsert InvestmentHistory snapshot
        total_gain_loss = float(total_mv - total_cb)
        stmt3 = pg_insert(InvestmentHistory).values(
            id=uuid.uuid4(),
            user_id=user_id,
            snapshot_date=today,
            total_value=float(total_mv),
            total_cost_basis=float(total_cb),
            total_gain_loss=total_gain_loss,
        ).on_conflict_do_update(
            constraint="uq_investment_history_user_date",
            set_={
                "total_value": float(total_mv),
                "total_cost_basis": float(total_cb),
                "total_gain_loss": total_gain_loss,
            },
        )
        await db.execute(stmt3)

        await db.commit()


async def get_portfolio_summary(user_id: uuid.UUID) -> dict:
    """Return positions + allocation for the API."""
    async with get_db_session() as db:
        result = await db.execute(
            select(PortfolioPosition).where(PortfolioPosition.user_id == user_id)
        )
        positions = result.scalars().all()

        alloc_result = await db.execute(
            select(PortfolioAllocation).where(PortfolioAllocation.user_id == user_id)
        )
        allocations = alloc_result.scalars().all()

    total_value = sum(p.market_value or 0 for p in positions)
    total_gain_loss = sum(p.unrealized_gain_loss or 0 for p in positions)

    def _display_ticker(ticker: str | None, name: str | None) -> str:
        """Return a clean display ticker — abbreviate Plaid internal IDs."""
        if ticker and len(ticker) <= 12 and ticker.replace(".", "").replace("-", "").isalnum() and any(c.isalpha() for c in ticker):
            return ticker
        # Plaid internal ID: derive a short label from the security name
        if name:
            words = [w for w in name.split() if w[0:1].isalpha()]
            return "".join(w[0].upper() for w in words[:4]) or "N/A"
        return "N/A"

    return {
        "total_value": float(total_value),
        "total_unrealized_gain_loss": float(total_gain_loss),
        "positions": [
            {
                "ticker_symbol": _display_ticker(p.ticker_symbol, p.security_name),
                "security_name": p.security_name or p.ticker_symbol,
                "asset_class": p.asset_class,
                "quantity": float(p.quantity or 0),
                "avg_cost_basis": float(p.avg_cost_basis or 0),
                "current_price": float(p.current_price or 0),
                "market_value": float(p.market_value or 0),
                "unrealized_gain_loss": float(p.unrealized_gain_loss or 0),
                "weight_pct": float((p.weight_pct or 0) * 100),
            }
            for p in positions
        ],
        "allocations": [
            {
                "asset_class": a.asset_class,
                "actual_pct": float((a.actual_pct or 0) * 100),
                "target_pct": float((a.target_pct or 0) * 100),
                "drift_pct": float((a.drift_pct or 0) * 100),
                "market_value": float(a.market_value or 0),
            }
            for a in allocations
        ],
    }

