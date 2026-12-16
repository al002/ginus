from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from uuid import UUID, uuid4

import pytest

from ginus.api.schemas import TaskInput, TaskResponse
from ginus.errors import ConflictError, InvalidError
from ginus.persistence.app_db.providers import ProviderRepository
from ginus.persistence.app_db.tasks import TaskRepository
from ginus.persistence.database import write_transaction
from ginus.storage import bootstrap_database


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "app.sqlite3"
    bootstrap_database(path)
    return path


@pytest.fixture
def config(database):
    provider = ProviderRepository(database).create(
        {
            "name": "test",
            "base_url": "https://example.com",
            "enabled": True,
            "models": [
                {"name": "one"},
                {"name": "two"},
                {"name": "off", "enabled": False},
            ],
        }
    )
    return TaskInput(
        name="test",
        prompt="report",
        provider_id=UUID(provider["provider_id"]),
        model="one",
        agent_type="agent",
        frequency="daily",
        weekday=None,
        local_time="09:00",
        timezone="Asia/Shanghai",
        enabled=True,
    )


def test_configuration_lifecycle(database, config):
    now = datetime.fromisoformat("2026-12-15T00:00Z")
    tasks = TaskRepository(database, clock=lambda: now)
    first = tasks.create(config)
    key = first["task_id"]
    assert UUID(key).version == 4
    assert (
        first["created_at"] == first["updated_at"] == "2026-12-15T00:00:00.000000+00:00"
    )
    assert first["next_run_at"] == "2026-12-15T01:00:00.000000+00:00"
    assert TaskResponse.model_validate(first).enabled is True
    now = datetime.fromisoformat("2026-12-16T01:00Z")
    tasks.record_launch(key, "workspace_unavailable")
    recorded = first | {"last_launch_error": "workspace_unavailable"}
    assert tasks.set_enabled(key, True) == recorded
    changed = config.model_copy(
        update={
            "name": "new",
            "prompt": "changed",
            "model": "two",
            "agent_type": "plan",
        }
    )
    edited = tasks.replace(key, changed)
    assert edited is not None
    assert edited["next_run_at"] == first["next_run_at"]
    assert edited["last_launch_error"] == "workspace_unavailable"
    assert edited["updated_at"] != first["updated_at"]
    assert edited["created_at"] == first["created_at"]
    changed = changed.model_copy(update={"timezone": "UTC"})
    rescheduled = tasks.replace(key, changed)
    assert (
        rescheduled and rescheduled["next_run_at"] == "2026-12-16T09:00:00.000000+00:00"
    )
    paused = tasks.set_enabled(key, False)
    assert paused and paused["next_run_at"] is None
    assert TaskResponse.model_validate(paused).enabled is False
    now = datetime.fromisoformat("2026-12-19T09:00Z")
    assert tasks.set_enabled(key, False) == paused
    resumed = tasks.set_enabled(key, True)
    assert resumed and resumed["next_run_at"] == "2026-12-20T09:00:00.000000+00:00"
    tasks.record_launch(key, None)
    assert tasks.get(key) == resumed | {"last_launch_error": None}


def test_paused_edit_list_and_delete(database, config):
    tasks = TaskRepository(
        database, clock=lambda: datetime.fromisoformat("2026-12-15T01:00Z")
    )
    paused = config.model_copy(update={"enabled": False})
    first = tasks.create(paused)
    assert first["next_run_at"] is None
    key = first["task_id"]
    edited = tasks.replace(key, paused.model_copy(update={"local_time": "10:00"}))
    assert edited and edited["next_run_at"] is None
    enabled = tasks.replace(key, config)
    assert enabled and enabled["next_run_at"] == "2026-12-16T01:00:00.000000+00:00"
    second = tasks.create(config)
    assert tasks.list() == sorted(
        [enabled, second], key=lambda row: row["task_id"], reverse=True
    )
    assert tasks.delete(key)
    assert not tasks.delete(key)
    assert (
        tasks.get(key)
        is tasks.replace(key, config)
        is tasks.set_enabled(key, True)
        is None
    )
    assert tasks.list() == [second]
    with pytest.raises(InvalidError):
        tasks.set_enabled(second["task_id"], 1)


def test_provider_checks_and_rollback(database, config):
    providers = ProviderRepository(database)
    tasks = TaskRepository(database)
    task = tasks.create(config)
    key = task["task_id"]
    provider_id = task["provider_id"]
    with pytest.raises(ConflictError, match="provider_in_use"):
        providers.delete(provider_id)
    for change, code in [
        ({"provider_id": uuid4()}, "provider_not_found"),
        ({"model": "missing"}, "model_not_found"),
        ({"model": "off"}, "model_disabled"),
    ]:
        invalid = config.model_copy(update=change)
        with pytest.raises(ConflictError, match=code):
            tasks.replace(key, invalid)
        with pytest.raises(ConflictError, match=code):
            tasks.create(invalid)
    assert tasks.list() == [task]
    providers.update(provider_id, {"enabled": False})
    paused = tasks.set_enabled(key, False)
    assert paused and not paused["enabled"]
    with pytest.raises(ConflictError, match="provider_disabled"):
        tasks.set_enabled(key, True)
    assert tasks.get(key) == paused
    assert tasks.delete(key)
    assert providers.delete(provider_id)


def test_task_delete_only_unlinks_session(database, config):
    tasks = TaskRepository(database)
    task = tasks.create(config)
    with write_transaction(database) as db:
        db.execute(
            "INSERT INTO workspaces VALUES ('w','W','root','identity','available','t')"
        )
        db.execute(
            """INSERT INTO sessions (session_id, workspace_id, provider_id,
            agent_type, model, title, created_at, updated_at, task_id)
            VALUES ('s','w',:provider_id,:agent_type,:model,:name,:created_at,:updated_at,:task_id)""",
            task,
        )
    assert tasks.delete(task["task_id"])
    with write_transaction(database) as db:
        assert (
            db.execute("SELECT task_id FROM sessions WHERE session_id='s'").fetchone()[
                0
            ]
            is None
        )
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_claim_due_once_after_edit(database, config):
    now = datetime.fromisoformat("2026-12-15T00:00Z")
    repository = TaskRepository(database, clock=lambda: now)
    task = repository.create(config)
    now = datetime.fromisoformat("2026-12-18T01:00Z")
    (candidate,) = repository.list_due(now=now, batch_size=1)
    repository.replace(task["task_id"], config.model_copy(update={"prompt": "updated"}))
    start = Barrier(2)

    def claim():
        other = TaskRepository(database, clock=lambda: now)
        start.wait(timeout=5)
        return other.claim_due(candidate["task_id"], observed=candidate["next_run_at"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(claim) for _ in range(2)]
        results = [future.result() for future in futures]
    assert results.count(None) == 1
    (claimed,) = [row for row in results if row]
    assert claimed["prompt"] == "updated"
    assert datetime.fromisoformat(claimed["next_run_at"]) == datetime.fromisoformat(
        "2026-12-19T01:00Z"
    )
    assert not repository.list_due(now=now, batch_size=1)


def test_each_overdue_task_runs_once_across_batches(database, config):
    now = datetime.fromisoformat("2026-12-15T00:00Z")
    repository = TaskRepository(database, clock=lambda: now)
    task_ids = {repository.create(config)["task_id"] for _ in range(51)}
    weekly = repository.create(
        config.model_copy(update={"frequency": "weekly", "weekday": 3})
    )
    task_ids.add(weekly["task_id"])

    # Several daily and weekly occurrences passed while the app was closed.
    now = datetime.fromisoformat("2026-12-31T02:00Z")
    claimed = []
    while candidates := repository.list_due(now=now, batch_size=50):
        for candidate in candidates:
            task = repository.claim_due(
                candidate["task_id"], observed=candidate["next_run_at"]
            )
            assert task is not None
            assert datetime.fromisoformat(task["next_run_at"]) > now
            claimed.append(task["task_id"])
        assert len(claimed) <= len(task_ids)

    assert len(claimed) == len(task_ids)
    assert set(claimed) == task_ids
    assert not repository.list_due(now=now, batch_size=50)
