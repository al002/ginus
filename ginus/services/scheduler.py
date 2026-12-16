"""Track session tasks, active graph executions and cancellation signals."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine


class RunScheduler:
    def __init__(self, max_concurrent_runs: int):
        self.session_locks: dict[str, asyncio.Lock] = {}
        self.tasks: dict[str, asyncio.Task] = {}
        self.executions: dict[str, asyncio.Task] = {}
        self.cancel: dict[str, asyncio.Event] = {}
        self.stopping: set[str] = set()
        self.max_concurrent_runs = max_concurrent_runs
        self.capacity = asyncio.Semaphore(max_concurrent_runs)
        self.shutting_down = False

    def can_start_scheduled(self) -> bool:
        busy = sum(not task.done() for task in self.tasks.values())
        return not self.shutting_down and busy < self.max_concurrent_runs

    def lock(self, session_id: str) -> asyncio.Lock:
        return self.session_locks.setdefault(session_id, asyncio.Lock())

    def start(
        self, sid: str, rid: str, coroutine: Coroutine[object, object, None]
    ) -> None:
        self.cancel[rid] = asyncio.Event()
        try:
            self.tasks[sid] = asyncio.create_task(coroutine)
        except Exception:
            self.cancel.pop(rid, None)
            raise

    async def shutdown(self) -> None:
        self.shutting_down = True
        tasks = list(self.tasks.values())
        for run_id, execution in self.executions.items():
            if not self.cancel[run_id].is_set():
                execution.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
