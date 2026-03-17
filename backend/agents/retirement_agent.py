"""
RetirementAgent — evaluates retirement readiness using qwen2.5:14b.
"""
from __future__ import annotations
import json
import uuid
import logging

from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage, AIMessage

from agents.state import FinanceState
from agents.prompts import RETIREMENT_SYSTEM
from agents.schemas import RetirementInsight
from tools.finance_tools import RETIREMENT_TOOLS
from config import get_llm

log = logging.getLogger(__name__)
_base_llm = get_llm("14b", temperature=0.0)
_llm = _base_llm.bind_tools(RETIREMENT_TOOLS)


async def retirement_node(state: FinanceState) -> dict:
    """LangGraph node — run retirement analysis."""
    user_id = state.get("user_id", "")
    last_human = next(
        (m.content for m in reversed(state["messages"]) if hasattr(m, "type") and m.type == "human"),
        "Evaluate my retirement readiness.",
    )

    import datetime as _dt
    today = _dt.date.today()
    date_context = f"Today's date: {today.isoformat()} ({today.strftime('%B %Y')})."

    messages = [
        SystemMessage(content=RETIREMENT_SYSTEM),
        HumanMessage(content=f"{date_context}\nuser_id={user_id}\n\n{last_human}"),
    ]

    for _ in range(3):
        response = await _llm.ainvoke(messages)
        messages.append(response)
        if not response.tool_calls:
            break
        for tc in response.tool_calls:
            tool_fn = next((t for t in RETIREMENT_TOOLS if t.name == tc["name"]), None)
            if tool_fn:
                try:
                    result = await tool_fn.ainvoke(tc["args"])
                except Exception as e:
                    result = {"error": str(e)}
                messages.append(ToolMessage(content=str(result), tool_call_id=tc["id"]))

    final_content = getattr(response, "content", "")
    if not final_content.strip() and any(isinstance(m, ToolMessage) for m in messages):
        log.warning("retirement_node: forcing synthesis call")
        forced = await _base_llm.ainvoke(
            messages + [HumanMessage(content=(
                "Based solely on the tool results above, produce the final JSON answer. "
                "Return ONLY a JSON object with keys: is_on_track, projected_value, "
                "corpus_needed, shortfall, recommendation."
            ))]
        )
        final_content = forced.content
    try:
        raw = final_content.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1].lstrip("json").strip()
        brace_end = raw.rfind("}")
        if brace_end != -1:
            raw = raw[: brace_end + 1]
        insight = RetirementInsight.model_validate(json.loads(raw))
        answer = (
            f"{'On track ✓' if insight.is_on_track else 'Not on track ✗'} — "
            f"Projected: ${insight.projected_value:,.0f}, "
            f"Needed: ${insight.corpus_needed:,.0f}. "
            f"{insight.recommendation}"
        )
        return {
            "messages": [AIMessage(content=answer)],
            "retirement_result": insight.model_dump(),
            "final_answer": answer,
            "next_agent": "END",
        }
    except Exception:
        return {
            "messages": [AIMessage(content=final_content)],
            "retirement_result": None,
            "final_answer": final_content,
            "next_agent": "END",
        }
