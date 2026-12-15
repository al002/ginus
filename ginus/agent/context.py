"""Render persisted conversation records and bound model context size."""

import json

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

ELIDED = "[Earlier tool output omitted to stay within the context limit.]"


def render_history(records: list[dict], current_message_id: str) -> tuple[list, str]:
    history, current = [], ""
    for record in records:
        if record["message_id"] == current_message_id:
            if record["role"] == "user":
                current = record["text"]
            break
        if record["role"] == "user":
            history.append(HumanMessage(content=record["text"]))
        else:
            text = _text_of(record) or _status_note(record)
            history.append(AIMessage(content=text))
    return history, current


def _text_of(record: dict) -> str:
    return "".join(
        block.get("text", "")
        for block in record.get("content", [])
        if block.get("type") == "text"
    ).strip()


def _status_note(record: dict) -> str:
    return {
        "failed": "(The previous run failed without producing an answer.)",
        "cancelled": "(The previous run was cancelled.)",
    }.get(record.get("status"), "(The previous run produced no text answer.)")


def _length(message) -> int:
    content = message.content
    size = len(content) if isinstance(content, str) else len(str(content))
    if isinstance(message, AIMessage) and message.tool_calls:
        size += len(json.dumps(message.tool_calls, ensure_ascii=False))
    return size


def govern_context(messages: list, limits) -> list | None:
    governed = list(messages)
    total = sum(_length(message) for message in governed)
    # Discard whole old turns, preserving the system prompt and current tool pairs.
    turns = [i for i, msg in enumerate(governed) if isinstance(msg, HumanMessage)]
    start = turns[0] if turns else 0
    for end in turns[1:]:
        if total <= limits.max_context_chars:
            break
        total -= sum(_length(msg) for msg in governed[start:end])
        start = end
    if turns:
        governed = governed[:turns[0]] + governed[start:]
    for index, message in enumerate(governed):
        if total <= limits.max_context_chars:
            break
        if (
            isinstance(message, ToolMessage)
            and message.status != "error"
            and _length(message) > len(ELIDED)
        ):
            total -= _length(message) - len(ELIDED)
            governed[index] = ToolMessage(
                content=ELIDED,
                tool_call_id=message.tool_call_id,
                name=message.name,
            )
    return governed if total <= limits.max_context_chars else None
