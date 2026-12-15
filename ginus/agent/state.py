"""Serializable LangGraph state for one agent run."""

from typing import Annotated, TypedDict

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langgraph.graph.message import add_messages


class Usage(TypedDict):
    model_calls: int
    tool_calls: int
    active_ms: int


class Source(TypedDict):
    kind: str
    root_id: str | None
    path: str | None
    sha256: str | None
    url: str | None
    title: str | None


class RunResult(TypedDict):
    status: str
    text: str
    sources: list[Source]
    error: dict | None


class RunState(TypedDict):
    session_id: str
    run_id: str
    agent_type: str
    fingerprint: str
    messages: Annotated[list[BaseMessage], add_messages]
    pending_tool_calls: list[dict]
    pending_approval: dict | None
    approval_decision: str | None
    rejected_actions: list[str]
    skipped_write_paths: list[str]
    usage: Usage
    sources: list[Source]
    result: RunResult | None


def initial_state(
    *,
    session_id: str,
    run_id: str,
    agent_type: str,
    fingerprint: str,
    system_prompt: str,
    history: list[BaseMessage],
    text: str,
) -> RunState:
    return {
        "session_id": session_id,
        "run_id": run_id,
        "agent_type": agent_type,
        "fingerprint": fingerprint,
        "messages": [
            SystemMessage(content=system_prompt),
            *history,
            HumanMessage(content=text),
        ],
        "pending_tool_calls": [],
        "pending_approval": None,
        "approval_decision": None,
        "rejected_actions": [],
        "skipped_write_paths": [],
        "usage": {"model_calls": 0, "tool_calls": 0, "active_ms": 0},
        "sources": [],
        "result": None,
    }
