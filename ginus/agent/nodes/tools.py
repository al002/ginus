"""LangGraph nodes for bounded, cancellable tool calls."""

import json
import time
from datetime import datetime

from langchain_core.messages import ToolMessage
from langgraph.types import interrupt

from ginus.agent.budget import Budget
from ginus.agent.nodes.finalize import approval_rejected_result, terminal_result
from ginus.agent.runtime import RunContext
from ginus.policy import ApprovalGrant
from ginus.tools.dispatcher import PolicyApprovalRequired


async def prepare_tools_node(state):
    if state.get("pending_tool_calls"):
        return {}
    return {
        "pending_tool_calls": [
            dict(call) for call in state["messages"][-1].tool_calls
        ]
    }


async def approval_gate_node(state):
    answer = interrupt(state["pending_approval"])
    if answer not in {"approve", "reject"}:
        return {"approval_decision": "invalid"}
    return {"approval_decision": answer}


async def tools_node(state, runtime):
    context: RunContext = runtime.context
    budget = Budget(state["usage"], context.limits, context.deadline)
    sources = list(state["sources"])
    started = time.monotonic()
    calls = state.get("pending_tool_calls") or []
    if not calls:
        return {"pending_tool_calls": [], "usage": budget.usage}

    context.check_cancelled()
    if budget.remaining() <= 0 or not budget.can_call_tool():
        return {
            "pending_tool_calls": [],
            "usage": budget.usage,
            "result": terminal_result(
                {**state, "sources": sources}, "failed", "tool_budget_exhausted"
            ),
        }

    call = calls[0]
    remaining = calls[1:]
    name = call["name"]
    arguments = call.get("args") or {}
    approval = state.get("pending_approval")
    decision = state.get("approval_decision")
    if approval is not None and decision == "reject":
        return {
            "pending_tool_calls": [],
            "pending_approval": None,
            "approval_decision": None,
            "usage": budget.usage,
            "result": approval_rejected_result(state),
        }
    elif approval is not None and decision == "approve":
        requirement = approval
        grant = ApprovalGrant(
            approval_id=approval["request_digest"],
            session_id=state["session_id"],
            run_id=state["run_id"],
            tool_call_id=call["id"],
            request_digest=approval["request_digest"],
            expires_at=datetime.fromisoformat(requirement["expires_at"]),
        )
        try:
            async with budget.timeout():
                result = await context.dispatcher.execute(
                    name=name,
                    arguments=arguments,
                    session_id=state["session_id"],
                    run_id=state["run_id"],
                    tool_call_id=call["id"],
                    agent_type=state["agent_type"],
                    approval=grant,
                )
        except TimeoutError:
            return {
                "usage": budget.usage,
                "result": terminal_result(
                    {**state, "sources": sources}, "failed", "active_time_exhausted"
                ),
            }
    else:
        try:
            async with budget.timeout():
                result = await context.dispatcher.execute(
                    name=name,
                    arguments=arguments,
                    session_id=state["session_id"],
                    run_id=state["run_id"],
                    tool_call_id=call["id"],
                    agent_type=state["agent_type"],
                )
        except PolicyApprovalRequired as pending:
            requirement = pending.decision.approval
            if requirement is None:
                return {"pending_approval": None, "approval_decision": None}
            return {
                "pending_approval": {
                    "type": "tool_approval",
                    "tool_name": name,
                    "tool_call_id": call["id"],
                    "request_digest": pending.decision.request_digest,
                    "reason_code": pending.decision.reason_code,
                    "target": dict(pending.decision.normalized_target),
                    "expires_at": requirement.expires_at.isoformat(),
                },
                "approval_decision": None,
                "usage": budget.usage,
            }
        except TimeoutError:
            return {
                "usage": budget.usage,
                "result": terminal_result(
                    {**state, "sources": sources}, "failed", "active_time_exhausted"
                ),
            }

    budget.charge_tool()
    context.emitter.status("tool", tool_name=name, usage=budget.usage)
    result_sources = result.get("sources") or []
    if result.get("source") and not result_sources:
        result_sources = [*result_sources, result["source"]]
    sources.extend(result_sources)
    replies = [_tool_message(call, name, result, context.limits)]

    budget.add_active(started)
    return {
        "messages": replies,
        "pending_tool_calls": remaining,
        "pending_approval": None,
        "approval_decision": None,
        "sources": sources,
        "usage": budget.usage,
    }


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
