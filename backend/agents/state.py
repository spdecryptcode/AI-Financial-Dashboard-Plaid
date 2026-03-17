"""
LangGraph state definition for the financial agent graph.
"""
from __future__ import annotations
from typing import Annotated, Any, Optional
import operator
from langgraph.graph import MessagesState


class FinanceState(MessagesState):
    """
    Extends MessagesState with financial context passed between agents.
    `messages` is inherited from MessagesState (list, auto-merged).
    """
    user_id: str = ""
    thread_id: str = ""

    # Routing control
    next_agent: str = "orchestrator"

    # Structured outputs (set by each specialist agent)
    categorization_result: Optional[dict] = None
    insight_result: Optional[dict] = None
    alert_result: Optional[dict] = None
    retirement_result: Optional[dict] = None

    # Tool call artifacts (used by tools layer)
    tool_output: Optional[Any] = None

    # Hallucination audit flag
    is_verified: bool = False

    # Final answer to stream back to the user
    final_answer: str = ""
