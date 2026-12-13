"""LangGraph node for one bounded model call."""

import time

from langchain_core.messages import AIMessage
from langgraph.runtime import Runtime

from ginus.agent.budget import Budget
from ginus.agent.context import govern_context
from ginus.agent.nodes.finalize import terminal_result
from ginus.agent.runtime import ModelFailure, RunContext
from ginus.agent.state import RunState


async def model_node(state: RunState, runtime: Runtime[RunContext]):
    context = runtime.context
    context.check_cancelled()
    budget = Budget(state["usage"], context.limits, context.deadline)
    if budget.remaining() <= 0:
        return {"result": terminal_result(state, "failed", "active_time_exhausted")}
    if not budget.can_call_model():
        return {"result": terminal_result(state, "partial", "model_budget_exhausted")}

    budget.charge_model()
    context.emitter.status("modeling", usage=budget.usage)
    started = time.monotonic()
    messages = govern_context(state["messages"], context.limits)
    try:
        if hasattr(context.model, "astream"):
            answer = await context.call_model_stream(messages)
        else:
            # Keep lightweight test doubles and older integrations compatible.
            answer = await context.call_model(messages)
    except ModelFailure as failure:
        budget.add_active(started)
        return {
            "usage": budget.usage,
            "result": terminal_result(
                state,
                "failed",
                failure.code,
                retryable=failure.retryable,
            ),
        }

    budget.add_active(started)
    if invalid_protocol(answer):
        return {
            "usage": budget.usage,
            "result": terminal_result(state, "failed", "protocol_invalid"),
        }
    return {"usage": budget.usage, "messages": [answer]}


def invalid_protocol(answer) -> bool:
    if not isinstance(answer, AIMessage) or answer.invalid_tool_calls:
        return True
    tool_calls = getattr(answer, "tool_calls", None) or []
    if not tool_calls:
        return False
    identifiers = [call.get("id") for call in tool_calls]
    return not all(identifiers) or len(identifiers) != len(set(identifiers))


_invalid_protocol = invalid_protocol
