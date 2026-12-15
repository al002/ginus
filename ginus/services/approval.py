"""Validate decisions against the pending LangGraph interrupt."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, TypedDict

from langgraph.graph.state import CompiledStateGraph
from langgraph.types import StateSnapshot

from ginus.errors import ConflictError
from ginus.tools.builtin.write_file import WRITE_IMPACT, validated_bytes
from ginus.tools.errors import ToolError


class ApprovalStateChanged(ConflictError):
    def __init__(self, code: str = "run_state_changed"):
        super().__init__(code)


class PendingApproval(TypedDict):
    interrupt_id: str
    tool_call_id: str
    execution_scope: str
    request_digest: str
    expires_at: str


@dataclass(frozen=True)
class ApprovalAnswer:
    interrupt_id: str
    decision: Literal["approve", "reject"]
    pending: PendingApproval


class ApprovalView(TypedDict):
    interrupt_id: str
    value: dict


def parse_approval(
    snapshot: StateSnapshot, *, detail: bool, now: datetime | None = None
) -> tuple[ApprovalView, bool] | None:
    """Allow only the current tool proposal and expose selected fields."""
    interrupts = getattr(snapshot, "interrupts", ()) or ()
    nodes = getattr(snapshot, "next", ())
    if (
        not isinstance(interrupts, (list, tuple))
        or len(interrupts) != 1
        or nodes not in (("approval_gate",), ["approval_gate"])
    ):
        return None
    item = interrupts[0]
    iid = getattr(item, "id", None)
    value = getattr(item, "value", None)
    if not isinstance(iid, str) or not iid or not isinstance(value, dict):
        return None
    if value.get("type") != "tool_approval":
        return None
    required = (
        "tool_name",
        "tool_call_id",
        "execution_scope",
        "action_key",
        "request_digest",
        "expires_at",
    )
    if not all(isinstance(value.get(k), str) and value[k] for k in required):
        return None
    target = value.get("target")
    if not isinstance(target, dict) or not all(
        isinstance(target.get(k), str) and target[k] for k in ("root_id", "path")
    ):
        return None
    state = getattr(snapshot, "values", {})
    if not isinstance(state, dict) or state.get("pending_approval") != value:
        return None
    calls = state.get("pending_tool_calls")
    if not isinstance(calls, list) or not calls or not isinstance(calls[0], dict):
        return None
    head = calls[0]
    if (
        head.get("id") != value["tool_call_id"]
        or head.get("name") != value["tool_name"]
        or not head.get("execution_scope")
        or head["execution_scope"] != value.get("execution_scope")
        or state.get("approval_decision") is not None
        or state.get("result") is not None
    ):
        return None
    try:
        expiry = datetime.fromisoformat(value["expires_at"])
        if expiry.tzinfo is None:
            return None
        expired = expiry.astimezone(UTC) <= (now or datetime.now(UTC))
    except (ValueError, OverflowError):
        return None

    public = {}
    if detail:
        public = {key: value[key] for key in ("type", "tool_name", "expires_at")}
        public["target"] = {key: target[key] for key in ("root_id", "path")}
    if value["tool_name"] != "write_file":
        return None
    preview = _write_preview(value, head, target)
    if preview is None:
        return None
    if detail:
        public["preview"] = preview
    return ApprovalView(interrupt_id=iid, value=public), expired


def _write_preview(value: dict, head: dict, target: dict) -> dict | None:
    preview = value.get("preview")
    args = head.get("args")
    if not isinstance(preview, dict) or not isinstance(args, dict):
        return None
    path = args.get("path")
    if not isinstance(path, str) or target["root_id"] != "workspace":
        return None
    relative = Path(target["path"])
    original = Path(path)
    if (
        relative.anchor
        or ".." in original.parts
        or ".." in relative.parts
        or not relative.name
        or relative.as_posix() != target["path"]
        or "\0" in path
    ):
        return None
    if original.is_absolute():
        if original.parts[-len(relative.parts) :] != relative.parts:
            return None
    elif original != relative:
        return None
    # Legacy checkpoints stored a prefix. Recover the full text only from
    # the matching queued call and verify the prefix and UTF-8 byte count.
    text = args.get("content")
    if not isinstance(text, str):
        return None
    truncated = preview.get("truncated", False)
    if (
        type(truncated) is not bool
        or (truncated and len(text) <= 2000)
        or preview.get("text") != (text[:2000] if truncated else text)
        or preview.get("operation") not in ("create", "replace")
        or type(preview.get("bytes")) is not int
    ):
        return None
    try:
        if preview["bytes"] != len(validated_bytes(text)):
            return None
    except ToolError:
        return None
    operation = preview["operation"]
    if "truncated" not in preview:
        expected = value.get("precondition")
        if (
            not isinstance(expected, dict)
            or expected.get("operation") != operation
            or expected.get("relative_path") != target["path"]
            or preview.get("impact") != WRITE_IMPACT[operation]
        ):
            return None
    return {
        "operation": operation,
        "bytes": preview["bytes"],
        "text": text,
        "impact": WRITE_IMPACT[operation],
    }


def public_approval(snapshot: StateSnapshot) -> ApprovalView | None:
    parsed = parse_approval(snapshot, detail=True)
    return parsed[0] if parsed else None


def pending_approval(
    snapshot: StateSnapshot, rid: str, sid: str | None
) -> PendingApproval:
    parsed = parse_approval(snapshot, detail=False)
    if not parsed:
        raise ApprovalStateChanged()
    state = snapshot.values
    if state.get("run_id", rid) != rid or (sid and state.get("session_id", sid) != sid):
        raise ApprovalStateChanged()
    value = state["pending_approval"]
    return PendingApproval(
        interrupt_id=parsed[0]["interrupt_id"],
        tool_call_id=value["tool_call_id"],
        execution_scope=value["execution_scope"],
        request_digest=value["request_digest"],
        expires_at=value["expires_at"],
    )


async def read_checkpoint(graph: CompiledStateGraph, rid: str) -> StateSnapshot:
    try:
        return await graph.aget_state({"configurable": {"thread_id": rid}})
    except Exception as error:
        raise ApprovalStateChanged("snapshot_unavailable") from error


async def validate_approval(
    graph: CompiledStateGraph,
    rid: str,
    interrupt_id: str,
    *,
    session_id: str | None = None,
) -> PendingApproval:
    snapshot = await read_checkpoint(graph, rid)
    pending = pending_approval(snapshot, rid, session_id)
    if pending["interrupt_id"] != interrupt_id:
        raise ConflictError("interrupt_not_found")
    return pending
