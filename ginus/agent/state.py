"""Serializable LangGraph state for one agent run."""

from dataclasses import dataclass
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langgraph.graph.message import add_messages

from ginus.tools.errors import Source

DisplayStatus = Literal[
    "idle",
    "running",
    "cancelling",
    "interrupted",
    "waiting_approval",
    "completed",
    "failed",
    "cancelled",
]


class Usage(TypedDict):
    model_calls: int
    tool_calls: int
    active_ms: int


class RunResult(TypedDict):
    status: str
    text: str
    sources: list[Source]
    error: dict | None


@dataclass(kw_only=True)
class RunState:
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
    return RunState(
        session_id=session_id,
        run_id=run_id,
        agent_type=agent_type,
        fingerprint=fingerprint,
        messages=[
            SystemMessage(content=system_prompt),
            *history,
            HumanMessage(content=text),
        ],
        pending_tool_calls=[],
        pending_approval=None,
        approval_decision=None,
        rejected_actions=[],
        skipped_write_paths=[],
        usage={"model_calls": 0, "tool_calls": 0, "active_ms": 0},
        sources=[],
        result=None,
    )
