"""LangGraph nodes for bounded, cancellable tool calls."""

import hashlib
import json
import time
from datetime import datetime
from pathlib import Path

from langchain_core.messages import ToolMessage
from langgraph.types import interrupt

from ginus.agent.budget import Budget
from ginus.agent.nodes.finalize import terminal_result
from ginus.agent.runtime import RunContext
from ginus.policy import ApprovalGrant
from ginus.tools.dispatcher import PolicyApprovalRequired
from ginus.tools.errors import tool_error


async def prepare_tools_node(state):
    if state.get("pending_tool_calls"):
        return {}
    return {
        "skipped_write_paths": [],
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
    rejected = list(state.get("rejected_actions", []))
    skipped = list(state.get("skipped_write_paths", []))
    grant = None
    if approval is not None and decision == "approve":
        grant = ApprovalGrant(
            approval_id=approval["request_digest"],
            session_id=state["session_id"],
            run_id=state["run_id"],
            tool_call_id=call["id"],
            request_digest=approval["request_digest"],
            expires_at=datetime.fromisoformat(approval["expires_at"]),
        )

    if approval is not None and decision == "reject":
        rejected.append(approval["action_key"])
        result = _rejection(approval, skipped)
    elif approval is not None and grant is None:
        result = tool_error("invalid_approval_decision")
    elif (
        name == "read_file"
        and arguments.get("root_id", "workspace") == "workspace"
        and isinstance(arguments.get("path"), str)
        and Path(arguments["path"]).as_posix() in skipped
    ):
        result = tool_error(
            "dependency_skipped",
            detail="Skipped because the proposed write to this file was declined.",
        )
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
                    approval=grant,
                )
        except PolicyApprovalRequired as pending:
            proposal = _proposal(pending)
            if proposal["action_key"] not in rejected:
                return {
                    "pending_approval": proposal,
                    "approval_decision": None,
                    "usage": budget.usage,
                }
            result = _rejection(proposal, skipped)
        except TimeoutError:
            return {
                "usage": budget.usage,
                "result": terminal_result(
                    {**state, "sources": sources}, "failed", "active_time_exhausted"
                ),
            }

    if grant and name == "write_file" and result["ok"]:
        path = approval["target"]["path"]
        if path in skipped:
            skipped.remove(path)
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
        "rejected_actions": rejected,
        "skipped_write_paths": skipped,
        "pending_approval": None,
        "approval_decision": None,
        "sources": sources,
        "usage": budget.usage,
    }


def _proposal(pending: PolicyApprovalRequired) -> dict:
    request, decision = pending.request, pending.decision
    # A new call ID or a change in filesystem facts must not reset a refusal.
    actions = [
        [use.spec.id, dict(use.target), dict(use.normalized_arguments)]
        for use in request.capabilities
    ]
    encoded = json.dumps(actions, sort_keys=True, ensure_ascii=False).encode()
    proposal = {
        "type": "tool_approval",
        "tool_name": request.tool_name,
        "tool_call_id": request.tool_call_id,
        "action_key": hashlib.sha256(encoded).hexdigest(),
        "request_digest": decision.request_digest,
        "reason_code": decision.reason_code,
        "target": dict(decision.normalized_target),
        "expires_at": decision.approval.expires_at.isoformat(),
    }
    if request.tool_name == "write_file":
        use = request.capabilities[0]
        content = use.normalized_arguments["content"]
        proposal["preview"] = {
            "operation": use.facts["operation"],
            "bytes": len(content.encode()),
            "text": content[:2000],
            "truncated": len(content) > 2000,
        }
    return proposal


def _rejection(proposal: dict, skipped: list[str]) -> dict:
    if proposal["tool_name"] == "write_file":
        skipped.append(proposal["target"]["path"])
    return tool_error(
        "approval_rejected",
        detail="User declined this action. It was not executed. Do not retry or bypass it.",
    )


def _tool_message(call: dict, name: str, result: dict, limits) -> ToolMessage:
    content = json.dumps(result, ensure_ascii=False)
    if len(content) > limits.max_tool_result_chars:
        content = json.dumps(
            truncate_result(result, limits.max_tool_result_chars),
            ensure_ascii=False,
        )
    return ToolMessage(
        content=content,
        tool_call_id=call["id"],
        name=name,
        status="success" if result["ok"] else "error",
    )


def truncate_result(result: dict, limit: int) -> dict:
    data = dict(result.get("data") or {})
    for key, value in data.items():
        if isinstance(value, str) and len(value) > limit:
            data[key] = value[:limit] + "\n[truncated]"
    return {**result, "data": data, "truncated": True}
