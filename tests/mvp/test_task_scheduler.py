import asyncio
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from ginus.api.app import create_app
from ginus.services.scheduler import RunScheduler
from ginus.services.task_scheduler import TaskScheduler


def test_single_service_per_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("GINUS_API_TOKEN", "test-sidecar-token")
    with TestClient(create_app(tmp_path, 18765)):
        with (
            pytest.raises(RuntimeError, match="app_data_in_use"),
            TestClient(create_app(tmp_path, 18766)),
        ):
            pytest.fail("second service acquired the same lock")
        with TestClient(create_app(tmp_path / "other", 18766)) as other:
            assert other.app.state.ready
    with TestClient(create_app(tmp_path, 18765)) as restarted:
        assert restarted.app.state.ready


def test_stop_waits_for_launch_and_skips_remaining():
    async def check():
        entered, release = asyncio.Event(), asyncio.Event()
        service = Mock()
        service.agent.scheduler = RunScheduler(1)
        repository = Mock()
        ids = [uuid4() for _ in range(3)]
        repository.list_due.return_value = [
            {"task_id": str(key), "next_run_at": "due"} for key in ids
        ]
        calls = []

        async def launch(task_id, observed):
            calls.append(task_id)
            entered.set()
            await release.wait()
            return {}

        service.run_due = launch
        wake = asyncio.Event()
        scanner = TaskScheduler(
            service, repository, clock=lambda: datetime.now(UTC), wake=wake
        )
        scanner.start()
        await entered.wait()
        stopping = asyncio.create_task(scanner.stop())
        await wake.wait()
        assert not stopping.done()
        release.set()
        await stopping
        await scanner.stop()
        assert calls == ids[:1]

    async def bounded():
        await asyncio.wait_for(check(), 5)

    asyncio.run(bounded())
