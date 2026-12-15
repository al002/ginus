import asyncio
import threading
from datetime import datetime
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
from langchain_core.messages import AIMessage

from ginus.api.app import create_app
from ginus.api.schemas import TaskInput
from ginus.configuration import ConfigStore
from ginus.errors import ConflictError, NotFoundError
from ginus.persistence.app_db.providers import ProviderRepository
from ginus.persistence.app_db.tasks import TaskRepository
from ginus.services.tasks import TaskLaunchError, TaskService

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("GINUS_API_TOKEN", "test-sidecar-token")
    monkeypatch.setenv("GINUS_CONFIG_FILE", str(tmp_path / "config.json"))
    app = create_app(tmp_path, 18765)
    async with app.router.lifespan_context(app):
        state = app.state
        config = ConfigStore(state.config_path)
        config.set_workspace_root(str(tmp_path / "first"))
        provider = ProviderRepository(state.app_db_path).create(
            {
                "name": "test",
                "base_url": "https://example.com",
                "enabled": True,
                "models": [{"name": "one"}, {"name": "two"}],
            }
        )
        values = TaskInput(
            name="test",
            prompt="report",
            provider_id=UUID(provider["provider_id"]),
            model="one",
            agent_type="agent",
            frequency="daily",
            weekday=None,
            local_time="09:00",
            timezone="Asia/Shanghai",
            enabled=False,
        )
        agent = state.agent_service
        model = Mock(spec=["ainvoke", "bind_tools"])
        model.bind_tools.return_value = model
        model.ainvoke = AsyncMock(return_value=AIMessage(content="done"))
        monkeypatch.setattr(agent.executor.factory, "_model", lambda **kwargs: model)
        monkeypatch.setattr(agent.executor.factory, "_api_key", lambda provider: None)
        repo = TaskRepository(
            state.app_db_path, clock=lambda: datetime.fromisoformat("2026-12-15T00:00Z")
        )
        service = TaskService(repo, state.session_service, agent, wake=Mock())
        task = await service.create(values)
        yield service, UUID(task["task_id"]), values, model, config


async def finish(agent, sid):
    execution = agent.scheduler.tasks.get(sid)
    if execution:
        await execution


async def test_session_source_is_part_of_identity(runtime):
    service, key, values, *_ = runtime
    args = {
        "provider_id": values.provider_id,
        "model": "one",
        "title": "test",
        "agent_type": "agent",
    }
    for source, other in [(key, None), (None, key)]:
        args["session_id"] = uuid4()
        created = service.sessions.create(**args, task_id=source)
        assert created["session"]["task_id"] == (str(source) if source else None)
        assert service.sessions.create(**args, task_id=source) == created
        with pytest.raises(ConflictError, match="session_id_conflict"):
            service.sessions.create(**args, task_id=other)


async def test_rerun_and_follow_up_keep_separate_workspaces(runtime, tmp_path):
    service, key, values, model, config = runtime
    agent = service.agent
    first = await service.run_now(key)
    a = first["session_id"]
    await finish(agent, a)
    await service.replace(
        key,
        values.model_copy(
            update={"prompt": "new", "model": "two", "agent_type": "plan"}
        ),
    )
    config.set_workspace_root(str(tmp_path / "second"))
    second = await service.run_now(key)
    b = second["session_id"]
    await finish(agent, b)
    assert a != b
    for accepted, root, prompt, name, mode in [
        (first, "first", "report", "one", "agent"),
        (second, "second", "new", "two", "plan"),
    ]:
        sid = accepted["session_id"]
        session = agent.sessions.get(sid)
        assert session["task_id"] == str(key)
        assert session["title"] == values.name and session["extra_roots"] == []
        workspace = agent.executor.workspaces.get(session["workspace_id"])
        assert workspace["root_path"] == str(tmp_path / root / sid)
        assert (tmp_path / root / sid).is_dir()
        user, reply = agent.conversations.records(sid)
        assert (
            user["text"] == prompt and user["message_id"] == accepted["user_message_id"]
        )
        run = agent.runs.get(accepted["run_id"])
        assert run["user_message_id"] == user["message_id"]
        assert (run["model"], run["agent_type"]) == (name, mode)
        assert reply["status"] == "complete"
    third = await agent.submit(session_id=UUID(a), text="follow up")
    await finish(agent, a)
    assert len({item["run_id"] for item in (first, second, third)}) == 3
    assert agent.runs.get(third["run_id"])["model"] == "one"
    assert [
        m["text"] for m in agent.conversations.records(a) if m["role"] == "user"
    ] == ["report", "follow up"]
    await service.delete(key)
    for sid in (a, b):
        assert agent.sessions.get(sid)["task_id"] is None
        await agent.submit(session_id=UUID(sid), text="again")
        await finish(agent, sid)
    assert model.ainvoke.await_count == 5
    await agent.delete_session(UUID(a))
    assert not agent.sessions.get(a) and not agent.runs.get(first["run_id"])
    assert len((await agent.snapshot(b))["messages"]) == 4
    assert agent.runs.get(second["run_id"])


@pytest.mark.parametrize("stage", ["workspace", "append_user", "create", "start"])
async def test_pre_acceptance_failure(runtime, monkeypatch, stage, tmp_path):
    service, key, _, model, _ = runtime
    agent = service.agent
    owner, method = {
        "workspace": ("ginus.services.sessions", "_ensure_directory"),
        "append_user": (agent.conversations, "append_user"),
        "create": (agent.runs, "create"),
        "start": (agent.scheduler, "start"),
    }[stage]
    with monkeypatch.context() as patch:
        fail = Mock(side_effect=OSError("private detail"))
        if stage == "workspace":
            patch.setattr(f"{owner}.{method}", fail)
        else:
            patch.setattr(owner, method, fail)
        with pytest.raises(TaskLaunchError) as caught:
            await service.run_now(key)
    error = caught.value
    assert error.code == (
        "workspace_unavailable" if stage == "workspace" else "task_launch_failed"
    )
    assert service.get_task(key)["last_launch_error"] == error.code
    assert model.ainvoke.await_count == 0
    if stage == "workspace":
        assert error.session_id is None and agent.sessions.list() == []
        return
    sid = str(error.session_id)
    snapshot = await agent.snapshot(sid)
    if stage == "append_user":
        assert snapshot["messages"] == [] and snapshot["active_run"] is None
        return
    (user,) = snapshot["messages"]
    run = agent.runs.get_by_message_id(sid, user["message_id"])
    assert run["status"] == "interrupted"
    await agent.resume(session_id=error.session_id, run_id=UUID(run["run_id"]))
    await finish(agent, sid)
    assert model.ainvoke.await_count == 1
    assert len(agent.conversations.records(sid)) == 2


@pytest.mark.parametrize("stage", ["notification", "record", "model"])
async def test_accepted_launch_stays_accepted(runtime, monkeypatch, stage):
    service, key, _, model, _ = runtime
    agent = service.agent
    if stage == "notification":
        original = agent.hub.emit

        def emit(sid, event):
            if (
                event["type"] == "message.appended"
                and event["message"]["role"] == "user"
            ):
                raise RuntimeError("private")
            original(sid, event)

        monkeypatch.setattr(agent.hub, "emit", emit)
    elif stage == "record":
        monkeypatch.setattr(
            service.repository, "record_launch", Mock(side_effect=OSError("private"))
        )
    else:
        service.repository.record_launch(str(key), "workspace_unavailable")
        model.ainvoke.side_effect = RuntimeError("private")
    accepted = await service.run_now(key)
    assert accepted["status"] == "running"
    await finish(agent, accepted["session_id"])
    assert model.ainvoke.await_count == 1
    assert service.get_task(key)["last_launch_error"] is None
    assert agent.runs.get(accepted["run_id"])["status"] == (
        "failed" if stage == "model" else "completed"
    )


@pytest.mark.parametrize("operation", ["send", "update", "delete"])
async def test_first_message_precedes_other_writers(runtime, monkeypatch, operation):
    service, key, _, model, _ = runtime
    agent = service.agent
    ready = asyncio.Event()
    release = asyncio.Event()
    finish_model = asyncio.Event()
    submit = agent._submit_locked

    async def pause(*, session, text):
        if text == "report":
            ready.set()
            await release.wait()
        return await submit(session=session, text=text)

    async def reply(*args, **kwargs):
        await finish_model.wait()
        return AIMessage(content="done")

    monkeypatch.setattr(agent, "_submit_locked", pause)
    model.ainvoke.side_effect = reply
    launch = asyncio.create_task(service.run_now(key))
    try:
        await asyncio.wait_for(ready.wait(), 5)
        (session,) = agent.sessions.list()
        sid = UUID(session["session_id"])
        calls = {
            "send": lambda: agent.submit(session_id=sid, text="early"),
            "update": lambda: agent.update_session(
                sid, {"extra_roots": [{"root_id": "test"}]}
            ),
            "delete": lambda: agent.delete_session(sid),
        }
        writer = asyncio.create_task(calls[operation]())
        await asyncio.sleep(0)
        assert agent._lock(str(sid)).locked() and not writer.done()
        assert agent.conversations.records(str(sid)) == []
        release.set()
        accepted = await asyncio.wait_for(launch, 5)
        assert accepted["session_id"] == str(sid)
        if operation == "send":
            with pytest.raises(ConflictError, match="run_busy"):
                await writer
        elif operation == "update":
            assert (await writer)["extra_roots"] == [{"root_id": "test"}]
        else:
            await writer
            assert agent.sessions.get(str(sid)) is None
            return
        (user,) = agent.conversations.records(str(sid))
        assert user["text"] == "report"
        assert agent.runs.get_open(str(sid))["run_id"] == accepted["run_id"]
    finally:
        release.set()
        finish_model.set()
        await asyncio.gather(*list(agent.scheduler.tasks.values()))


@pytest.mark.parametrize("cancel", [False, True])
async def test_delete_waits_for_launch_but_other_tasks_can_change(
    runtime, monkeypatch, cancel
):
    service, key, values, model, _ = runtime
    other = UUID((await service.create(values))["task_id"])
    loop = asyncio.get_running_loop()
    ready = asyncio.Event()
    release = threading.Event()
    create = service.sessions.create

    def blocked(**kwargs):
        loop.call_soon_threadsafe(ready.set)
        assert release.wait(10)
        return create(**kwargs)

    monkeypatch.setattr(service.sessions, "create", blocked)
    launch = asyncio.create_task(service.run_now(key))
    try:
        await asyncio.wait_for(ready.wait(), 5)
        if cancel:
            launch.cancel()
        deletion = asyncio.create_task(service.delete(key))
        changed = await asyncio.wait_for(
            service.replace(other, values.model_copy(update={"name": "changed"})), 5
        )
        assert changed["name"] == "changed"
        assert not deletion.done() and not launch.done()
    finally:
        release.set()
    if cancel:
        with pytest.raises(asyncio.CancelledError):
            await launch
    else:
        await launch
    await deletion
    (session,) = service.agent.sessions.list()
    assert session["task_id"] is None
    await finish(service.agent, session["session_id"])
    assert model.ainvoke.await_count == 1
    with pytest.raises(NotFoundError, match="task_not_found"):
        await service.run_now(key)
    assert len(service.agent.sessions.list()) == 1


async def test_disabled_model_and_failed_error_record(runtime, monkeypatch, tmp_path):
    service, key, values, model, _ = runtime
    ProviderRepository(service.repository.database_path).update(
        str(values.provider_id), {"models": [{"name": "one", "enabled": False}]}
    )
    monkeypatch.setattr(
        service.repository, "record_launch", Mock(side_effect=OSError("private"))
    )
    with pytest.raises(TaskLaunchError) as caught:
        await service.run_now(key)
    assert caught.value.code == "model_disabled" and caught.value.status_code == 409
    assert caught.value.session_id is None and model.ainvoke.await_count == 0
    assert not list((tmp_path / "first").iterdir())
