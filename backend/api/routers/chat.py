from __future__ import annotations

import asyncio
import json
import uuid
import logging

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from langchain_core.messages import HumanMessage

router = APIRouter(tags=["chat"])
log = logging.getLogger(__name__)

_DEV_USER_ID = "00000000-0000-0000-0000-000000000001"


class ChatRequest(BaseModel):
    message: str
    thread_id: str


@router.get("/chat/history/{thread_id}")
async def get_chat_history(thread_id: str):
    """Return saved messages for a thread from the LangGraph checkpointer."""
    try:
        from graph.finance_graph import get_checkpointer
        checkpointer = get_checkpointer()
        if checkpointer is None:
            return {"messages": []}

        config = {"configurable": {"thread_id": thread_id}}
        checkpoint = await checkpointer.aget(config)
        if checkpoint is None:
            return {"messages": []}

        messages = []
        for msg in checkpoint.get("channel_values", {}).get("messages", []):
            # Only surface human and AI text messages (skip tool messages)
            kind = getattr(msg, "type", None)
            if kind == "human":
                messages.append({"role": "user", "content": msg.content})
            elif kind == "ai" and msg.content and not getattr(msg, "tool_calls", None):
                content = msg.content
                # The insight agent stores a JSON object — extract the readable "body"
                try:
                    raw = content.strip()
                    if raw.startswith("```"):
                        raw = raw.split("```")[1].lstrip("json").strip()
                    brace_end = raw.rfind("}")
                    if brace_end != -1:
                        raw = raw[: brace_end + 1]
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict) and "body" in parsed:
                        content = parsed["body"]
                except Exception:
                    pass  # not JSON — use content as-is
                messages.append({"role": "assistant", "content": content})
        return {"messages": messages}
    except Exception:
        log.warning("Failed to load chat history for thread %s", thread_id, exc_info=True)
        return {"messages": []}


@router.post("/chat")
async def chat(body: ChatRequest):
    return StreamingResponse(
        _stream_response(body.message, body.thread_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _stream_response(message: str, thread_id: str):
    from graph.finance_graph import get_graph

    graph = get_graph()
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 10}
    initial_state = {
        "messages": [HumanMessage(content=message)],
        "user_id": _DEV_USER_ID,
        "thread_id": thread_id,
    }

    try:
        final_answer = ""

        # Run the graph as a background task so we can heartbeat while it runs.
        # Without heartbeats the SSE connection silently stalls for 30-90s while
        # the LLM iterates tool calls, making the UI look broken.
        async def _run_graph():
            nonlocal final_answer
            async for event in graph.astream_events(initial_state, config=config, version="v2"):
                kind = event.get("event")
                if kind == "on_chain_end":
                    output = event.get("data", {}).get("output", {})
                    if isinstance(output, dict) and output.get("final_answer"):
                        final_answer = output["final_answer"]

        task = asyncio.create_task(_run_graph())

        # Emit SSE comment heartbeats every 3 s while the graph is running.
        # These lines start with ":" so the frontend SSE parser ignores them,
        # but they keep the HTTP connection alive and flush buffered bytes.
        while not task.done():
            await asyncio.sleep(3)
            if not task.done():
                yield ": heartbeat\n\n"

        # Propagate any exception from the graph task
        if task.exception():
            raise task.exception()  # type: ignore[misc]

        if final_answer:
            # Stream the clean final answer word-by-word for a typewriter effect
            words = final_answer.split(" ")
            for i, word in enumerate(words):
                chunk = word if i == len(words) - 1 else word + " "
                payload = json.dumps({"type": "token", "content": chunk})
                yield f"data: {payload}\n\n"
        else:
            # Fallback: orchestrator routed to END (non-financial query)
            from config import get_llm
            from langchain_core.messages import SystemMessage
            fallback_llm = get_llm("14b", temperature=0.3)
            async for chunk in fallback_llm.astream([
                SystemMessage(content="You are a helpful AI financial assistant. Answer the user's question concisely and helpfully."),
                HumanMessage(content=message),
            ]):
                if chunk.content:
                    payload = json.dumps({"type": "token", "content": chunk.content})
                    yield f"data: {payload}\n\n"

        yield f"data: {json.dumps({'type': 'done', 'content': ''})}\n\n"

    except Exception as exc:
        log.exception("Chat stream error")
        error_payload = json.dumps({"type": "error", "content": str(exc)})
        yield f"data: {error_payload}\n\n"
