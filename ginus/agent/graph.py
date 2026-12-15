"""LangGraph topology for one model and tool loop."""

from langchain_core.messages import AIMessage
from langgraph.graph import END, START, StateGraph

from ginus.agent.nodes.finalize import finalize_node
from ginus.agent.nodes.model import model_node
from ginus.agent.nodes.tools import (
    approval_gate_node,
    prepare_tools_node,
    tools_node,
)
from ginus.agent.runtime import RunContext
from ginus.agent.state import RunState


def route_after_model(state: RunState) -> str:
    if state.result is not None:
        return "finalize"
    last = state.messages[-1]
    return (
        "prepare_tools"
        if isinstance(last, AIMessage) and last.tool_calls
        else "finalize"
    )


def route_after_tools(state: RunState) -> str:
    if state.result is not None:
        return "finalize"
    if state.pending_approval is not None and not state.approval_decision:
        return "approval_gate"
    if state.pending_tool_calls:
        return "tools"
    return "model"


def build_graph(checkpointer):
    builder = StateGraph(RunState, context_schema=RunContext)
    builder.add_node("model", model_node)
    builder.add_node("prepare_tools", prepare_tools_node)
    builder.add_node("tools", tools_node)
    builder.add_node("approval_gate", approval_gate_node)
    builder.add_node("finalize", finalize_node)
    builder.add_edge(START, "model")
    builder.add_conditional_edges(
        "model",
        route_after_model,
        {"prepare_tools": "prepare_tools", "finalize": "finalize"},
    )
    builder.add_edge("prepare_tools", "tools")
    builder.add_conditional_edges(
        "tools",
        route_after_tools,
        {
            "tools": "tools",
            "approval_gate": "approval_gate",
            "model": "model",
            "finalize": "finalize",
        },
    )
    builder.add_edge("approval_gate", "tools")
    builder.add_edge("finalize", END)
    return builder.compile(checkpointer=checkpointer)
