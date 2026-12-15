"""Validate decisions against the pending LangGraph interrupt."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict


class ApprovalView(TypedDict):
    interrupt_id: str
    value: dict


def parse_approval(snapshot, *, detail: bool) -> tuple[ApprovalView, bool] | None:
    """Allow only the current tool proposal and expose selected fields."""
    interrupts = getattr(snapshot, "interrupts", ()) or ()
    nodes = getattr(snapshot, "next", ())
    if (
        not isinstance(interrupts, (list, tuple))
        or len(interrupts) != 1
        or (nodes and nodes not in (("approval_gate",), ["approval_gate"]))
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
    ):
        return None
    try:
        expiry = datetime.fromisoformat(value["expires_at"])
        if expiry.tzinfo is None:
            return None
        expired = expiry.astimezone(UTC) <= datetime.now(UTC)
    except (ValueError, OverflowError):
        return None

    public = {}
    if detail:
        public = {key: value[key] for key in ("type", "tool_name", "expires_at")}
        public["target"] = {key: target[key] for key in ("root_id", "path")}
        if isinstance(value.get("reason_code"), str):
            public["reason_code"] = value["reason_code"]
    if value["tool_name"] == "write_file":
        preview = value.get("preview")
        args = head.get("args")
        if not isinstance(preview, dict) or not isinstance(args, dict):
            return None
        path = args.get("path")
        if not isinstance(path, str) or target["root_id"] != "workspace":
            return None
        relative = Path(target["path"])
        original = Path(path)
        if relative.anchor or ".." in relative.parts or not relative.name:
            return None
        if original.is_absolute():
            if original.parts[-len(relative.parts) :] != relative.parts:
                return None
        elif original != relative:
            return None
        # The existing graph stores a prefix. Recover the full text only from
        # the matching queued call and verify the prefix and UTF-8 byte count.
        text = args.get("content")
        if not isinstance(text, str):
            return None
        truncated = preview.get("truncated")
        if (
            type(truncated) is not bool
            or (truncated and len(text) <= 2000)
            or preview.get("text") != (text[:2000] if truncated else text)
            or preview.get("operation") not in ("create", "replace")
            or type(preview.get("bytes")) is not int
        ):
            return None
        try:
            if preview["bytes"] != len(text.encode()):
                return None
        except UnicodeEncodeError:
            return None
        if detail:
            public["preview"] = {
                "operation": preview["operation"],
                "bytes": preview["bytes"],
                "text": text,
                "truncated": False,
            }
    return ApprovalView(interrupt_id=iid, value=public), expired


def interrupt_payload(result: dict) -> dict | None:
    interrupts = result.get("__interrupt__") or []
    if not interrupts:
        return None
    item = interrupts[0]
    value = getattr(item, "value", None)
    payload = {"interrupt_id": str(getattr(item, "id", "")), "value": value}
    return payload
