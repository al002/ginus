"""Launch due tasks sequentially while the local service has capacity."""

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from ginus.persistence.app_db.tasks import TaskRepository
from ginus.services.tasks import TaskService

logger = logging.getLogger("ginus")


class TaskScheduler:
    def __init__(
        self,
        service: TaskService,
        repository: TaskRepository,
        *,
        clock: Callable[[], datetime],
        wake: asyncio.Event,
        interval_s: float = 5.0,
        batch_size: int = 50,
    ):
        self.service = service
        self.repository = repository
        self.clock = clock
        self.wake = wake
        self.interval_s = interval_s
        self.batch_size = batch_size
        self._stopping = False
        self._worker: asyncio.Task | None = None

    def start(self) -> None:
        if self._worker is None:
            self._worker = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stopping = True
        self.wake.set()
        if self._worker:
            await self._worker

    async def _loop(self) -> None:
        while not self._stopping:
            self.wake.clear()
            try:
                await self.scan_once()
            except Exception:
                logger.exception("[task] scan_failed")
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=self.interval_s)
            except TimeoutError:
                pass

    async def scan_once(self) -> int:
        candidates = await asyncio.to_thread(
            self.repository.list_due, now=self.clock(), batch_size=self.batch_size
        )
        accepted = 0
        for item in candidates:
            if self._stopping or not self.service.agent.scheduler.can_start_scheduled():
                break
            try:
                result = await self.service.run_due(
                    UUID(item["task_id"]), item["next_run_at"]
                )
            except Exception:  # noqa: BLE001 - isolate each scheduled launch
                logger.warning(
                    "[task] scheduled_launch_failed task_id=%s", item["task_id"]
                )
                continue
            if result is not None:
                accepted += 1
        return accepted
