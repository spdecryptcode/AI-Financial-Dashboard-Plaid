"""
InsightAgent — generates grounded financial insights using qwen2.5:14b.
Binds INSIGHT_TOOLS and validates output against ground truth.
"""
from __future__ import annotations
import json
import uuid
import logging
import datetime

from langchain_core.messages import SystemMessage, HumanMessage, AIMessage, ToolMessage

from agents.state import FinanceState
from agents.prompts import INSIGHT_SYSTEM
from agents.schemas import InsightResult
from agents.validators import validate_insight
from tools.finance_tools import INSIGHT_TOOLS
from config import get_llm

log = logging.getLogger(__name__)
_base_llm = get_llm("14b", temperature=0.2)
_llm = _base_llm.bind_tools(INSIGHT_TOOLS)


async def insight_node(state: FinanceState) -> dict:
    """LangGraph node — generate a verified financial insight."""
    user_id = state.get("user_id", "")
    last_human = next(
        (m.content for m in reversed(state["messages"]) if hasattr(m, "type") and m.type == "human"),
        "Provide a financial insight.",
    )

    today = datetime.date.today()
    last_month = (today.replace(day=1) - datetime.timedelta(days=1))
    # Week boundaries: Monday-Sunday
    last_week_end = today - datetime.timedelta(days=today.weekday() + 1)   # last Sunday
    last_week_start = last_week_end - datetime.timedelta(days=6)            # last Monday
    this_week_start = today - datetime.timedelta(days=today.weekday())      # this Monday
    date_context = (
        f"Today's date: {today.isoformat()} ({today.strftime('%B %Y')}).\n"
        f"Last month: {last_month.strftime('%B %Y')} (year={last_month.year}, month={last_month.month}).\n"
        f"This month: {today.strftime('%B %Y')} (year={today.year}, month={today.month}).\n"
        f"Last week: {last_week_start.isoformat()} to {last_week_end.isoformat()}.\n"
        f"This week: {this_week_start.isoformat()} to {today.isoformat()}.\n"
        f"Last 7 days: {(today - datetime.timedelta(days=7)).isoformat()} to {today.isoformat()}."
    )

    messages = [
        SystemMessage(content=INSIGHT_SYSTEM),
        HumanMessage(content=f"{date_context}\nuser_id={user_id}\n\n{last_human}"),
    ]

    # Collect tool results for explicit synthesis and ground-truth validation
    collected_results: list[dict] = []

    # Allow up to 3 tool-call/result rounds (reduced from 5 — keep latency low)
    for _ in range(3):
        response = await _llm.ainvoke(messages)
        messages.append(response)

        if not response.tool_calls:
            break

        # Execute tool calls
        for tc in response.tool_calls:
            tool_fn = next((t for t in INSIGHT_TOOLS if t.name == tc["name"]), None)
            if tool_fn:
                try:
                    result = await tool_fn.ainvoke(tc["args"])
                    collected_results.append({"name": tc["name"], "args": tc["args"], "result": result})
                except Exception as e:
                    result = {"error": str(e)}
                messages.append(ToolMessage(content=str(result), tool_call_id=tc["id"]))

    # Always guide the final synthesis with an explicit fact sheet when we have tool results.
    # This prevents the model from citing wrong values (e.g. total_amount instead of by_category).
    final_content = response.content if hasattr(response, "content") else ""
    if collected_results:
        fact_sheet = _build_fact_sheet(collected_results)
        category_hint = _build_category_hint(last_human, collected_results)
        synthesis_prompt = (
            f"VERIFIED DATA FROM TOOLS:\n{fact_sheet}\n"
        )
        if category_hint:
            synthesis_prompt += f"\nIMPORTANT — the user asked about a specific category. Relevant values:\n{category_hint}\n"
        synthesis_prompt += (
            "\nUsing ONLY the exact figures listed above (NEVER invent, estimate, or recall "
            "numbers from memory), answer the user's original question.\n"
            "Write in second person — address the user as 'you', never as 'the user'.\n"
            "If the verified data above contains a 'GRAND TOTAL' line, your FIRST sentence must "
            "state that grand total (e.g. 'In total, you spent $X on movies across 2024–2026.'). "
            "Follow with the per-year breakdown in one sentence.\n"
            "Return ONLY a JSON object with keys: insight_type, title, body, "
            "referenced_figures (every cited metric → its exact value from above), is_verified=true."
        )
        forced = await _base_llm.ainvoke(
            messages + [HumanMessage(content=synthesis_prompt)]
        )
        final_content = forced.content
        if not final_content.strip():
            log.warning("insight_node: guided synthesis returned empty content")

    try:
        raw = final_content.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1].lstrip("json").strip()
        # Strip any trailing text after the closing brace (LLMs sometimes add a "Note:" footer)
        brace_end = raw.rfind("}")
        if brace_end != -1:
            raw = raw[: brace_end + 1]
        insight_data = json.loads(raw)
    except Exception:
        insight_data = {
            "insight_type": "general",
            "title": "Financial Summary",
            "body": final_content or "No insight generated.",
            "referenced_figures": {},
            "is_verified": False,
        }

    # Ground-truth check — combine DB-fetched truth with actual tool call results
    ground_truth = await _build_ground_truth(user_id, last_human)
    ground_truth.update(_extract_gt_from_tool_results(collected_results))
    insight_data = validate_insight(insight_data, ground_truth)

    # Persist to DB
    await _persist_insight(user_id, insight_data)

    answer = insight_data.get("body", "")
    return {
        "messages": [AIMessage(content=answer)],
        "insight_result": insight_data,
        "final_answer": answer,
        "is_verified": insight_data.get("is_verified", False),
        "next_agent": "END",
    }


_MONTH_NAME_MAP: dict[str, int] = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "october": 10, "oct": 10,
    "november": 11, "nov": 11, "december": 12, "dec": 12,
}


def _extract_year_months(text: str) -> list[tuple[int, int]]:
    """Find (year, month) pairs explicitly mentioned in a query."""
    text_lower = text.lower()
    pairs: set[tuple[int, int]] = set()
    for mname, mnum in _MONTH_NAME_MAP.items():
        if mname in text_lower:
            for yr in range(2023, 2028):
                if str(yr) in text_lower:
                    pairs.add((yr, mnum))
    return list(pairs)


def _build_fact_sheet(tool_results: list[dict]) -> str:
    """Render collected tool results as an unambiguous flat fact list."""
    lines: list[str] = []
    for tr in tool_results:
        r = tr.get("result", {})
        n = tr["name"]
        a = tr.get("args", {})
        if not isinstance(r, (dict, list)) or (isinstance(r, dict) and "error" in r):
            continue
        if isinstance(r, dict):
            yr = r.get("year") or a.get("year", "")
            mo = r.get("month") or a.get("month", "")
            period = f"{yr}/{str(mo).zfill(2)}" if mo else str(yr)
            total = r.get("total_amount")
            if total is not None:
                lines.append(f"  [{n} {period}] total_spending = {total}")
            for cat, amt in (r.get("by_category") or {}).items():
                lines.append(f"  [{n} {period}] {cat} = {amt}")
            for key in ("net_worth", "total_assets", "total_liabilities", "cash", "investments"):
                if key in r:
                    lines.append(f"  [{n}] {key} = {r[key]}")
            # annual months breakdown
            for mentry in r.get("months") or []:
                if isinstance(mentry, dict):
                    my = mentry.get("month_name", mentry.get("month", ""))
                    mt = mentry.get("total_amount")
                    if mt is not None:
                        lines.append(f"  [{n} {yr}/{my}] total_spending = {mt}")
        elif isinstance(r, list):
            for item in r:
                if isinstance(item, dict):
                    acct = item.get("account_name", "")
                    for k, v in item.items():
                        if isinstance(v, (int, float)):
                            lines.append(f"  [{n} {acct}] {k} = {v}")
    return "\n".join(lines) if lines else "  (no numeric data from tools)"


# Maps query keywords → the exact by_category key to look up
_CATEGORY_KEYWORD_MAP = {
    "movies": "entertainment",
    "cinema": "entertainment",
    "streaming": "entertainment",
    "films": "entertainment",
    "film": "entertainment",
    "entertainment": "entertainment",
    "food": None,  # special: dining + groceries
    "eating": None,
    "dining": "dining",
    "restaurant": "dining",
    "groceries": "groceries",
    "grocery": "groceries",
    "transport": "transportation",
    "transportation": "transportation",
    "uber": "transportation",
    "travel": "travel",
    "shopping": "shopping",
    "utilities": "utilities",
    "healthcare": "healthcare",
    "health": "healthcare",
    "subscriptions": "subscriptions",
    "education": "education",
}


def _build_category_hint(query: str, tool_results: list[dict]) -> str:
    """If the query is about a specific spending category, extract the relevant
    category values from tool results and return them as a concise hint string."""
    q = query.lower()
    target_cat: str | None = None
    is_food = False
    for kw, cat in _CATEGORY_KEYWORD_MAP.items():
        if kw in q:
            if cat is None:
                is_food = True
            else:
                target_cat = cat
            break

    if not target_cat and not is_food:
        return ""

    lines: list[str] = []
    for tr in tool_results:
        r = tr.get("result", {})
        a = tr.get("args", {})
        if not isinstance(r, dict) or "error" in r:
            continue
        yr = r.get("year") or a.get("year", "")
        mo = r.get("month") or a.get("month", "")
        period = f"{yr}/{str(mo).zfill(2)}" if mo else str(yr)
        by_cat = r.get("by_category") or {}
        if is_food:
            val = (by_cat.get("dining") or 0) + (by_cat.get("groceries") or 0)
            lines.append(f"  food (dining+groceries) for {period} = {val:.2f}")
        elif target_cat and target_cat in by_cat:
            lines.append(f"  {target_cat} for {period} = {by_cat[target_cat]:.2f}")
        elif target_cat:
            lines.append(f"  {target_cat} for {period} = 0.00 (no transactions)")

    # If multiple periods AND the query contains "total", prepend the computed grand total
    is_total_query = "total" in query.lower()
    if is_total_query and len(lines) > 1:
        # sum up all the numeric values from lines
        grand = 0.0
        for l in lines:
            try:
                grand += float(l.split("=")[-1].strip().split()[0])
            except (ValueError, IndexError):
                pass
        cat_label = "food" if is_food else (target_cat or "category")
        lines.insert(0, f"  GRAND TOTAL ({cat_label} across all listed periods) = {grand:.2f}")

    return "\n".join(lines)


def _extract_gt_from_tool_results(tool_results: list[dict]) -> dict:
    """Build a flat ground-truth dict from collected tool call results."""
    gt: dict = {}
    for tr in tool_results:
        r = tr.get("result", {})
        a = tr.get("args", {})
        if not isinstance(r, dict) or "error" in r:
            continue
        yr = r.get("year") or a.get("year", "")
        mo = r.get("month") or a.get("month", "")
        if yr and mo:
            prefix = f"y{yr}m{str(mo).zfill(2)}"
            if r.get("total_amount") is not None:
                gt[f"{prefix}_total"] = r["total_amount"]
            for cat, amt in (r.get("by_category") or {}).items():
                gt[f"{prefix}_{cat}"] = amt
            # food aliases
            dining = (r.get("by_category") or {}).get("dining", 0)
            groceries = (r.get("by_category") or {}).get("groceries", 0)
            gt[f"{prefix}_food"] = dining + groceries
        elif yr:
            # Annual summary (no month) — add annual total and per-category annual totals
            prefix = f"y{yr}"
            if r.get("total_amount") is not None:
                gt[f"{prefix}_total"] = r["total_amount"]
            for cat, amt in (r.get("by_category") or {}).items():
                gt[f"{prefix}_{cat}"] = amt
            dining = (r.get("by_category") or {}).get("dining", 0)
            groceries = (r.get("by_category") or {}).get("groceries", 0)
            gt[f"{prefix}_food"] = dining + groceries
        # net worth keys
        for key in ("net_worth", "total_assets", "total_liabilities"):
            if key in r:
                gt[key] = r[key]
    return gt


async def _build_ground_truth(user_id: str, query: str = "") -> dict:
    """Fetch key metrics to cross-check against LLM output."""
    if not user_id:
        return {}
    try:
        from analytics.networth_engine import compute_networth_snapshot
        from analytics.spending_engine import compute_monthly_spending
        nw = await compute_networth_snapshot(uuid.UUID(user_id))
        now = datetime.date.today()
        last_month_dt = (now.replace(day=1) - datetime.timedelta(days=1))

        this_spending = await compute_monthly_spending(uuid.UUID(user_id), now.year, now.month)
        last_spending = await compute_monthly_spending(
            uuid.UUID(user_id), last_month_dt.year, last_month_dt.month
        )

        gt: dict = {
            "net_worth": nw.get("net_worth", 0),
            "total_assets": nw.get("total_assets", 0),
            "total_liabilities": nw.get("total_liabilities", 0),
            "cash": nw.get("cash", 0),
            "investments": nw.get("investments", 0),
            "monthly_spending": this_spending.get("total_amount", 0),
            "last_month_spending": last_spending.get("total_amount", 0),
        }
        # Add per-category amounts for both months so cited figures can be verified
        for cat, amt in (this_spending.get("by_category") or {}).items():
            gt[f"{cat}_spending"] = amt
        for cat, amt in (last_spending.get("by_category") or {}).items():
            gt[f"last_month_{cat}_spending"] = amt

        # Also fetch data for any year/month explicitly mentioned in the query
        for year, month in _extract_year_months(query):
            try:
                s = await compute_monthly_spending(uuid.UUID(user_id), year, month)
                prefix = f"y{year}m{str(month).zfill(2)}"
                gt[f"{prefix}_total"] = s.get("total_amount", 0)
                for cat, amt in (s.get("by_category") or {}).items():
                    gt[f"{prefix}_{cat}"] = amt
                dining = (s.get("by_category") or {}).get("dining", 0)
                groceries = (s.get("by_category") or {}).get("groceries", 0)
                gt[f"{prefix}_food"] = dining + groceries
            except Exception:
                pass

        # Fetch annual summaries for any year mentioned without a specific month
        mentioned_years: set[int] = set()
        for yr in range(2023, 2028):
            if str(yr) in query:
                mentioned_years.add(yr)
        # Remove years that already have month-specific data fetched above
        already_covered_years = {y for y, _ in _extract_year_months(query)}
        for year in mentioned_years - already_covered_years:
            try:
                from analytics.spending_engine import get_annual_spending as _get_ann
                ann = await _get_ann(uuid.UUID(user_id), year)
                prefix = f"y{year}"
                gt[f"{prefix}_total"] = ann.get("total_amount", 0)
                for cat, amt in (ann.get("by_category") or {}).items():
                    gt[f"{prefix}_{cat}"] = amt
                dining = (ann.get("by_category") or {}).get("dining", 0)
                groceries = (ann.get("by_category") or {}).get("groceries", 0)
                gt[f"{prefix}_food"] = dining + groceries
            except Exception:
                pass

        return gt
    except Exception:
        return {}


async def _persist_insight(user_id: str, data: dict) -> None:
    """Write a FinancialInsight row to the database."""
    if not user_id:
        return
    try:
        import uuid as _uuid
        from db.base import get_db_session
        from db.models import FinancialInsight
        async with get_db_session() as db:
            row = FinancialInsight(
                id=_uuid.uuid4(),
                user_id=_uuid.UUID(user_id),
                insight_type=data.get("insight_type", "general"),
                title=data.get("title", ""),
                body=data.get("body", ""),
                referenced_figures=data.get("referenced_figures", {}),
                is_verified=data.get("is_verified", False),
            )
            db.add(row)
            await db.commit()
    except Exception:
        log.warning("Failed to persist insight", exc_info=True)
