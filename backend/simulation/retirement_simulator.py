"""
Retirement simulator — deterministic projection + Monte Carlo fan chart.

Exports:
    run_projection(user_id)        — async, writes RetirementProjection + MonteCarloResult rows
    run_scenario(user_id, params)  — async, writes ScenarioResult row, returns summary
"""
import uuid
import datetime
import numpy as np
from typing import Optional

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from db.base import get_db_session
from db.models import (
    UserProfile,
    RetirementProjection,
    MonteCarloResult,
    ScenarioResult,
)
from analytics.investment_engine import get_portfolio_summary

_N_SIMULATIONS = 5_000
_INFLATION_RATE = 0.03
_DEFAULT_RETURN_MEAN = 0.07   # 7% nominal
_DEFAULT_RETURN_STD = 0.14    # 14% annual vol (diversified portfolio)
_WITHDRAWAL_RATE = 0.04       # 4% safe withdrawal rate


async def run_projection(user_id: uuid.UUID) -> dict:
    """
    Compute baseline retirement projection and Monte Carlo fan chart.
    Persists rows and returns a summary dict.
    """
    async with get_db_session() as db:
        result = await db.execute(
            select(UserProfile).where(UserProfile.id == user_id)
        )
        profile = result.scalar_one_or_none()

    portfolio = await get_portfolio_summary(user_id)
    current_value = portfolio.get("total_value", 0.0)

    current_age = 35
    retirement_age = 65
    monthly_contribution = 1000.0
    expected_return = _DEFAULT_RETURN_MEAN

    if profile:
        retirement_age = profile.retirement_age_target or 65
        monthly_contribution = float(profile.monthly_income or 5000) * 0.15

    years = max(1, retirement_age - current_age)

    projected = _fv(current_value, monthly_contribution, expected_return, years)
    monthly_income_needed = float(profile.monthly_income or 5000) * 0.80 if profile else 4000.0
    corpus_needed = (monthly_income_needed * 12) / _WITHDRAWAL_RATE
    is_on_track = projected >= corpus_needed
    shortfall = max(0.0, corpus_needed - projected)

    fan_data = _monte_carlo(current_value, monthly_contribution, expected_return, years)

    async with get_db_session() as db:
        proj_id = uuid.uuid4()
        proj_stmt = pg_insert(RetirementProjection).values(
            id=proj_id,
            user_id=user_id,
            current_age=current_age,
            retirement_age=retirement_age,
            current_portfolio_value=current_value,
            monthly_contribution=monthly_contribution,
            monthly_income_in_retirement=monthly_income_needed,
            expected_return_rate=expected_return,
            inflation_rate=_INFLATION_RATE,
            projected_at_retirement=projected,
            years_until_retirement=years,
            is_on_track=is_on_track,
            shortfall=shortfall,
        ).on_conflict_do_nothing()
        await db.execute(proj_stmt)

        # Insert one MonteCarloResult row per year
        for year_label, p in fan_data.items():
            mc_stmt = pg_insert(MonteCarloResult).values(
                id=uuid.uuid4(),
                projection_id=proj_id,
                year=year_label,
                p10=p[10],
                p25=p[25],
                p50=p[50],
                p75=p[75],
                p90=p[90],
            ).on_conflict_do_nothing()
            await db.execute(mc_stmt)

        await db.commit()

    last_year = max(fan_data.keys())
    final_p = fan_data[last_year]
    return {
        "current_age": current_age,
        "retirement_age": retirement_age,
        "current_portfolio_value": current_value,
        "projected_at_retirement": projected,
        "corpus_needed": corpus_needed,
        "is_on_track": is_on_track,
        "shortfall": shortfall,
        "monte_carlo": [
            {"year": yr, **p} for yr, p in fan_data.items()
        ],
    }


async def run_scenario(
    user_id: uuid.UUID,
    name: str,
    monthly_contribution_delta: float = 0.0,
    retirement_age_delta: int = 0,
    expected_return_override: Optional[float] = None,
) -> dict:
    """Run a what-if scenario and persist ScenarioResult."""
    portfolio = await get_portfolio_summary(user_id)
    current_value = portfolio.get("total_value", 0.0)

    base_contribution = 1000.0
    base_years = 30
    base_return = _DEFAULT_RETURN_MEAN

    monthly_contribution = base_contribution + monthly_contribution_delta
    years = max(1, base_years + retirement_age_delta)
    expected_return = expected_return_override if expected_return_override is not None else base_return

    fan_data = _monte_carlo(current_value, monthly_contribution, expected_return, years)
    last_year = max(fan_data.keys())
    p = fan_data[last_year]

    async with get_db_session() as db:
        row_id = uuid.uuid4()
        stmt = pg_insert(ScenarioResult).values(
            id=row_id,
            user_id=user_id,
            name=name,
            monthly_contribution_delta=monthly_contribution_delta,
            retirement_age_delta=retirement_age_delta,
            expected_return_override=expected_return_override,
            median_outcome=p[50],
            p10_outcome=p[10],
            p90_outcome=p[90],
        ).on_conflict_do_nothing()
        await db.execute(stmt)
        await db.commit()

    return {
        "id": str(row_id),
        "name": name,
        "monthly_contribution_delta": monthly_contribution_delta,
        "retirement_age_delta": retirement_age_delta,
        "expected_return_override": expected_return_override,
        "median_outcome": p[50],
        "p10_outcome": p[10],
        "p90_outcome": p[90],
    }


# ─── helpers ───────────────────────────────────────────────────────────────────

def _fv(pv: float, monthly_pmt: float, annual_rate: float, years: int) -> float:
    """Future value: compound lump sum + annuity."""
    monthly_r = (1 + annual_rate) ** (1 / 12) - 1
    months = years * 12
    fv_pv = pv * (1 + annual_rate) ** years
    fv_pmt = monthly_pmt * (((1 + monthly_r) ** months - 1) / monthly_r)
    return fv_pv + fv_pmt


def _monte_carlo(
    pv: float,
    monthly_pmt: float,
    mean_return: float,
    years: int,
) -> dict[int, dict]:
    """
    Run Monte Carlo simulation; return {calendar_year: {10, 25, 50, 75, 90}} percentile dict.
    """
    rng = np.random.default_rng(seed=42)
    annual_returns = rng.normal(mean_return, _DEFAULT_RETURN_STD, (_N_SIMULATIONS, years))

    portfolios = np.full(_N_SIMULATIONS, pv)
    fan: dict[int, dict] = {}
    base_year = datetime.date.today().year

    for yr_idx in range(years):
        r = annual_returns[:, yr_idx]
        portfolios = portfolios * (1 + r) + monthly_pmt * 12
        year_label = base_year + yr_idx + 1
        fan[year_label] = {
            10: float(np.percentile(portfolios, 10)),
            25: float(np.percentile(portfolios, 25)),
            50: float(np.percentile(portfolios, 50)),
            75: float(np.percentile(portfolios, 75)),
            90: float(np.percentile(portfolios, 90)),
        }

    return fan

