"""
CategorizationAgent — batch-categorizes transactions using llama3.1:8b.
This is invoked by the graph when the orchestrator routes to "categorization".
"""
from __future__ import annotations
import uuid
import logging

from agents.state import FinanceState
from normalization.transaction_cleaner import categorize_new_transactions
from langchain_core.messages import AIMessage

log = logging.getLogger(__name__)


async def categorization_node(state: FinanceState) -> dict:
    """LangGraph node — trigger batch categorization for the user's transactions."""
    user_id = state.get("user_id", "")
    if not user_id:
        msg = "No user_id provided."
        return {"messages": [AIMessage(content=msg)], "final_answer": msg, "next_agent": "END"}

    try:
        count = await categorize_new_transactions(uuid.UUID(user_id))
        answer = f"Categorized {count} new transactions."
    except Exception:
        log.exception("Categorization failed")
        answer = "Categorization failed. Please try again."

    return {
        "messages": [AIMessage(content=answer)],
        "categorization_result": {"categorized_count": count if "count" in dir() else 0},
        "final_answer": answer,
        "next_agent": "END",
    }
