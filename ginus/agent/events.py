from collections.abc import Mapping
from typing import Protocol

from ginus.agent.state import DisplayStatus, Usage
from ginus.agent.writes import WriteOutcomes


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
    approval: Mapping[str, object] | None = None,
    display_status: DisplayStatus | None = None,
    allowed_actions: list[str] | None = None,
    reason_code: str | None = None,
) -> dict:
    display_status = display_status or _display_for_phase(phase)
    if allowed_actions is None:
        allowed_actions = ["run.cancel"] if display_status == "running" else []
    return {
        "type": "run.status",
        "session_id": session_id,
        "run_id": run_id,
        "phase": phase,
        "display_status": display_status,
        "allowed_actions": allowed_actions,
        "reason_code": reason_code,
        "tool_name": tool_name,
        "usage": usage,
        "interrupt": approval,
        "approval": approval,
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
        self.writes = WriteOutcomes()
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


def _display_for_phase(phase: str) -> DisplayStatus:
    if phase == "cancelling":
        return "cancelling"
    if phase == "interrupted":
        return "interrupted"
    if phase in {"completed", "failed", "cancelled"}:
        return phase
    return "running"
