"""Execution service for message turns.

The service owns the short per-session critical sections and keeps graph
execution outside those locks.  Persistence and graph implementations are
injected so the service can be exercised with small fakes.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from pathlib import Path
from uuid import UUID

from langgraph.types import Command

from ginus.agent.context import render_history
from ginus.agent.events import RunEmitter, message_appended_event, run_status_event
from ginus.agent.factory import RunAssemblyError
from ginus.agent.nodes.finalize import (
    dedupe_sources,
    failed_result,
)
from ginus.agent.state import initial_state
from ginus.errors import ConflictError, NotFoundError

logger = logging.getLogger("ginus")


class AgentService:
    def __init__(
        self,
        *,
        graph,
        saver,
        hub,
        conversations,
        runs,
        sessions,
        workspaces,
        factory,
        limits,
        max_concurrent_runs: int = 2,
    ) -> None:
        self.graph = graph
        self.saver = saver
        self.hub = hub
        self.conversations = conversations
        self.runs = runs
        self.sessions = sessions
        self.workspaces = workspaces
        self.factory = factory
        self.limits = limits
        self._session_locks: dict[str, asyncio.Lock] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._executions: dict[str, asyncio.Task] = {}
        self._cancel: dict[str, asyncio.Event] = {}
        self._stopping: set[str] = set()
        self._capacity = asyncio.Semaphore(max_concurrent_runs)
        self._shutting_down = False

    def _lock(self, session_id: str) -> asyncio.Lock:
        return self._session_locks.setdefault(session_id, asyncio.Lock())

    async def submit(self, *, session_id: UUID, text: str) -> dict:
        sid = str(session_id)
        async with self._lock(sid):
            session = await asyncio.to_thread(self.sessions.get, sid)
            if session is None:
                raise NotFoundError("session_not_found")
            if session.get("deletion_state") == "deleting":
                raise ConflictError("session_deleting")
            task = self._tasks.get(sid)
            if task is not None:
                raise ConflictError("run_busy")
            open_run = await asyncio.to_thread(self.runs.get_open, sid)
            if open_run is not None:
                raise ConflictError("run_open")

            user = await asyncio.to_thread(
                self.conversations.append_user,
                sid,
                text=text,
                agent_type=session["agent_type"],
            )
            touch = getattr(self.sessions, "touch", None)
            if touch is not None:
                await asyncio.to_thread(touch, sid)
            run = await asyncio.to_thread(
                self.runs.create,
                session_id=sid,
                user_message_id=user["message_id"],
                model=session["model"],
                agent_type=session["agent_type"],
            )
            self._cancel[run["run_id"]] = asyncio.Event()
            self._tasks[sid] = asyncio.create_task(self._execute(session, run))

        self.hub.emit(sid, message_appended_event(sid, user))
        self.hub.emit(sid, run_status_event(sid, run["run_id"], "running"))
        return {
            "run_id": run["run_id"],
            "user_message_id": user["message_id"],
            "status": "running",
        }

    async def _execute(self, session: dict, run: dict, *, resume=None) -> None:
        sid = run["session_id"]
        run_id = run["run_id"]
        emitter = RunEmitter(self.hub, sid, run_id)
        signal = None
        try:
            signal = self._cancel[run_id]
            if sid in self._stopping or (self._shutting_down and not signal.is_set()):
                return
            try:
                if signal.is_set():
                    raise asyncio.CancelledError
                execution = asyncio.create_task(
                    self._execute_graph(session, run, emitter, resume=resume)
                )
                self._executions[run_id] = execution
                result, checkpointed, interruption = await execution
                if signal.is_set():
                    raise asyncio.CancelledError
                if interruption is not None:
                    await self._publish_interruption(sid, run, interruption)
                    return
            except asyncio.CancelledError:
                if sid in self._stopping or (
                    self._shutting_down and not signal.is_set()
                ):
                    raise
                result = self._cancelled_result(emitter)
                checkpointed = False
                interruption = None
            except RunAssemblyError as error:
                result = failed_result(error.code, retryable=error.retryable)
                checkpointed = False
                interruption = None
            except Exception:
                logger.exception("[run] unhandled failure run_id=%s", run_id)
                result = failed_result("internal_error")
                checkpointed = False
                interruption = None
            finally:
                self._executions.pop(run_id, None)

            publication = asyncio.create_task(
                self._publish_result(sid, run, result, checkpointed)
            )
            try:
                await asyncio.shield(publication)
            except asyncio.CancelledError:
                await publication
                raise
        finally:
            if self._tasks.get(sid) is asyncio.current_task():
                self._tasks.pop(sid, None)
            if self._cancel.get(run_id) is signal:
                self._cancel.pop(run_id, None)

    async def _execute_graph(
        self, session: dict, run: dict, emitter: RunEmitter, *, resume=None
    ):
        emitter.status("queued")
        async with self._capacity:
            emitter.status("running")
            return await self._run_graph(session, run, emitter, resume=resume)

    async def _run_graph(
        self, session: dict, run: dict, emitter: RunEmitter, *, resume=None
    ):
        run_id = run["run_id"]
        config = {
            "configurable": {"thread_id": run_id},
            "recursion_limit": self.limits.recursion_limit,
        }
        snapshot = await self.graph.aget_state(config)
        values = snapshot.values
        pending = snapshot.next
        if values.get("result") is not None and not pending:
            return values["result"], True, None

        workspace = await asyncio.to_thread(
            self.workspaces.get, session["workspace_id"]
        )
        if workspace is None or not Path(workspace["root_path"]).is_dir():
            return failed_result("workspace_unavailable", retryable=True), False, None

        async with self.factory.run(
            session=session,
            workspace=workspace,
            run=run,
            cancel=self._cancel[run_id],
            emitter=emitter,
        ) as context:
            if pending and values.get("fingerprint") == context.fingerprint:
                active_ms = values.get("usage", {}).get("active_ms", 0)
                context = replace(context, deadline=context.deadline - active_ms / 1000)
                state = Command(resume=resume) if resume is not None else None
            else:
                if resume is not None:
                    raise RunAssemblyError("run_state_changed", retryable=True)
                checkpoint = snapshot.config["configurable"].get("checkpoint_id")
                if values or pending or checkpoint:
                    await self.saver.adelete_thread(run_id)
                state = await asyncio.to_thread(
                    self._initial_state, session, run, context
                )
            final = await self.graph.ainvoke(
                state, config, context=context, durability="sync"
            )
            interruption = _interrupt_payload(final)
            if interruption is not None:
                return None, True, interruption
            return final["result"], True, None

    async def _publish_interruption(
        self, sid: str, run: dict, interruption: dict
    ) -> None:
        run_id = run["run_id"]
        async with self._lock(sid):
            current = await asyncio.to_thread(self.runs.get, run_id)
            if current is not None and current["status"] == "running":
                await asyncio.to_thread(self.runs.mark_interrupted, run_id)
            if self._tasks.get(sid) is asyncio.current_task():
                self._tasks.pop(sid, None)
            self._cancel.pop(run_id, None)
        self.hub.emit(
            sid,
            run_status_event(sid, run_id, "interrupted", approval=interruption),
        )

    def _initial_state(self, session: dict, run: dict, context) -> dict:
        records = self.conversations.records(run["session_id"])
        history, text = render_history(records, run["user_message_id"])
        return initial_state(
            session_id=run["session_id"],
            run_id=run["run_id"],
            agent_type=session["agent_type"],
            fingerprint=context.fingerprint,
            system_prompt=context.system_prompt,
            history=history,
            text=text,
        )

    async def _publish_result(
        self, sid: str, run: dict, result: dict, checkpointed: bool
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
        try:
            await self.publish(sid, run, result)
        except Exception:
            logger.exception("[run] publication failed run_id=%s", run_id)

    async def publish(self, sid: str, run: dict, result: dict) -> None:
        run_id = run["run_id"]
        terminal = _run_status(result["status"])
        error = result.get("error") or {}
        record = None
        async with self._lock(sid):
            if not await asyncio.to_thread(self.conversations.has_assistant, sid, run_id):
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

    async def cancel(self, *, session_id: UUID, run_id: UUID) -> dict:
        sid, rid = str(session_id), str(run_id)
        run = await asyncio.to_thread(self.runs.get, rid)
        if run is None or run["session_id"] != sid:
            raise NotFoundError("run_not_found")
        signal = self._cancel.get(rid)
        if run["status"] != "running" or signal is None:
            raise ConflictError("run_not_cancellable")
        if not signal.is_set():
            signal.set()
            execution = self._executions.get(rid)
            if execution is not None and not execution.done():
                execution.cancel()
            self.hub.emit(sid, run_status_event(sid, rid, "cancelling"))
        return {"status": "cancelling"}

    @staticmethod
    def _cancelled_result(emitter: RunEmitter) -> dict:
        return {
            "status": "cancelled",
            "text": emitter.streamed_text,
            "sources": [],
            "error": None,
        }

    async def dismiss(self, *, session_id: UUID, run_id: UUID) -> dict:
        sid, rid = str(session_id), str(run_id)
        async with self._lock(sid):
            if sid in self._stopping:
                raise ConflictError("session_deleting")
            run = await asyncio.to_thread(self.runs.get, rid)
            if run is None or run["session_id"] != sid:
                raise NotFoundError("run_not_found")
            if run["status"] != "interrupted":
                raise ConflictError("run_not_dismissable")
            if not await asyncio.to_thread(self.conversations.has_assistant, sid, rid):
                record = await asyncio.to_thread(
                    self.conversations.append_assistant,
                    sid,
                    run_id=rid,
                    status="cancelled",
                    content=[
                        {"type": "text", "text": "The unfinished run was dismissed."}
                    ],
                    error=None,
                )
                self.hub.emit(sid, message_appended_event(sid, record))
            await asyncio.to_thread(self.runs.finish, rid, "cancelled")
            await self.saver.adelete_thread(rid)
        self.hub.emit(sid, run_status_event(sid, rid, "cancelled"))
        return {"status": "cancelled"}

    async def edit(self, *, session_id: UUID, message_id: UUID, text: str, revision: int) -> dict:
        sid = str(session_id)
        run = await asyncio.to_thread(self.runs.get_by_message_id, sid, str(message_id))
        if not run:
            raise NotFoundError("message_not_found")
        return await self._restart(sid, run["run_id"], text=text, revision=revision)

    async def resume(self, *, session_id: UUID, run_id: UUID) -> dict:
        return await self._restart(str(session_id), str(run_id))

    async def decide(
        self,
        *,
        session_id: UUID,
        run_id: UUID,
        interrupt_id: str,
        decision: str,
    ) -> dict:
        """Resume one approval interrupt after validating its checkpoint ID."""

        if decision not in {"approve", "reject"}:
            raise ConflictError("invalid_approval_decision")
        sid, rid = str(session_id), str(run_id)
        async with self._lock(sid):
            run = await asyncio.to_thread(self.runs.get, rid)
            if run is None or run["session_id"] != sid:
                raise NotFoundError("run_not_found")
            if run["status"] != "interrupted":
                raise ConflictError("run_not_approvable")
            task = self._tasks.get(sid)
            if task is not None and not task.done():
                raise ConflictError("run_busy")
            snapshot = await self.graph.aget_state(
                {"configurable": {"thread_id": rid}}
            )
            interrupt = next(
                (
                    item
                    for item in snapshot.interrupts
                    if str(getattr(item, "id", "")) == interrupt_id
                ),
                None,
            )
            if interrupt is None:
                raise ConflictError("interrupt_not_found")
            interrupt_value = getattr(interrupt, "value", None)
            if not isinstance(interrupt_value, dict) or interrupt_value.get(
                "type"
            ) != "tool_approval":
                raise ConflictError("approval_required")
            session = await asyncio.to_thread(self.sessions.get, sid)
            if session is None:
                raise NotFoundError("session_not_found")
            if session.get("deletion_state") == "deleting":
                raise ConflictError("session_deleting")
            claimed = await asyncio.to_thread(self.runs.claim_resume, rid)
            if claimed is None:
                raise ConflictError("run_not_approvable")
            self._cancel[rid] = asyncio.Event()
            self._tasks[sid] = asyncio.create_task(
                self._execute(session, claimed, resume=decision)
            )
        self.hub.emit(sid, run_status_event(sid, rid, "running"))
        return {"run_id": rid, "status": "running"}

    async def _restart(
        self, sid: str, rid: str, *, text: str | None = None, revision: int | None = None
    ) -> dict:
        async with self._lock(sid):
            run = await asyncio.to_thread(self.runs.get, rid)
            if run is None or run["session_id"] != sid:
                raise NotFoundError("run_not_found")
            regenerating = text is not None or run["status"] == "cancelled"
            if not regenerating and run["status"] != "interrupted":
                raise ConflictError("run_not_resumable")
            if not regenerating and run["status"] == "interrupted":
                snapshot = await self.graph.aget_state(
                    {"configurable": {"thread_id": rid}}
                )
                if getattr(snapshot, "interrupts", ()):
                    raise ConflictError("approval_required")
            task = self._tasks.get(sid)
            if task is not None:
                raise ConflictError("run_busy")
            session = await asyncio.to_thread(self.sessions.get, sid)
            if session is None:
                raise NotFoundError("session_not_found")
            if session.get("deletion_state") == "deleting":
                raise ConflictError("session_deleting")
            if regenerating:
                if await asyncio.to_thread(self.runs.get_open, sid):
                    raise ConflictError("run_open")
                if revision is not None and revision != await asyncio.to_thread(self.conversations.last_seq, sid):
                    raise ConflictError("conversation_changed")
                await self.saver.adelete_thread(rid)
            claim = self.runs.claim_edit if text is not None else self.runs.claim_resume
            claimed = await asyncio.to_thread(claim, rid)
            if claimed is None:
                raise ConflictError("run_not_resumable")
            if regenerating:
                try:
                    question, removed = await asyncio.to_thread(
                        self.conversations.truncate_after_question, sid, run["user_message_id"], rid, text=text
                    )
                except Exception:
                    await asyncio.to_thread(self.runs.finish, rid, run["status"], run.get("error_code"))
                    raise
                try:
                    deleted = await asyncio.to_thread(self.runs.remove_turns, sid, removed)
                    for old_id in deleted:
                        await self.saver.adelete_thread(old_id)
                except Exception:
                    logger.exception("[run] discarded turn cleanup failed session_id=%s", sid)
                self.hub.emit(sid, {
                    "type": "message.replaced", "session_id": sid,
                    "message": question, "run_id": rid,
                })
            self._cancel[rid] = asyncio.Event()
            self._tasks[sid] = asyncio.create_task(self._execute(session, claimed))
        self.hub.emit(sid, run_status_event(sid, rid, "running"))
        return {"run_id": rid, "status": "running"}

    async def delete_session(self, session_id: UUID) -> None:
        sid = str(session_id)
        async with self._lock(sid):
            if sid in self._stopping:
                raise ConflictError("session_deleting")
            if await asyncio.to_thread(self.sessions.prepare_delete, sid) is None:
                raise NotFoundError("session_not_found")
            self._stopping.add(sid)
        try:
            await self.stop_session(sid)
            await asyncio.to_thread(self.sessions.delete, sid)
            self.hub.remove_session(sid)
        finally:
            self._stopping.discard(sid)

    async def stop_session(self, session_id: str) -> None:
        pending = await asyncio.to_thread(self.runs.get_open, session_id)
        task = self._tasks.get(session_id)
        if task is not None:
            if pending is not None:
                execution = self._executions.get(pending["run_id"])
                if execution is not None:
                    execution.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if pending is not None:
            await self.saver.adelete_thread(pending["run_id"])
        await asyncio.to_thread(self.conversations.delete_session, session_id)

    async def snapshot(self, session_id: str, after_seq: int = 0) -> dict:
        session = await asyncio.to_thread(self.sessions.get, session_id)
        if session is None:
            raise NotFoundError("session_not_found")
        records = await asyncio.to_thread(
            self.conversations.records, session_id, after_seq
        )
        revision = await asyncio.to_thread(self.conversations.last_seq, session_id)
        open_run = await asyncio.to_thread(self.runs.get_open, session_id)
        active_run = None
        if open_run is not None:
            run_id = open_run["run_id"]
            status = open_run["status"]
            signal = self._cancel.get(run_id)
            if status == "running" and signal is not None and signal.is_set():
                status = "cancelling"
            active_run = {"run_id": run_id, "status": status}
            if status == "interrupted":
                try:
                    snapshot = await self.graph.aget_state(
                        {"configurable": {"thread_id": run_id}}
                    )
                    interruption = _snapshot_interrupt(snapshot)
                except Exception:
                    logger.exception("[run] interrupt snapshot failed run_id=%s", run_id)
                    interruption = None
                if interruption is not None:
                    active_run["interrupt"] = interruption
                    active_run["approval"] = interruption
        return {
            "type": "session.snapshot",
            "session_id": session_id,
            "revision": revision,
            "messages": records,
            "active_run": active_run,
        }

    async def reconcile(self) -> None:
        for session_id in await asyncio.to_thread(self.conversations.session_ids):
            await asyncio.to_thread(self.conversations.repair_tail, session_id)

        sessions = {
            item["session_id"]: item
            for item in await asyncio.to_thread(self.sessions.list)
        }
        for session_id in await asyncio.to_thread(self.conversations.session_ids):
            session = sessions.get(session_id)
            if session is None:
                continue
            tail = await asyncio.to_thread(self.conversations.tail, session_id)
            if tail is None or tail["role"] != "user":
                continue
            existing = await asyncio.to_thread(
                self.runs.get_by_message_id, session_id, tail["message_id"]
            )
            if existing is None:
                await asyncio.to_thread(
                    self.runs.recover_row,
                    session_id=session_id,
                    user_message_id=tail["message_id"],
                    model=session["model"],
                    agent_type=session["agent_type"],
                )

        for status in ("running", "interrupted"):
            for run in await asyncio.to_thread(self.runs.list_by_status, status):
                record = await asyncio.to_thread(
                    self.conversations.assistant_record,
                    run["session_id"],
                    run["run_id"],
                )
                if record is not None:
                    await asyncio.to_thread(
                        self.runs.finish,
                        run["run_id"],
                        _run_status(record["status"]),
                        (record.get("error") or {}).get("code"),
                    )
                elif status == "running":
                    await asyncio.to_thread(self.runs.mark_interrupted, run["run_id"])

        for status in ("completed", "failed", "cancelled"):
            runs = await asyncio.to_thread(self.runs.list_by_status, status)
            for run in runs:
                await self.saver.adelete_thread(run["run_id"])

    async def shutdown(self) -> None:
        self._shutting_down = True
        tasks = list(self._tasks.values())
        for run_id, execution in self._executions.items():
            if not self._cancel[run_id].is_set():
                execution.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


def build_content(result: dict) -> list[dict]:
    content = [{"type": "text", "text": result.get("text", "")}]
    sources = dedupe_sources(result.get("sources") or [])
    if sources:
        content.append({"type": "sources", "sources": sources})
    return content


def _run_status(status: str) -> str:
    return "completed" if status in ("complete", "partial") else status


def _interrupt_payload(result: dict) -> dict | None:
    interrupts = result.get("__interrupt__") or []
    if not interrupts:
        return None
    item = interrupts[0]
    value = getattr(item, "value", None)
    payload = {"interrupt_id": str(getattr(item, "id", "")), "value": value}
    return payload


def _snapshot_interrupt(snapshot) -> dict | None:
    interrupts = getattr(snapshot, "interrupts", ()) or ()
    if not interrupts:
        return None
    item = interrupts[0]
    return {"interrupt_id": str(getattr(item, "id", "")), "value": getattr(item, "value", None)}
