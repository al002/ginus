"""Publish terminal results idempotently, retaining checkpoints on failure."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from ginus.agent.events import (
    EventHub,
    message_appended_event,
    run_status_event,
)
from ginus.agent.nodes.finalize import dedupe_sources
from ginus.persistence.app_db.runs import RunRepository
from ginus.persistence.app_db.sessions import SessionRepository
from ginus.persistence.conversations import ConversationStore
from ginus.persistence.records import Run

logger = logging.getLogger("ginus")


@dataclass
class ResultPublisher:
    graph: CompiledStateGraph
    saver: BaseCheckpointSaver
    hub: EventHub
    conversations: ConversationStore
    runs: RunRepository
    sessions: SessionRepository
    _lock: Callable[[str], asyncio.Lock]

    async def publish_result(
        self, sid: str, run: Run, result: dict, checkpointed: bool
    ) -> None:
        run_id = run["run_id"]
        if not checkpointed:
            try:
                await self.graph.aupdate_state(
                    {"configurable": {"thread_id": run_id}},
                    {"result": result},
                    as_node="finalize",
                )
            except Exception:
                logger.exception("[run] result checkpoint failed run_id=%s", run_id)
        for delay in (0, 0.1, 0.5):
            if delay:
                await asyncio.sleep(delay)
            try:
                await self.publish(sid, run, result)
                return
            except Exception:
                logger.exception("[run] publication failed run_id=%s", run_id)
        # Keep the final checkpoint for resume, without rerunning the model.
        async with self._lock(sid):
            await asyncio.to_thread(self.runs.mark_interrupted, run_id)
            current = await asyncio.to_thread(self.runs.get, run_id)
        if current:
            self.hub.emit(sid, run_status_event(sid, run_id, current["status"]))

    async def publish(self, sid: str, run: Run, result: dict) -> None:
        run_id = run["run_id"]
        terminal = _run_status(result["status"])
        error = result.get("error") or {}
        record = None
        async with self._lock(sid):
            record = await asyncio.to_thread(
                self.conversations.assistant_record, sid, run_id
            )
            if record is None:
                record = await asyncio.to_thread(
                    self.conversations.append_assistant,
                    sid,
                    run_id=run_id,
                    status=result["status"],
                    content=build_content(result),
                    error=result.get("error"),
                )
            await asyncio.to_thread(
                self.runs.finish, run_id, terminal, error.get("code")
            )
            touch = getattr(self.sessions, "touch", None)
            if touch is not None:
                await asyncio.to_thread(touch, sid)

        if record is not None:
            self.hub.emit(sid, message_appended_event(sid, record))
        self.hub.emit(sid, run_status_event(sid, run_id, terminal))
        try:
            await self.saver.adelete_thread(run_id)
        except Exception:
            logger.exception("[run] checkpoint cleanup failed run_id=%s", run_id)


def build_content(result: dict) -> list[dict]:
    content = [{"type": "text", "text": result.get("text", "")}]
    sources = dedupe_sources(result.get("sources") or [])
    if sources:
        content.append({"type": "sources", "sources": sources})
    return content


def _run_status(status: str) -> str:
    return "completed" if status in ("complete", "partial") else status
