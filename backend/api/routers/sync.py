import uuid
import datetime
import logging

from fastapi import APIRouter, BackgroundTasks
from ingestion.plaid_sync import sync_all_connections
from ingestion.plaid_investments_sync import sync_investments
from normalization.transaction_cleaner import categorize_new_transactions, recategorize_low_confidence
from analytics.networth_engine import compute_networth_snapshot
from analytics.spending_engine import compute_monthly_spending, compute_category_trends
from analytics.alert_engine import run_alert_checks
from analytics.investment_engine import refresh_portfolio

log = logging.getLogger(__name__)
router = APIRouter(tags=["sync"])

_DEV_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


async def _full_sync_and_analytics():
    """Plaid sync → categorize → compute analytics for the last 3 months."""
    await sync_all_connections()

    try:
        count = await categorize_new_transactions(_DEV_USER_ID)
        log.info("Categorized %d transactions", count)
    except Exception as exc:
        log.warning("Categorization failed (non-fatal): %s", exc)

    try:
        recat = await recategorize_low_confidence(_DEV_USER_ID)
        log.info("Re-categorized %d low-confidence transactions", recat)
    except Exception as exc:
        log.warning("Re-categorization failed (non-fatal): %s", exc)

    try:
        await compute_networth_snapshot(_DEV_USER_ID)
    except Exception as exc:
        log.warning("Networth snapshot failed: %s", exc)

    today = datetime.date.today()
    for delta in range(3):
        month = today.month - delta
        year = today.year
        if month <= 0:
            month += 12
            year -= 1
        try:
            await compute_monthly_spending(_DEV_USER_ID, year, month)
            await compute_category_trends(_DEV_USER_ID, year, month)
        except Exception as exc:
            log.warning("Spending analytics failed for %d-%02d: %s", year, month, exc)

    try:
        await run_alert_checks(_DEV_USER_ID)
    except Exception as exc:
        log.warning("Alert checks failed (non-fatal): %s", exc)

    try:
        await sync_investments(_DEV_USER_ID)
        await refresh_portfolio(_DEV_USER_ID)
        log.info("Investment portfolio refreshed")
    except Exception as exc:
        log.warning("Investment sync/refresh failed (non-fatal): %s", exc)


@router.post("/sync")
async def trigger_full_sync(background_tasks: BackgroundTasks):
    """Trigger a full sync of all active Plaid connections in the background."""
    background_tasks.add_task(_full_sync_and_analytics)
    return {"status": "sync_started"}
