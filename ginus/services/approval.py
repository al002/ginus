"""Validate decisions against the pending LangGraph interrupt."""

from __future__ import annotations

from langgraph.graph.state import CompiledStateGraph

from ginus.errors import ConflictError


async def validate_approval(
    graph: CompiledStateGraph, rid: str, interrupt_id: str
) -> None:
    snapshot = await graph.aget_state({"configurable": {"thread_id": rid}})
    interrupt = next(
        (
            item
            for item in snapshot.interrupts
            if str(getattr(item, "id", "")) == interrupt_id
        ),
        None,
    )
    if interrupt is None:
        raise ConflictError("interrupt_not_found")
    interrupt_value = getattr(interrupt, "value", None)
    if (
        not isinstance(interrupt_value, dict)
        or interrupt_value.get("type") != "tool_approval"
    ):
        raise ConflictError("approval_required")


def interrupt_payload(result: dict) -> dict | None:
    interrupts = result.get("__interrupt__") or []
    if not interrupts:
        return None
    item = interrupts[0]
    value = getattr(item, "value", None)
    payload = {"interrupt_id": str(getattr(item, "id", "")), "value": value}
    return payload


def snapshot_interrupt(snapshot) -> dict | None:
    interrupts = getattr(snapshot, "interrupts", ()) or ()
    if not interrupts:
        return None
    item = interrupts[0]
    return {
        "interrupt_id": str(getattr(item, "id", "")),
        "value": getattr(item, "value", None),
    }
