"""
FinanceGraph — main LangGraph StateGraph with PostgresSaver checkpoint.

Usage:
    from graph.finance_graph import get_graph
    graph = get_graph()
    async for event in graph.astream_events({"messages": [...], "user_id": "..."}, ...):
        ...
"""
from __future__ import annotations
import os
import logging
from contextlib import AsyncExitStack

from langgraph.graph import StateGraph, END
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from agents.state import FinanceState
from agents.orchestrator import orchestrator_node
from agents.categorization_agent import categorization_node
from agents.insight_agent import insight_node
from agents.alert_agent import alert_node
from agents.retirement_agent import retirement_node

log = logging.getLogger(__name__)

_graph_instance = None
_checkpointer = None
_exit_stack = AsyncExitStack()


def _route(state: FinanceState) -> str:
    """Edge function — reads next_agent from state."""
    nxt = state.get("next_agent", "END")
    return nxt if nxt in ("categorization", "insight", "alert", "retirement") else END


def _build_graph(checkpointer=None):
    builder = StateGraph(FinanceState)

    builder.add_node("orchestrator", orchestrator_node)
    builder.add_node("categorization", categorization_node)
    builder.add_node("insight", insight_node)
    builder.add_node("alert", alert_node)
    builder.add_node("retirement", retirement_node)

    builder.set_entry_point("orchestrator")

    builder.add_conditional_edges(
        "orchestrator",
        _route,
        {
            "categorization": "categorization",
            "insight": "insight",
            "alert": "alert",
            "retirement": "retirement",
            END: END,
        },
    )

    # All specialist agents always end after one call
    for node in ("categorization", "insight", "alert", "retirement"):
        builder.add_edge(node, END)

    return builder.compile(
        checkpointer=checkpointer,
        interrupt_before=[],
    )


async def init_graph():
    """
    Initialize the graph with an AsyncPostgresSaver.
    Call once at FastAPI startup.
    """
    global _graph_instance, _checkpointer
    from config import get_settings
    settings = get_settings()

    try:
        conn_string = settings.database_url.replace("postgresql+asyncpg://", "postgresql://")
        _checkpointer = await _exit_stack.enter_async_context(
            AsyncPostgresSaver.from_conn_string(conn_string)
        )
        await _checkpointer.setup()
    except Exception:
        log.warning("PostgresSaver unavailable — running without checkpointing", exc_info=True)
        _checkpointer = None

    _graph_instance = _build_graph(_checkpointer)
    log.info("FinanceGraph initialized (checkpointer=%s)", type(_checkpointer).__name__)


def get_graph():
    """Return the compiled graph, building without checkpointer if not yet initialized."""
    if _graph_instance is None:
        return _build_graph(None)
    return _graph_instance


def get_checkpointer():
    """Return the current checkpointer instance (may be None if not initialized)."""
    return _checkpointer
