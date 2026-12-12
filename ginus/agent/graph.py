"""LangGraph topology for one model and tool loop."""

from langgraph.graph import END, START, StateGraph

from ginus.agent.nodes.finalize import finalize_node
from ginus.agent.nodes.model import model_node
from ginus.agent.nodes.tools import tools_node
from ginus.agent.runtime import RunContext
from ginus.agent.state import RunState


def route_after_model(state: RunState) -> str:
    if state["result"] is not None:
        return "finalize"
    return "tools" if state["messages"][-1].tool_calls else "finalize"


def route_after_tools(state: RunState) -> str:
    return "finalize" if state["result"] is not None else "model"


def build_graph(checkpointer):
    builder = StateGraph(RunState, context_schema=RunContext)
    builder.add_node("model", model_node)
    builder.add_node("tools", tools_node)
    builder.add_node("finalize", finalize_node)
    builder.add_edge(START, "model")
    builder.add_conditional_edges(
        "model",
        route_after_model,
        {"tools": "tools", "finalize": "finalize"},
    )
    builder.add_conditional_edges(
        "tools",
        route_after_tools,
        {"model": "model", "finalize": "finalize"},
    )
    builder.add_edge("finalize", END)
    return builder.compile(checkpointer=checkpointer)
