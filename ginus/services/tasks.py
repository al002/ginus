"""Serialize task changes and launch each invocation in a fresh session."""

import asyncio
import base64
import json
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Literal, TypedDict
from uuid import UUID, uuid4
from weakref import WeakValueDictionary

from ginus.errors import AppError, InvalidError, NotFoundError
from ginus.persistence.app_db.tasks import TaskRepository
from ginus.persistence.records import Task
from ginus.services.agent import AgentService
from ginus.services.sessions import SessionService
from ginus.services.task_schedule import TaskConfig

logger = logging.getLogger("ginus")


class HistoryPage(TypedDict):
    items: list[dict]
    next_cursor: str | None


def encode_cursor(task_id: str, created_at: str, session_id: str) -> str:
    raw = json.dumps([task_id, created_at, session_id], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode("ascii")


def decode_cursor(cursor: str, *, task_id: str) -> tuple[str, str]:
    try:
        if not isinstance(cursor, str) or not 1 <= len(cursor) <= 512:
            raise ValueError
        raw = base64.b64decode(cursor, altchars=b"-_", validate=True)
        if base64.urlsafe_b64encode(raw).decode("ascii") != cursor:
            raise ValueError
        match json.loads(raw.decode("utf-8")):
            case [str(owner), str(created_at), str(sid)]:
                if (
                    owner != task_id
                    or str(UUID(owner)) != owner
                    or str(UUID(sid)) != sid
                ):
                    raise ValueError
                if datetime.fromisoformat(created_at).tzinfo is None:
                    raise ValueError
                return created_at, sid
            case _:
                raise ValueError
    except (ValueError, TypeError, UnicodeError, OverflowError):
        raise InvalidError("invalid_cursor") from None


class LaunchAccepted(TypedDict):
    session_id: str
    run_id: str
    user_message_id: str
    status: Literal["running"]


class TaskLaunchError(AppError):
    def __init__(
        self,
        code: str,
        *,
        status_code: int,
        session_id: UUID | None,
        retryable: bool = False,
    ) -> None:
        super().__init__(code, retryable=retryable)
        self.status_code = status_code
        self.session_id = session_id


def launch_error_code(error: Exception) -> str:
    if isinstance(error, AppError) and error.code in {
        "provider_not_found",
        "provider_disabled",
        "model_not_found",
        "model_disabled",
        "workspace_unavailable",
        "workspace_conflict",
        "workspace_root_conflict",
        "workspace_not_found",
        "workspace_in_use",
        "session_id_conflict",
        "session_workspace_missing",
        "session_not_found",
        "session_deleting",
        "run_busy",
        "run_open",
        "service_not_ready",
    }:
        return error.code
    return "task_launch_failed"


class TaskService:
    def __init__(
        self,
        repository: TaskRepository,
        sessions: SessionService,
        agent: AgentService,
        *,
        wake: Callable[[], None],
    ) -> None:
        self.repository = repository
        self.sessions = sessions
        self.agent = agent
        self._wake = wake
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    def _lock(self, task_id: str) -> asyncio.Lock:
        return self._locks.setdefault(task_id, asyncio.Lock())

    def list_tasks(self) -> list[Task]:
        return self.repository.list()

    def get_task(self, task_id: UUID) -> Task:
        task = self.repository.get(str(task_id))
        if task is None:
            raise NotFoundError("task_not_found")
        return task

    async def history(
        self, task_id: UUID, *, cursor: str | None = None, limit: int = 20
    ) -> HistoryPage:
        await asyncio.to_thread(self.get_task, task_id)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidError("invalid_limit")
        key = str(task_id)
        before = decode_cursor(cursor, task_id=key) if cursor is not None else None
        page = await asyncio.to_thread(
            self.agent.sessions.list_for_task, key, before=before, take=limit + 1
        )
        next_cursor = None
        if len(page) > limit:
            page = page[:limit]
            last = page[-1]
            next_cursor = encode_cursor(key, last["created_at"], last["session_id"])
        return HistoryPage(
            items=await self.agent.summarize_sessions(page), next_cursor=next_cursor
        )

    async def create(self, values: TaskConfig) -> Task:
        task = await asyncio.to_thread(self.repository.create, values)
        self._wake()
        return task

    async def replace(self, task_id: UUID, values: TaskConfig) -> Task:
        key = str(task_id)
        async with self._lock(key):
            task = await asyncio.to_thread(self.repository.replace, key, values)
            if task is None:
                raise NotFoundError("task_not_found")
            self._wake()
            return task

    async def set_enabled(self, task_id: UUID, enabled: bool) -> Task:
        key = str(task_id)
        async with self._lock(key):
            task = await asyncio.to_thread(self.repository.set_enabled, key, enabled)
            if task is None:
                raise NotFoundError("task_not_found")
            self._wake()
            return task

    async def delete(self, task_id: UUID) -> None:
        key = str(task_id)
        async with self._lock(key):
            if not await asyncio.to_thread(self.repository.delete, key):
                raise NotFoundError("task_not_found")
            self._wake()

    async def run_now(self, task_id: UUID) -> LaunchAccepted:
        async with self._lock(str(task_id)):
            task = await asyncio.to_thread(self.get_task, task_id)
            return await self._launch(task, source="manual")

    async def run_due(self, task_id: UUID, observed: str) -> LaunchAccepted | None:
        key = str(task_id)
        async with self._lock(key):
            if not self.agent.scheduler.can_start_scheduled():
                return None
            task = await asyncio.to_thread(
                self.repository.claim_due, key, observed=observed
            )
            if task is None:
                return None
            return await self._launch(task, source="schedule")

    async def _launch(
        self, task: Task, *, source: Literal["manual", "schedule"]
    ) -> LaunchAccepted:
        # A cancelled caller must keep the task lock until the worker threads
        # and the launch record have finished, even on repeated cancellation.
        launch = asyncio.create_task(self._submit_first(task, source=source))
        try:
            return await asyncio.shield(launch)
        except asyncio.CancelledError:
            while not launch.done():
                try:
                    await asyncio.wait({launch})
                except asyncio.CancelledError:
                    continue
            if not launch.cancelled():
                launch.exception()
            raise

    async def _submit_first(
        self, task: Task, *, source: Literal["manual", "schedule"]
    ) -> LaunchAccepted:
        sid = uuid4()
        created = False

        def create_session() -> dict:
            nonlocal created
            result = self.sessions.create(
                session_id=sid,
                provider_id=UUID(task["provider_id"]),
                title=task["name"],
                task_id=UUID(task["task_id"]),
                task_run_source=source,
                model=task["model"],
                agent_type=task["agent_type"],
            )
            created = True
            return result

        try:
            result = await self.agent.submit_first(
                session_id=sid, text=task["prompt"], create_session=create_session
            )
        except Exception as error:  # noqa: BLE001 - sanitize all pre-acceptance failures
            code = launch_error_code(error)
            await self._record_launch(task["task_id"], code)
            known = isinstance(error, AppError) and code != "task_launch_failed"
            raise TaskLaunchError(
                code,
                status_code=error.status_code if known else 500,
                session_id=sid if created else None,
                retryable=known and error.retryable,
            ) from None

        await self._record_launch(task["task_id"], None)
        return LaunchAccepted(
            session_id=str(sid),
            run_id=result["run_id"],
            user_message_id=result["user_message_id"],
            status="running",
        )

    async def _record_launch(self, task_id: str, code: str | None) -> None:
        try:
            await asyncio.to_thread(self.repository.record_launch, task_id, code)
        except Exception:  # noqa: BLE001 - preserve the launch outcome
            logger.warning("[task] record_launch_failed task_id=%s", task_id)
