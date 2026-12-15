"""Repair interrupted turns at sidecar startup."""

from __future__ import annotations

import asyncio

from langgraph.checkpoint.base import BaseCheckpointSaver

from ginus.persistence.app_db.runs import RunRepository
from ginus.persistence.app_db.sessions import SessionRepository
from ginus.persistence.conversations import ConversationStore
from ginus.services.publication import _run_status


async def reconcile(
    conversations: ConversationStore,
    sessions: SessionRepository,
    runs: RunRepository,
    saver: BaseCheckpointSaver,
) -> None:
    for session_id in await asyncio.to_thread(conversations.session_ids):
        await asyncio.to_thread(conversations.repair_tail, session_id)
    by_id = {
        item["session_id"]: item for item in await asyncio.to_thread(sessions.list)
    }
    for session_id in await asyncio.to_thread(conversations.session_ids):
        session = by_id.get(session_id)
        if session is None:
            continue
        tail = await asyncio.to_thread(conversations.tail, session_id)
        if tail is None or tail["role"] != "user":
            continue
        existing = await asyncio.to_thread(
            runs.get_by_message_id, session_id, tail["message_id"]
        )
        if existing is None:
            await asyncio.to_thread(
                runs.recover_row,
                session_id=session_id,
                user_message_id=tail["message_id"],
                model=session["model"],
                agent_type=session["agent_type"],
            )
    for status in ("running", "interrupted"):
        for run in await asyncio.to_thread(runs.list_by_status, status):
            record = await asyncio.to_thread(
                conversations.assistant_record,
                run["session_id"],
                run["run_id"],
            )
            if record is not None:
                await asyncio.to_thread(
                    runs.finish,
                    run["run_id"],
                    _run_status(record["status"]),
                    (record.get("error") or {}).get("code"),
                )
            elif status == "running":
                await asyncio.to_thread(runs.mark_interrupted, run["run_id"])
    for status in ("completed", "failed", "cancelled"):
        terminal_runs = await asyncio.to_thread(runs.list_by_status, status)
        for run in terminal_runs:
            await saver.adelete_thread(run["run_id"])
