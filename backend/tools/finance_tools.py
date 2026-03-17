"""
LangGraph tool definitions — each tool wraps an analytics function.
Tools are registered on the relevant agents via bind_tools().
"""
from __future__ import annotations
import uuid
import asyncio
import datetime
from langchain_core.tools import tool


@tool
async def get_spending_summary(user_id: str, year: int, month: int) -> dict:
    """Retrieve monthly spending totals and by-category breakdown."""
    from analytics.spending_engine import compute_monthly_spending
    return await compute_monthly_spending(uuid.UUID(user_id), year, month)


@tool
async def get_category_trends(user_id: str, year: int, month: int) -> list:
    """Retrieve month-over-month category spending trends."""
    from analytics.spending_engine import compute_category_trends
    return await compute_category_trends(uuid.UUID(user_id), year, month)


@tool
async def get_net_worth(user_id: str) -> dict:
    """Retrieve the current net-worth snapshot (assets, liabilities, cash, investments)."""
    from analytics.networth_engine import compute_networth_snapshot
    return await compute_networth_snapshot(uuid.UUID(user_id))


@tool
async def get_net_worth_history(user_id: str, limit: int = 30) -> list:
    """Retrieve historical net-worth data points."""
    from analytics.networth_engine import get_networth_history
    return await get_networth_history(uuid.UUID(user_id), limit)


@tool
async def get_portfolio(user_id: str) -> dict:
    """Retrieve portfolio positions and allocation breakdown."""
    from analytics.investment_engine import get_portfolio_summary
    return await get_portfolio_summary(uuid.UUID(user_id))


@tool
async def get_annual_spending_summary(user_id: str, year: int) -> dict:
    """Retrieve total spending for all 12 months of a given year, with monthly breakdown
    and annual by-category totals. Use for queries like 'how much did I spend in 2025?',
    'show my annual spending', 'compare 2024 vs 2025', or any full-year question."""
    from analytics.spending_engine import get_annual_spending as _fn
    return await _fn(uuid.UUID(user_id), year)


@tool
async def get_spending_by_account(user_id: str, start_date: str, end_date: str) -> list:
    """Retrieve spending broken down per individual bank/credit account for a date range.
    Use for queries about which account had most spending, per-account analysis, or
    when the user asks about spending 'across accounts'.
    start_date and end_date must be ISO format strings (YYYY-MM-DD), both inclusive."""
    from analytics.spending_engine import get_spending_by_account as _fn
    import datetime
    return await _fn(
        uuid.UUID(user_id),
        datetime.date.fromisoformat(start_date),
        datetime.date.fromisoformat(end_date),
    )


@tool
async def get_spending_by_date_range(user_id: str, start_date: str, end_date: str) -> dict:
    """Retrieve spending totals and by-category breakdown for an arbitrary date range.
    Use this tool for queries involving specific periods like 'last week', 'last 7 days',
    'this week', 'last 30 days', 'yesterday', or any custom date range.
    start_date and end_date must be ISO format strings (YYYY-MM-DD), both inclusive."""
    from analytics.spending_engine import get_spending_by_date_range as _fn
    import datetime
    return await _fn(
        uuid.UUID(user_id),
        datetime.date.fromisoformat(start_date),
        datetime.date.fromisoformat(end_date),
    )


@tool
async def get_retirement_projection(user_id: str) -> dict:
    """Run a full retirement projection with Monte Carlo simulation."""
    from simulation.retirement_simulator import run_projection
    return await run_projection(uuid.UUID(user_id))


@tool
async def run_retirement_scenario(
    user_id: str,
    name: str,
    monthly_contribution_delta: float = 0.0,
    retirement_age_delta: int = 0,
    expected_return_override: float | None = None,
) -> dict:
    """Run a what-if retirement scenario."""
    from simulation.retirement_simulator import run_scenario
    return await run_scenario(
        uuid.UUID(user_id),
        name=name,
        monthly_contribution_delta=monthly_contribution_delta,
        retirement_age_delta=retirement_age_delta,
        expected_return_override=expected_return_override,
    )


# Tool collections per agent role
INSIGHT_TOOLS = [
    get_spending_summary,
    get_annual_spending_summary,
    get_spending_by_date_range,
    get_spending_by_account,
    get_category_trends,
    get_net_worth,
    get_portfolio,
]
RETIREMENT_TOOLS = [get_retirement_projection, run_retirement_scenario, get_portfolio]
ALERT_TOOLS = [get_spending_summary, get_spending_by_date_range, get_net_worth, get_portfolio]
