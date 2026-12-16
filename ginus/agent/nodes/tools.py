"""LangGraph nodes for bounded, cancellable tool calls."""

import hashlib
import json
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.runtime import Runtime
from langgraph.types import interrupt

from ginus.agent.budget import Budget
from ginus.agent.nodes.finalize import terminal_result
from ginus.agent.runtime import RunContext
from ginus.agent.state import RunState
from ginus.agent.writes import UNKNOWN, WriteOutcomes
from ginus.policy import ApprovalGrant
from ginus.tools.builtin.write_file import WRITE_IMPACT
from ginus.tools.dispatcher import PolicyApprovalRequired
from ginus.tools.errors import ToolResult, tool_error
from ginus.tools.files import WritePrecondition


async def prepare_tools_node(state: RunState) -> dict:
    if state.pending_tool_calls:
        return {}
    last = state.messages[-1]
    if not isinstance(last, AIMessage):
        raise TypeError("Expected an assistant tool request")
    return {
        "skipped_write_paths": [],
        "pending_tool_calls": [
            {**call, "execution_scope": uuid4().hex} for call in last.tool_calls
        ],
    }


async def approval_gate_node(state: RunState) -> dict:
    answer = interrupt(state.pending_approval)
    if answer not in ("approve", "reject"):
        return {"approval_decision": "invalid"}
    return {"approval_decision": answer}


async def tools_node(state: RunState, runtime: Runtime[RunContext]) -> dict:
    context: RunContext = runtime.context
    budget = Budget(state.usage, context.limits, context.deadline)
    sources = list(state.sources)
    started = time.monotonic()
    calls = state.pending_tool_calls or []
    if not calls:
        return {"pending_tool_calls": [], "usage": budget.usage}

    context.check_cancelled()
    if not budget.can_call_tool():
        call = calls[0]
        return {
            "messages": [
                _tool_message(
                    call,
                    call["name"],
                    tool_error("tool_budget_exhausted"),
                    context.limits,
                )
            ],
            "pending_tool_calls": calls[1:],
            "approval_decision": None,
            "pending_approval": None,
        }
    if budget.remaining() <= 0:
        return {
            "pending_tool_calls": [],
            "usage": budget.usage,
            "result": terminal_result(state, "failed", "active_time_exhausted"),
        }

    call = calls[0]
    remaining = calls[1:]
    name = call["name"]
    arguments = call.get("args") or {}
    approval = state.pending_approval
    decision = state.approval_decision
    rejected = list(state.rejected_actions)
    skipped = list(state.skipped_write_paths)
    expected = None
    grant = None
    if approval is not None and decision == "approve":
        if name == "write_file":
            try:
                raw_precondition = approval.get("precondition", {})
                expected = WritePrecondition(
                    **{
                        key: raw_precondition[key]
                        for key in (
                            "operation",
                            "root_identity",
                            "relative_path",
                            "parent_path",
                            "parent_identity",
                        )
                    }
                )
            except (KeyError, TypeError):
                # An incomplete checkpoint cannot authorize a write.
                expected = None
        grant = ApprovalGrant(
            approval_id=approval["request_digest"],
            session_id=state.session_id,
            run_id=state.run_id,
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
                    session_id=state.session_id,
                    run_id=state.run_id,
                    tool_call_id=call["id"],
                    agent_type=state.agent_type,
                    approval=grant,
                    expected=expected,
                    execution_scope=call.get("execution_scope", ""),
                )
        except PolicyApprovalRequired as pending:
            proposal = _proposal(pending, execution_scope=call["execution_scope"])
            if proposal["action_key"] not in rejected:
                budget.add_active(started)
                return {
                    "pending_approval": proposal,
                    "approval_decision": None,
                    "usage": budget.usage,
                }
            result = _rejection(proposal, skipped)
        except TimeoutError:
            budget.add_active(started)
            if context.emitter.writes.unknown:
                result = context.emitter.writes.stopped()
            else:
                result = terminal_result(state, "failed", "active_time_exhausted")
            if context.emitter.writes.sources:
                summaries = [
                    f"已写入 {source['path']}（SHA-256 {source['sha256']}）"
                    for source in context.emitter.writes.sources
                ]
                result["text"] = "\n\n".join([result["text"], *summaries])
                result["sources"] = list(
                    dict.fromkeys([*result["sources"], *context.emitter.writes.sources])
                )[:20]
            return {
                "usage": budget.usage,
                "pending_tool_calls": [],
                "result": result,
            }

    if approval is not None and grant and name == "write_file" and result["ok"]:
        path = approval["target"]["path"]
        if path in skipped:
            skipped.remove(path)
    budget.charge_tool()
    context.emitter.status("tool", tool_name=name, usage=budget.usage)
    if result_sources := result.get("sources"):
        sources.extend(result_sources)
    elif source := result["source"]:
        sources.append(source)
    replies = [_tool_message(call, name, result, context.limits)]

    budget.add_active(started)
    if (result.get("error") or {}).get("code") == UNKNOWN:
        writes = WriteOutcomes(unknown=True)
        writes.restore({"messages": state.messages})
        return {
            "messages": replies,
            "pending_tool_calls": [],
            "pending_approval": None,
            "approval_decision": None,
            "usage": budget.usage,
            "result": writes.stopped(),
        }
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


def _proposal(pending: PolicyApprovalRequired, *, execution_scope: str) -> dict:
    request, decision = pending.request, pending.decision
    # A new call ID or a change in filesystem facts must not reset a refusal.
    actions = [
        [use.spec.id, dict(use.target), dict(use.normalized_arguments)]
        for use in request.capabilities
    ]
    encoded = json.dumps(actions, sort_keys=True, ensure_ascii=False).encode()
    assert decision.approval is not None
    proposal = {
        "type": "tool_approval",
        "execution_scope": execution_scope,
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
        proposal["precondition"] = use.facts["precondition"]
        proposal["preview"] = {
            "operation": use.facts["operation"],
            "bytes": use.facts["bytes"],
            "text": content,
            "impact": WRITE_IMPACT[use.facts["operation"]],
        }
    return proposal


def _rejection(proposal: dict, skipped: list[str]) -> ToolResult:
    if (
        proposal["tool_name"] == "write_file"
        and proposal["target"]["path"] not in skipped
    ):
        skipped.append(proposal["target"]["path"])
    return tool_error(
        "approval_rejected",
        detail="User declined this action. It was not executed. Do not retry or bypass it.",
    )


def _tool_message(call: dict, name: str, result: ToolResult, limits) -> ToolMessage:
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


def truncate_result(result: ToolResult, limit: int) -> dict:
    data = dict(result.get("data") or {})
    for key, value in data.items():
        if isinstance(value, str) and len(value) > limit:
            data[key] = value[:limit] + "\n[truncated]"
    return {**result, "data": data, "truncated": True}
