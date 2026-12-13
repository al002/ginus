"""LangGraph node for bounded, cancellable tool calls."""

import json
import time

from langchain_core.messages import ToolMessage

from ginus.agent.budget import Budget
from ginus.agent.nodes.finalize import terminal_result
from ginus.agent.runtime import RunContext
from ginus.tools.errors import tool_error


async def tools_node(state, runtime):
    context: RunContext = runtime.context
    budget = Budget(state["usage"], context.limits, context.deadline)
    replies = []
    sources = list(state["sources"])
    started = time.monotonic()
    calls = state["messages"][-1].tool_calls

    for call in calls:
        context.check_cancelled()
        if budget.remaining() <= 0:
            break
        name = call["name"]
        arguments = call.get("args") or {}
        if not budget.can_call_tool():
            result = tool_error("tool_budget_exhausted")
        else:
            budget.charge_tool()
            context.emitter.status("tool", tool_name=name, usage=budget.usage)
            try:
                async with budget.timeout():
                    result = await context.dispatcher.execute(
                        name=name, arguments=arguments
                    )
            except TimeoutError:
                break
        if result.get("ok"):
            result_sources = result.get("sources") or []
            if result.get("source") and not result_sources:
                result_sources = [*result_sources, result["source"]]
            sources.extend(result_sources)
        replies.append(_tool_message(call, name, result, context.limits))

    budget.add_active(started)
    if len(replies) != len(calls) or budget.remaining() <= 0:
        return {
            "usage": budget.usage,
            "result": terminal_result(
                {**state, "sources": sources}, "failed", "active_time_exhausted"
            ),
        }
    return {"messages": replies, "sources": sources, "usage": budget.usage}


def _tool_message(call: dict, name: str, result: dict, limits) -> ToolMessage:
    content = json.dumps(result, ensure_ascii=False)
    if len(content) > limits.max_tool_result_chars:
        content = json.dumps(
            truncate_result(result, limits.max_tool_result_chars),
            ensure_ascii=False,
        )
    return ToolMessage(content=content, tool_call_id=call["id"], name=name)


def truncate_result(result: dict, limit: int) -> dict:
    data = dict(result.get("data") or {})
    for key, value in data.items():
        if isinstance(value, str) and len(value) > limit:
            data[key] = value[:limit] + "\n[truncated]"
    return {**result, "data": data, "truncated": True}
