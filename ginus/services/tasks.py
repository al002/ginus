"""Serialize task changes and launch each invocation in a fresh session."""

import asyncio
import logging
from collections.abc import Callable
from typing import Literal, TypedDict
from uuid import UUID, uuid4
from weakref import WeakValueDictionary

from ginus.errors import AppError, NotFoundError
from ginus.persistence.app_db.tasks import TaskRepository
from ginus.persistence.records import Task
from ginus.services.agent import AgentService
from ginus.services.sessions import SessionService
from ginus.services.task_schedule import TaskConfig

logger = logging.getLogger("ginus")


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
            return await self._launch(task)

    async def _launch(self, task: Task) -> LaunchAccepted:
        # A cancelled caller must keep the task lock until the worker threads
        # and the launch record have finished, even on repeated cancellation.
        launch = asyncio.create_task(self._submit_first(task))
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

    async def _submit_first(self, task: Task) -> LaunchAccepted:
        sid = uuid4()
        created = False

        def create_session() -> dict:
            nonlocal created
            result = self.sessions.create(
                session_id=sid,
                provider_id=UUID(task["provider_id"]),
                title=task["name"],
                task_id=UUID(task["task_id"]),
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
