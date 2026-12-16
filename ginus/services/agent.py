"""Execution service for message turns.

The service owns the short per-session critical sections and keeps graph
execution outside those locks.  Persistence and graph implementations are
injected so the service can be exercised with small fakes.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal, NotRequired, TypedDict
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from ginus.agent.budget import Limits
from ginus.agent.events import (
    EventHub,
    RunEmitter,
    message_appended_event,
    run_status_event,
)
from ginus.agent.factory import RunAssemblyError, RunFactory
from ginus.agent.nodes.finalize import (
    failed_result,
)
from ginus.agent.state import DisplayStatus
from ginus.agent.writes import WriteOutcomes
from ginus.errors import ConflictError, NotFoundError
from ginus.persistence.app_db.runs import RunRepository
from ginus.persistence.app_db.sessions import SessionRepository
from ginus.persistence.app_db.workspaces import WorkspaceRepository
from ginus.persistence.conversations import ConversationStore
from ginus.persistence.records import Run, RunSummary, Session
from ginus.services.approval import (
    ApprovalAnswer,
    ApprovalStateChanged,
    ApprovalView,
    parse_approval,
    validate_approval,
)
from ginus.services.execution import GraphExecutor
from ginus.services.publication import ResultPublisher, build_content
from ginus.services.recovery import reconcile
from ginus.services.scheduler import RunScheduler

__all__ = ["AgentService", "build_content"]

logger = logging.getLogger("ginus")


class RunView(TypedDict):
    display_status: DisplayStatus
    allowed_actions: list[str]
    reason_code: NotRequired[str]
    approval: NotRequired[ApprovalView]


def _approval_view(approval: ApprovalView, expired: bool, *, detail: bool) -> RunView:
    actions = (
        ["reject", "run.dismiss"] if expired else ["approve", "reject", "run.dismiss"]
    )
    view = RunView(display_status="waiting_approval", allowed_actions=actions)
    if detail:
        view["approval"] = approval
    if expired:
        view["reason_code"] = "approval_expired"
    return view


class AgentService:
    def __init__(
        self,
        *,
        graph: CompiledStateGraph,
        saver: BaseCheckpointSaver,
        hub: EventHub,
        conversations: ConversationStore,
        runs: RunRepository,
        sessions: SessionRepository,
        workspaces: WorkspaceRepository,
        factory: RunFactory,
        limits: Limits,
        max_concurrent_runs: int = 2,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.clock = clock
        self.graph = graph
        self.saver = saver
        self.hub = hub
        self.conversations = conversations
        self.runs = runs
        self.sessions = sessions
        self.scheduler = RunScheduler(max_concurrent_runs)
        self.executor = GraphExecutor(
            graph, saver, factory, workspaces, conversations, limits
        )
        self.publisher = ResultPublisher(
            graph, saver, hub, conversations, runs, sessions, self._lock
        )
        self._tasks = self.scheduler.tasks
        self._cancel = self.scheduler.cancel
        self._snapshot_capacity = asyncio.Semaphore(4)

    def _lock(self, session_id: str) -> asyncio.Lock:
        return self.scheduler.lock(session_id)

    async def display_status(self, run: RunSummary | None) -> DisplayStatus:
        return (await self.run_view(run, detail=False))["display_status"]

    async def run_view(self, run: RunSummary | None, *, detail: bool) -> RunView:
        if run is None:
            return RunView(display_status="idle", allowed_actions=[])
        status = run["status"]
        if status == "running":
            signal = self._cancel.get(run["run_id"])
            display: DisplayStatus = (
                "cancelling" if signal is not None and signal.is_set() else "running"
            )
            return RunView(
                display_status=display,
                allowed_actions=["run.cancel"] if display == "running" else [],
            )
        if status in {"completed", "failed", "cancelled"}:
            return RunView(
                display_status=status,
                allowed_actions=[],
            )
        if status != "interrupted":
            return RunView(
                display_status="interrupted",
                allowed_actions=["run.dismiss"],
                reason_code="run_state_changed",
            )
        try:
            async with self._snapshot_capacity:
                snapshot = await self.graph.aget_state(
                    {"configurable": {"thread_id": run["run_id"]}}
                )
        except Exception:  # noqa: BLE001 - a broken snapshot cannot authorize actions
            logger.warning("[run] snapshot_unavailable run_id=%s", run["run_id"])
            return RunView(
                display_status="interrupted",
                allowed_actions=["run.dismiss"],
                reason_code="snapshot_unavailable",
            )
        state = getattr(snapshot, "values", {})
        if (
            snapshot is None
            or not isinstance(state, dict)
            or any(
                key in state and state[key] != run[key]
                for key in ("session_id", "run_id")
            )
        ):
            return RunView(
                display_status="interrupted",
                allowed_actions=["run.dismiss"],
                reason_code="run_state_changed",
            )
        parsed = parse_approval(snapshot, detail=detail, now=self.clock())
        if parsed is not None:
            approval, expired = parsed
            return _approval_view(approval, expired, detail=detail)
        if (
            getattr(snapshot, "interrupts", ())
            or state.get("pending_approval") is not None
            or "approval_gate" in (getattr(snapshot, "next", ()) or ())
        ):
            return RunView(
                display_status="interrupted",
                allowed_actions=["run.dismiss"],
                reason_code="run_state_changed",
            )
        return RunView(
            display_status="interrupted", allowed_actions=["run.resume", "run.dismiss"]
        )

    async def summarize_sessions(self, sessions: list[Session]) -> list[dict]:
        runs = await asyncio.to_thread(
            self.runs.latest_by_session, [s["session_id"] for s in sessions]
        )

        async def summarize(session: Session) -> dict:
            run = runs.get(session["session_id"])
            display = await self.display_status(run)
            return {**session, "display_status": display}

        return await asyncio.gather(*(summarize(session) for session in sessions))

    async def submit(self, *, session_id: UUID, text: str) -> dict:
        sid = str(session_id)
        async with self._lock(sid):
            session = await asyncio.to_thread(self.sessions.get, sid)
            if session is None:
                raise NotFoundError("session_not_found")
            user, run = await self._submit_locked(session=session, text=text)
        return self._announce_submission(sid, user, run)

    async def submit_first(
        self, *, session_id: UUID, text: str, create_session: Callable[[], dict]
    ) -> dict:
        sid = str(session_id)
        async with self._lock(sid):
            created = await asyncio.to_thread(create_session)
            user, run = await self._submit_locked(session=created["session"], text=text)
        return self._announce_submission(sid, user, run)

    async def _submit_locked(self, *, session: Session, text: str) -> tuple[dict, Run]:
        sid = session["session_id"]
        if session.get("deletion_state") == "deleting":
            raise ConflictError("session_deleting")
        if sid in self._tasks:
            raise ConflictError("run_busy")
        if await asyncio.to_thread(self.runs.get_open, sid) is not None:
            raise ConflictError("run_open")

        user = await asyncio.to_thread(
            self.conversations.append_user,
            sid,
            text=text,
            agent_type=session["agent_type"],
        )
        try:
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
            execution = self._execute(session, run)
            try:
                self.scheduler.start(sid, run["run_id"], execution)
            except Exception:
                execution.close()
                raise
        except Exception:
            try:
                await self._repair_submission(session, user["message_id"])
            except Exception:  # noqa: BLE001 - preserve the original failure
                logger.error("[run] submission_repair_failed session_id=%s", sid)
            raise
        return user, run

    async def _repair_submission(self, session: Session, user_message_id: str) -> None:
        sid = session["session_id"]
        run = await asyncio.to_thread(self.runs.get_by_message_id, sid, user_message_id)
        if run is None:
            await asyncio.to_thread(
                self.runs.recover_row,
                session_id=sid,
                user_message_id=user_message_id,
                model=session["model"],
                agent_type=session["agent_type"],
            )
        elif run["status"] == "running":
            await asyncio.to_thread(self.runs.mark_interrupted, run["run_id"])

    def _announce_submission(self, sid: str, user: dict, run: Run) -> dict:
        try:
            self.hub.emit(sid, message_appended_event(sid, user))
            self.hub.emit(sid, run_status_event(sid, run["run_id"], "running"))
        except Exception:  # noqa: BLE001 - the run is already scheduled
            logger.warning(
                "[run] submission_notification_failed run_id=%s", run["run_id"]
            )
        return {
            "run_id": run["run_id"],
            "user_message_id": user["message_id"],
            "status": "running",
        }

    async def _execute(
        self, session: Session, run: Run, *, resume: ApprovalAnswer | None = None
    ) -> None:
        sid = run["session_id"]
        run_id = run["run_id"]
        emitter = RunEmitter(self.hub, sid, run_id)
        execution = None
        signal = None
        try:
            signal = self._cancel[run_id]
            if sid in self.scheduler.stopping or (
                self.scheduler.shutting_down and not signal.is_set()
            ):
                return
            try:
                if signal.is_set():
                    raise asyncio.CancelledError
                execution = asyncio.create_task(
                    self._execute_graph(session, run, emitter, resume=resume)
                )
                self.scheduler.executions[run_id] = execution
                try:
                    result, checkpointed, interruption = await execution
                except ApprovalStateChanged as error:
                    await self._publish_interruption(sid, run, reason_code=error.code)
                    return
                except RunAssemblyError:
                    if resume is None:
                        raise
                    await self._publish_interruption(
                        sid, run, reason_code="run_state_changed"
                    )
                    return
                if signal.is_set():
                    raise asyncio.CancelledError
                if interruption is not None:
                    await self._publish_interruption(sid, run, interruption)
                    return
                if result is None:
                    await self._publish_interruption(
                        sid, run, reason_code="run_state_changed"
                    )
                    return
            except asyncio.CancelledError:
                if sid in self.scheduler.stopping or (
                    self.scheduler.shutting_down and not signal.is_set()
                ):
                    raise
                result = self._cancelled_result(emitter)
                checkpointed = False
            except RunAssemblyError as error:
                result = failed_result(error.code, retryable=error.retryable)
                checkpointed = False
            except Exception:
                logger.exception("[run] unhandled failure run_id=%s", run_id)
                result = failed_result("internal_error")
                checkpointed = False
            finally:
                if self.scheduler.executions.get(run_id) is execution:
                    self.scheduler.executions.pop(run_id, None)

            publication = asyncio.create_task(
                self.publisher.publish_result(sid, run, result, checkpointed)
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
        self,
        session: Session,
        run: Run,
        emitter: RunEmitter,
        *,
        resume: ApprovalAnswer | None = None,
    ) -> tuple[dict | None, bool, ApprovalView | None]:
        emitter.status("queued")
        async with self.scheduler.capacity:
            emitter.status("running")
            if resume:
                current = await asyncio.to_thread(self.sessions.get, run["session_id"])
                if not current or current.get("deletion_state") != "active":
                    raise ApprovalStateChanged()
                session = current
            return await self.executor.execute(
                session, run, emitter, cancel=self._cancel[run["run_id"]], resume=resume
            )

    async def _publish_interruption(
        self,
        sid: str,
        run: Run,
        interruption: ApprovalView | None = None,
        *,
        reason_code: str | None = None,
    ) -> None:
        rid = run["run_id"]
        async with self._lock(sid):
            if (
                self._tasks.get(sid) is not asyncio.current_task()
                or sid in self.scheduler.stopping
            ):
                return
            if self._cancel[rid].is_set():
                raise asyncio.CancelledError
            if not await asyncio.to_thread(self.runs.mark_interrupted, rid):
                return
            self._tasks.pop(sid)
            self.scheduler.executions.pop(rid, None)
            self._cancel.pop(rid)
            if interruption:
                expired = (
                    datetime.fromisoformat(interruption["value"]["expires_at"])
                    <= self.clock()
                )
                view = _approval_view(interruption, expired, detail=True)
            else:
                view = RunView(
                    display_status="interrupted",
                    allowed_actions=["run.dismiss"],
                    reason_code=reason_code or "run_state_changed",
                )
            self.hub.emit(sid, run_status_event(sid, rid, "interrupted", **view))

    async def cancel(self, *, session_id: UUID, run_id: UUID) -> dict:
        sid, rid = str(session_id), str(run_id)
        async with self._lock(sid):
            run = await asyncio.to_thread(self.runs.get, rid)
            if run is None or run["session_id"] != sid:
                raise NotFoundError("run_not_found")
            signal = self._cancel.get(rid)
            if run["status"] != "running" or signal is None:
                raise ConflictError("run_not_cancellable")
            if not signal.is_set():
                signal.set()
                execution = self.scheduler.executions.get(rid)
                if execution is not None and not execution.done():
                    execution.cancel()
                self.hub.emit(sid, run_status_event(sid, rid, "cancelling"))
            return {"status": "cancelling"}

    @staticmethod
    def _cancelled_result(emitter: RunEmitter) -> dict:
        return emitter.writes.stopped(emitter.streamed_text)

    async def dismiss(self, *, session_id: UUID, run_id: UUID) -> dict:
        sid, rid = str(session_id), str(run_id)
        async with self._lock(sid):
            if sid in self.scheduler.stopping:
                raise ConflictError("session_deleting")
            run = await asyncio.to_thread(self.runs.get, rid)
            if run is None or run["session_id"] != sid:
                raise NotFoundError("run_not_found")
            if run["status"] != "interrupted" or sid in self._tasks:
                raise ConflictError("run_not_dismissable")
            writes = WriteOutcomes()
            try:
                snapshot = await self.graph.aget_state(
                    {"configurable": {"thread_id": rid}}
                )
            except Exception:  # noqa: BLE001 - dismissal must tolerate unreadable checkpoints
                logger.warning("Could not load dismissed checkpoint %s", rid)
            else:
                values = getattr(snapshot, "values", None)
                if (
                    isinstance(values, dict)
                    and values.get("run_id") == rid
                    and values.get("session_id") == sid
                ):
                    writes.restore(values)
            result = writes.stopped("The unfinished run was dismissed.")
            if not await asyncio.to_thread(self.conversations.has_assistant, sid, rid):
                record = await asyncio.to_thread(
                    self.conversations.append_assistant,
                    sid,
                    run_id=rid,
                    status=result["status"],
                    content=build_content(result),
                    error=result["error"],
                )
                self.hub.emit(sid, message_appended_event(sid, record))
            status = result["status"]
            await asyncio.to_thread(
                self.runs.finish, rid, status, (result["error"] or {}).get("code")
            )
            await self.saver.adelete_thread(rid)
        self.hub.emit(sid, run_status_event(sid, rid, status))
        return {"status": status}

    async def edit(
        self, *, session_id: UUID, message_id: UUID, text: str, revision: int
    ) -> dict:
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
        decision: Literal["approve", "reject"],
    ) -> dict:
        """Resume one approval interrupt after validating its checkpoint ID."""

        if decision not in {"approve", "reject"}:
            raise ConflictError("invalid_approval_decision")
        sid, rid = str(session_id), str(run_id)
        async with self._lock(sid):
            run = await asyncio.to_thread(self.runs.get, rid)
            if run is None or run["session_id"] != sid:
                raise NotFoundError("run_not_found")
            if (
                run["status"] != "interrupted"
                or sid in self._tasks
                or rid in self.scheduler.executions
            ):
                raise ConflictError("run_not_approvable")
            session = await asyncio.to_thread(self.sessions.get, sid)
            if session is None:
                raise NotFoundError("session_not_found")
            if sid in self.scheduler.stopping or session["deletion_state"] != "active":
                raise ConflictError("session_deleting")
            pending = await validate_approval(
                self.graph, rid, interrupt_id, session_id=sid
            )
            if decision == "approve" and self.clock() >= datetime.fromisoformat(
                pending["expires_at"]
            ):
                raise ConflictError("approval_expired")
            claimed = await asyncio.to_thread(
                self.runs.claim_decision, session_id=sid, run_id=rid
            )
            if claimed is None:
                raise ConflictError("run_not_approvable")
            answer = ApprovalAnswer(interrupt_id, decision, pending)
            execution = self._execute(session, claimed, resume=answer)
            try:
                self.scheduler.start(sid, rid, execution)
            except Exception:
                execution.close()
                await asyncio.to_thread(self.runs.mark_interrupted, rid)
                raise
        self.hub.emit(sid, run_status_event(sid, rid, "running"))
        return {"run_id": rid, "status": "running"}

    async def _restart(
        self,
        sid: str,
        rid: str,
        *,
        text: str | None = None,
        revision: int | None = None,
    ) -> dict:
        async with self._lock(sid):
            run = await asyncio.to_thread(self.runs.get, rid)
            if run is None or run["session_id"] != sid:
                raise NotFoundError("run_not_found")
            regenerating = text is not None or run["status"] == "cancelled"
            if not regenerating and run["status"] != "interrupted":
                raise ConflictError("run_not_resumable")
            if not regenerating:
                view = await self.run_view(run, detail=False)
                if view["display_status"] == "waiting_approval":
                    raise ConflictError("approval_required")
                if "run.resume" not in view["allowed_actions"]:
                    raise ConflictError(view.get("reason_code", "run_not_resumable"))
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
                if revision is not None and revision != await asyncio.to_thread(
                    self.conversations.last_seq, sid
                ):
                    raise ConflictError("conversation_changed")
                await self.saver.adelete_thread(rid)
            claim = self.runs.claim_edit if text is not None else self.runs.claim_resume
            claimed = await asyncio.to_thread(claim, rid)
            if claimed is None:
                raise ConflictError("run_not_resumable")
            if regenerating:
                try:
                    question, removed = await asyncio.to_thread(
                        self.conversations.truncate_after_question,
                        sid,
                        run["user_message_id"],
                        rid,
                        text=text,
                    )
                except Exception:
                    await asyncio.to_thread(
                        self.runs.finish, rid, run["status"], run.get("error_code")
                    )
                    raise
                try:
                    deleted = await asyncio.to_thread(
                        self.runs.remove_turns, sid, removed
                    )
                    for old_id in deleted:
                        await self.saver.adelete_thread(old_id)
                except Exception:
                    logger.exception(
                        "[run] discarded turn cleanup failed session_id=%s", sid
                    )
                self.hub.emit(
                    sid,
                    {
                        "type": "message.replaced",
                        "session_id": sid,
                        "message": question,
                        "run_id": rid,
                    },
                )
            self.scheduler.start(sid, rid, self._execute(session, claimed))
        self.hub.emit(sid, run_status_event(sid, rid, "running"))
        return {"run_id": rid, "status": "running"}

    async def update_session(self, session_id: UUID, changes: dict) -> Session:
        sid = str(session_id)
        async with self._lock(sid):
            session = await asyncio.to_thread(self.sessions.update, sid, changes)
            if session is None:
                raise NotFoundError("session_not_found")
            return session

    async def delete_session(self, session_id: UUID) -> None:
        sid = str(session_id)
        async with self._lock(sid):
            if sid in self.scheduler.stopping:
                raise ConflictError("session_deleting")
            if await asyncio.to_thread(self.sessions.prepare_delete, sid) is None:
                raise NotFoundError("session_not_found")
            self.scheduler.stopping.add(sid)
        try:
            await self.stop_session(sid)
            await asyncio.to_thread(self.sessions.delete, sid)
            self.hub.remove_session(sid)
        finally:
            self.scheduler.stopping.discard(sid)

    async def stop_session(self, session_id: str) -> None:
        pending = await asyncio.to_thread(self.runs.get_open, session_id)
        task = self._tasks.get(session_id)
        if task is not None:
            if pending is not None:
                execution = self.scheduler.executions.get(pending["run_id"])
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
        if open_run is not None and open_run["status"] in {"running", "interrupted"}:
            active_run = {
                "run_id": open_run["run_id"],
                "status": open_run["status"],
                **(await self.run_view(open_run, detail=True)),
            }
            if active_run["display_status"] == "cancelling":
                active_run["status"] = "cancelling"
            if "approval" in active_run:
                active_run["interrupt"] = active_run["approval"]
        return {
            "type": "session.snapshot",
            "session_id": session_id,
            "revision": revision,
            "messages": records,
            "active_run": active_run,
        }

    async def reconcile(self) -> None:
        await reconcile(self.conversations, self.sessions, self.runs, self.saver)

    async def shutdown(self) -> None:
        await self.scheduler.shutdown()

    async def publish(self, sid: str, run: Run, result: dict) -> None:
        await self.publisher.publish(sid, run, result)
