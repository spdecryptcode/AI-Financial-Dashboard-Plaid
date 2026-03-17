"""
OrchestratorAgent — routes user queries to the correct specialist.
Uses qwen2.5:32b for strong reasoning quality on server GPU.
"""
from __future__ import annotations
import json
import logging

from langchain_core.messages import SystemMessage, HumanMessage

from agents.state import FinanceState
from agents.prompts import ORCHESTRATOR_SYSTEM
from agents.schemas import OrchestratorDecision
from config import get_llm

log = logging.getLogger(__name__)
_llm = get_llm("14b", temperature=0.0)

_VALID_AGENTS = {"categorization", "insight", "alert", "retirement", "END"}


# Keywords that unambiguously indicate an insight question — skip LLM for these.
_INSIGHT_TRIGGERS = (
    "how much", "how many", "total", "spent", "spending", "spend",
    "cost", "paid", "balance", "net worth", "savings", "save",
    "income", "invest", "portfolio", "account", "transaction",
    "category", "categories", "groceries", "dining", "food", "movies",
    "entertainment", "transport", "shopping", "travel", "utilities",
    "healthcare", "subscriptions", "merchant", "compare", "average",
    "budget", "monthly", "annual", "yearly", "last month", "this month",
    "last year", "this year", "january", "february", "march", "april",
    "may", "june", "july", "august", "september", "october", "november",
    "december", "2024", "2025", "2026",
)
_RETIREMENT_TRIGGERS = ("retirement", "retire", "pension", "401k", "ira")
_ALERT_TRIGGERS = ("alert", "anomaly", "unusual", "suspicious", "large transaction")
_CATEGORIZE_TRIGGERS = ("categorize my", "re-classify", "reclassify", "run categorization")


def _keyword_route(text: str) -> str | None:
    """Fast keyword pre-routing — avoids LLM call for obvious cases."""
    t = text.lower()
    if any(kw in t for kw in _CATEGORIZE_TRIGGERS):
        return "categorization"
    if any(kw in t for kw in _RETIREMENT_TRIGGERS):
        return "retirement"
    if any(kw in t for kw in _ALERT_TRIGGERS):
        return "alert"
    if any(kw in t for kw in _INSIGHT_TRIGGERS):
        return "insight"
    return None


async def orchestrator_node(state: FinanceState) -> dict:
    """LangGraph node — decide which specialist to invoke next."""
    last_human = next(
        (m.content for m in reversed(state["messages"]) if hasattr(m, "type") and m.type == "human"),
        "",
    )

    # Fast-path: match keywords before calling LLM
    quick = _keyword_route(last_human)
    if quick:
        log.debug("Orchestrator keyword-routed to %s", quick)
        return {"next_agent": quick}

    # Fallback to LLM for edge cases
    response = await _llm.ainvoke([
        SystemMessage(content=ORCHESTRATOR_SYSTEM),
        HumanMessage(content=last_human),
    ])

    try:
        raw = response.content.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1].lstrip("json").strip()
        brace_end = raw.rfind("}")
        if brace_end != -1:
            raw = raw[: brace_end + 1]
        decision = OrchestratorDecision.model_validate(json.loads(raw))
        next_agent = decision.next_agent if decision.next_agent in _VALID_AGENTS else "END"
    except Exception:
        log.warning("Orchestrator parse error; defaulting to insight", exc_info=True)
        next_agent = "insight"

    return {"next_agent": next_agent}
