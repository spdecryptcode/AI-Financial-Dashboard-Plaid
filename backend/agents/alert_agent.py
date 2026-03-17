"""
AlertAgent — detects anomalies and fires alerts using llama3.1:8b.
"""
from __future__ import annotations
import json
import uuid
import logging
import datetime

from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage, AIMessage

from agents.state import FinanceState
from agents.prompts import ALERT_SYSTEM
from agents.schemas import AlertResult
from tools.finance_tools import ALERT_TOOLS
from config import get_llm

log = logging.getLogger(__name__)
_base_llm = get_llm("8b", temperature=0.0)
_llm = _base_llm.bind_tools(ALERT_TOOLS)


async def alert_node(state: FinanceState) -> dict:
    """LangGraph node — detect anomalies and generate an alert if warranted."""
    user_id = state.get("user_id", "")
    last_human = next(
        (m.content for m in reversed(state["messages"]) if hasattr(m, "type") and m.type == "human"),
        "Check for any financial alerts.",
    )

    today = datetime.date.today()
    last_month_dt = today.replace(day=1) - datetime.timedelta(days=1)
    date_context = (
        f"Today's date: {today.isoformat()} ({today.strftime('%B %Y')}).\n"
        f"Last month: {last_month_dt.strftime('%B %Y')} "
        f"(year={last_month_dt.year}, month={last_month_dt.month})."
    )

    messages = [
        SystemMessage(content=ALERT_SYSTEM),
        HumanMessage(content=f"{date_context}\nuser_id={user_id}\n\n{last_human}"),
    ]

    for _ in range(2):
        response = await _llm.ainvoke(messages)
        messages.append(response)
        if not response.tool_calls:
            break
        for tc in response.tool_calls:
            tool_fn = next((t for t in ALERT_TOOLS if t.name == tc["name"]), None)
            if tool_fn:
                try:
                    result = await tool_fn.ainvoke(tc["args"])
                except Exception as e:
                    result = {"error": str(e)}
                messages.append(ToolMessage(content=str(result), tool_call_id=tc["id"]))

    final_content = getattr(response, "content", "")
    if not final_content.strip() and any(isinstance(m, ToolMessage) for m in messages):
        log.warning("alert_node: forcing synthesis call")
        forced = await _base_llm.ainvoke(
            messages + [HumanMessage(content=(
                "Based solely on the tool results above, produce the final JSON answer. "
                "Return ONLY a JSON object with keys: alert_type, severity, title, "
                "message, should_fire."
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
        alert_data = AlertResult.model_validate(json.loads(raw))
    except Exception:
        return {"messages": [AIMessage(content=final_content)], "alert_result": None, "final_answer": final_content, "next_agent": "END"}

    if alert_data.should_fire and user_id:
        await _persist_alert(user_id, alert_data)

    answer = (
        f"Alert: {alert_data.title} — {alert_data.message}"
        if alert_data.should_fire
        else "No alerts at this time."
    )
    return {
        "messages": [AIMessage(content=answer)],
        "alert_result": alert_data.model_dump(),
        "final_answer": answer,
        "next_agent": "END",
    }


async def _persist_alert(user_id: str, alert: AlertResult) -> None:
    try:
        from db.base import get_db_session
        from db.models import Alert
        async with get_db_session() as db:
            row = Alert(
                id=uuid.uuid4(),
                user_id=uuid.UUID(user_id),
                alert_type=alert.alert_type,
                severity=alert.severity,
                title=alert.title,
                description=alert.message,
                is_read=False,
            )
            db.add(row)
            await db.commit()
    except Exception:
        log.warning("Failed to persist alert", exc_info=True)
