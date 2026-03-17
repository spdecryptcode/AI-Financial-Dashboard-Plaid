"""
Transaction categorization using the LLM (llama3.1:8b).

Reads un-categorized Transaction rows, calls the CategorizationAgent LLM in
batches, writes TransactionClean rows, and flags likely subscriptions.

Exports:
    categorize_new_transactions(user_id) — async, call after each Plaid sync
"""
import uuid
import json
import logging

from sqlalchemy import select, update

from db.base import get_db_session
from db.models import Transaction, TransactionClean, Account
from config import get_llm

log = logging.getLogger(__name__)

_CATEGORIES = [
    "groceries", "dining", "transport", "subscriptions", "utilities",
    "healthcare", "entertainment", "shopping", "travel", "income",
    "transfer", "other",
]

_BATCH_SIZE = 20  # transactions per LLM call

_BATCH_SYSTEM_PROMPT = (
    "You are a financial transaction categorizer. "
    "You will receive a JSON array of transactions. "
    "Return a JSON array with EXACTLY the same number of objects in the same order. "
    "Each object must have these keys: "
    '"category" (MUST be one of: ' + ", ".join(_CATEGORIES) + '; do NOT invent new categories), '
    '"subcategory" (short string or null — only well-known subcategories, null if unsure), '
    '"normalized_merchant" (clean business name as commonly known — do not guess if unclear), '
    '"is_subscription" (true only for monthly/recurring services like Netflix, Spotify, AWS), '
    '"is_transfer" (true only for bank transfers, credit card payments, ACH), '
    '"is_income" (true only for salary, direct deposit, dividends — NOT for refunds), '
    '"confidence" (float 0-1: use <0.5 when merchant is ambiguous, never use 1.0 unless obvious). '
    "Return ONLY the JSON array. No markdown, no explanation, no extra text."
)


async def categorize_new_transactions(user_id: uuid.UUID) -> int:
    """
    Categorize all Transaction rows for user_id that lack a TransactionClean row.
    Returns the number of newly categorized transactions.
    """
    async with get_db_session() as db:
        result = await db.execute(
            select(Transaction)
            .join(Account, Transaction.account_id == Account.id)
            .outerjoin(TransactionClean, Transaction.id == TransactionClean.transaction_id)
            .where(Account.user_id == user_id)
            .where(TransactionClean.id == None)  # noqa: E711
            .order_by(Transaction.date.desc())
            .limit(500)
        )
        txns = result.scalars().all()

    if not txns:
        return 0

    llm = get_llm("8b", temperature=0.0)
    total = 0

    for i in range(0, len(txns), _BATCH_SIZE):
        batch = txns[i : i + _BATCH_SIZE]
        categorized = await _categorize_batch(llm, batch)
        async with get_db_session() as db:
            for txn, data in zip(batch, categorized):
                clean = TransactionClean(
                    id=uuid.uuid4(),
                    transaction_id=txn.id,
                    ai_category=data.get("category", "other"),
                    ai_subcategory=data.get("subcategory"),
                    normalized_merchant=data.get("normalized_merchant"),
                    is_subscription=data.get("is_subscription", False),
                    is_transfer=data.get("is_transfer", False),
                    is_income=data.get("is_income", False),
                    confidence=data.get("confidence", 0.5),
                )
                db.add(clean)
            await db.commit()
        total += len(batch)
        log.info("Categorized %d/%d transactions for user %s", total, len(txns), user_id)

    return total


async def recategorize_low_confidence(user_id: uuid.UUID, confidence_threshold: float = 0.45) -> int:
    """
    Re-run LLM categorization on TransactionClean rows that are:
      - ai_category = 'other'  AND  confidence < confidence_threshold
    This catches transactions that were categorized poorly on the first pass.
    Returns the number of rows updated.
    """
    async with get_db_session() as db:
        result = await db.execute(
            select(Transaction, TransactionClean)
            .join(Account, Transaction.account_id == Account.id)
            .join(TransactionClean, Transaction.id == TransactionClean.transaction_id)
            .where(Account.user_id == user_id)
            .where(TransactionClean.ai_category == "other")
            .where(TransactionClean.confidence < confidence_threshold)
            .order_by(Transaction.date.desc())
            .limit(500)
        )
        rows = result.all()

    if not rows:
        return 0

    txns = [r[0] for r in rows]
    clean_rows = [r[1] for r in rows]
    llm = get_llm("8b", temperature=0.0)
    total = 0

    for i in range(0, len(txns), _BATCH_SIZE):
        batch_txns = txns[i : i + _BATCH_SIZE]
        batch_clean = clean_rows[i : i + _BATCH_SIZE]
        categorized = await _categorize_batch(llm, batch_txns)
        async with get_db_session() as db:
            for clean, data in zip(batch_clean, categorized):
                await db.execute(
                    update(TransactionClean)
                    .where(TransactionClean.id == clean.id)
                    .values(
                        ai_category=data.get("category", "other"),
                        ai_subcategory=data.get("subcategory"),
                        normalized_merchant=data.get("normalized_merchant"),
                        is_subscription=data.get("is_subscription", False),
                        is_transfer=data.get("is_transfer", False),
                        is_income=data.get("is_income", False),
                        confidence=data.get("confidence", 0.5),
                    )
                )
            await db.commit()
        total += len(batch_txns)
        log.info("Re-categorized %d/%d low-confidence transactions for user %s", total, len(txns), user_id)

    return total


def _default_result(txn) -> dict:
    return {
        "category": "other",
        "subcategory": None,
        "normalized_merchant": txn.merchant_name,
        "is_subscription": False,
        "is_transfer": False,
        "is_income": False,
        "confidence": 0.3,
    }


async def _categorize_batch(llm, txns: list) -> list[dict]:
    """Call LLM once for an entire batch of transactions."""
    from langchain_core.messages import HumanMessage, SystemMessage

    batch_input = [
        {
            "id": str(txn.id),
            "description": txn.description,
            "merchant": txn.merchant_name or "",
            "amount": float(txn.amount),
            "date": str(txn.date),
        }
        for txn in txns
    ]

    try:
        response = await llm.ainvoke([
            SystemMessage(content=_BATCH_SYSTEM_PROMPT),
            HumanMessage(content=json.dumps(batch_input)),
        ])
        raw = response.content.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()
        results = json.loads(raw)
        if isinstance(results, list) and len(results) == len(txns):
            return results
        log.warning("LLM returned %d results for %d transactions", len(results), len(txns))
    except Exception:
        log.warning("Batch LLM categorization failed, using defaults", exc_info=True)

    return [_default_result(txn) for txn in txns]
