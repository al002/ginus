from typing import Protocol

from ginus.agent.state import Usage


class EventHub(Protocol):
    def emit(self, session_id: str, event: dict) -> None: ...
    def remove_session(self, session_id: str) -> None: ...


def run_status_event(
    session_id: str,
    run_id: str,
    phase: str,
    *,
    tool_name: str | None = None,
    usage: Usage | None = None,
    interrupt: dict | None = None,
    approval: dict | None = None,
) -> dict:
    return {
        "type": "run.status",
        "session_id": session_id,
        "run_id": run_id,
        "phase": phase,
        "tool_name": tool_name,
        "usage": usage,
        "interrupt": interrupt,
        "approval": approval if approval is not None else interrupt,
    }


def message_appended_event(session_id: str, message: dict) -> dict:
    return {"type": "message.appended", "session_id": session_id, "message": message}


def message_delta_event(session_id: str, run_id: str, delta: str, index: int) -> dict:
    """A transient text fragment emitted while a run is generating."""
    return {
        "type": "message.delta",
        "session_id": session_id,
        "run_id": run_id,
        "delta": delta,
        "index": index,
    }


class RunEmitter:
    """The only event outlet used by graph nodes and the service."""

    def __init__(self, hub: EventHub, session_id: str, run_id: str):
        self._hub = hub
        self._session_id = session_id
        self._run_id = run_id
        self._fragments: list[str] = []

    def status(
        self, phase: str, *, tool_name: str | None = None, usage: Usage | None = None
    ) -> None:
        self._hub.emit(
            self._session_id,
            run_status_event(
                self._session_id, self._run_id, phase, tool_name=tool_name, usage=usage
            ),
        )

    def delta(self, text: str) -> None:
        if not text:
            return
        index = len(self._fragments)
        self._fragments.append(text)
        self._hub.emit(
            self._session_id,
            message_delta_event(self._session_id, self._run_id, text, index),
        )

    @property
    def streamed_text(self) -> str:
        return "".join(self._fragments)
