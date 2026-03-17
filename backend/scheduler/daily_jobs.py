"""
APScheduler daily pipeline.

Jobs:
  1. daily_sync   — 1 AM: sync all Plaid connections
  2. daily_enrich — 1:30 AM: categorize new transactions
  3. daily_analytics — 2 AM: refresh net worth, spending, portfolio, retirement

Uses synchronous wrappers around async functions (APScheduler is not asyncio-native).
All DB operations in jobs use asyncio.run() and the async engine.
"""
from __future__ import annotations
import asyncio
import logging
import uuid
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

log = logging.getLogger(__name__)

# Sentinel user until proper user management is in place
_DEV_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


def _run(coro):
    """Run an async coroutine from a synchronous APScheduler job."""
    asyncio.run(coro)


# ── Job definitions ────────────────────────────────────────────────────────────

def job_plaid_sync():
    log.info("[scheduler] Starting Plaid sync — %s", datetime.utcnow())
    try:
        from ingestion.plaid_sync import sync_all_connections
        _run(sync_all_connections())
        log.info("[scheduler] Plaid sync complete")
    except Exception:
        log.exception("[scheduler] Plaid sync failed")


def job_categorize():
    log.info("[scheduler] Starting categorization — %s", datetime.utcnow())
    try:
        from normalization.transaction_cleaner import categorize_new_transactions
        count = _run(categorize_new_transactions(_DEV_USER_ID))
        log.info("[scheduler] Categorized %s transactions", count)
    except Exception:
        log.exception("[scheduler] Categorization failed")


def job_refresh_analytics():
    log.info("[scheduler] Starting analytics refresh — %s", datetime.utcnow())
    try:
        from analytics.networth_engine import compute_networth_snapshot
        from analytics.investment_engine import refresh_portfolio
        from simulation.retirement_simulator import run_projection
        import datetime as dt

        _run(compute_networth_snapshot(_DEV_USER_ID))
        _run(refresh_portfolio(_DEV_USER_ID))
        _run(run_projection(_DEV_USER_ID))

        now = dt.date.today()
        from analytics.spending_engine import compute_category_trends
        _run(compute_category_trends(_DEV_USER_ID, now.year, now.month))

        log.info("[scheduler] Analytics refresh complete")
    except Exception:
        log.exception("[scheduler] Analytics refresh failed")


# ── Scheduler factory ──────────────────────────────────────────────────────────

def create_scheduler() -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone="UTC")

    scheduler.add_job(
        job_plaid_sync,
        CronTrigger(hour=1, minute=0),
        id="plaid_sync",
        name="Plaid daily sync",
        replace_existing=True,
        misfire_grace_time=600,
    )
    scheduler.add_job(
        job_categorize,
        CronTrigger(hour=1, minute=30),
        id="categorize",
        name="Transaction categorization",
        replace_existing=True,
        misfire_grace_time=600,
    )
    scheduler.add_job(
        job_refresh_analytics,
        CronTrigger(hour=2, minute=0),
        id="refresh_analytics",
        name="Analytics refresh",
        replace_existing=True,
        misfire_grace_time=600,
    )

    return scheduler


def start_scheduler() -> BackgroundScheduler:
    """Create, start, and return the scheduler. Call from FastAPI lifespan."""
    scheduler = create_scheduler()
    scheduler.start()
    log.info("APScheduler started with %d jobs", len(scheduler.get_jobs()))
    return scheduler
