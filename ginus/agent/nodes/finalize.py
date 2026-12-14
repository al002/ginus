"""Turn graph state into a stable result for the service layer."""

from langchain_core.messages import AIMessage, HumanMessage


def finalize_node(state):
    if state["result"] is not None:
        return {}
    text = last_effective_text(state["messages"])
    result = {
        "status": "complete" if text else "partial",
        "text": text or "The model did not produce a usable final answer.",
        "sources": dedupe_sources(state["sources"]),
        "error": None,
    }
    return {"result": result}


def last_effective_text(messages) -> str:
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            break
        if (
            isinstance(message, AIMessage)
            and not message.tool_calls
            and not message.invalid_tool_calls
            and (text := str(message.text).strip())
        ):
            return text
    return ""


def terminal_result(state, status: str, code: str, *, retryable: bool = False) -> dict:
    text = last_effective_text(state["messages"])
    return {
        "status": "partial" if status == "failed" and text else status,
        "text": text or "The run could not be completed.",
        "sources": dedupe_sources(state["sources"]),
        "error": {"code": code, "message": code, "retryable": retryable},
    }


def approval_rejected_result(state) -> dict:
    """Return the fixed assistant response for a rejected tool request."""

    return {
        "status": "complete",
        "text": "The requested tool action was rejected.",
        "sources": dedupe_sources(state.get("sources") or []),
        "error": None,
    }


def failed_result(code: str, *, retryable: bool = False) -> dict:
    return {
        "status": "failed",
        "text": "The run could not be completed.",
        "sources": [],
        "error": {"code": code, "message": code, "retryable": retryable},
    }


def dedupe_sources(sources) -> list[dict]:
    seen = set()
    result = []
    for source in sources:
        key = (
            source.get("kind"),
            source.get("root_id"),
            source.get("path"),
            source.get("sha256"),
            source.get("url"),
        )
        if key not in seen:
            seen.add(key)
            result.append(source)
    return result[:20]
