import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest

from ginus.errors import ConflictError, InvalidError, NotFoundError
from ginus.persistence.database import write_transaction
from ginus.services.tasks import decode_cursor, encode_cursor

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def new_session(runtime):
    service, key, values, *_ = runtime
    return service.sessions.create(
        session_id=uuid4(),
        task_id=key,
        title="test",
        provider_id=values.provider_id,
        model="one",
        agent_type="agent",
    )["session"]


def pending_snapshot(*, expired=False):
    proposal = {
        "type": "tool_approval",
        "tool_name": "write_file",
        "tool_call_id": "call",
        "execution_scope": "scope",
        "request_digest": "private",
        "action_key": "internal",
        "target": {"root_id": "workspace", "path": "a.txt"},
        "expires_at": "2000-01-01T00:00Z" if expired else "2100-01-01T00:00Z",
        "preview": {
            "operation": "create",
            "text": "hello",
            "bytes": 5,
            "truncated": False,
        },
    }
    call = {
        "name": "write_file",
        "id": "call",
        "execution_scope": "scope",
        "args": {"path": "a.txt", "content": "hello"},
    }
    return SimpleNamespace(
        next=("approval_gate",),
        interrupts=(SimpleNamespace(id="i", value=proposal),),
        values={"pending_approval": proposal, "pending_tool_calls": [call]},
    )


async def test_run_views(task_runtime, monkeypatch):
    agent = task_runtime[0].agent
    read = AsyncMock()
    monkeypatch.setattr(agent.graph, "aget_state", read)
    assert await agent.display_status(None) == "idle"
    run = {"run_id": "r", "session_id": "s", "status": "running"}
    assert await agent.run_view(run, detail=True) == {
        "display_status": "running",
        "allowed_actions": ["run.cancel"],
    }
    signal = asyncio.Event()
    signal.set()
    monkeypatch.setitem(agent._cancel, "r", signal)
    assert await agent.display_status(run) == "cancelling"
    for status in ("completed", "cancelled", "failed"):
        assert await agent.display_status(run | {"status": status}) == status
    read.assert_not_awaited()
    run["status"] = "interrupted"
    read.return_value = SimpleNamespace(interrupts=())
    assert (await agent.run_view(run, detail=False))["allowed_actions"] == [
        "run.resume",
        "run.dismiss",
    ]
    read.assert_awaited_once_with({"configurable": {"thread_id": "r"}})
    read.return_value = pending_snapshot()
    assert await agent.run_view(run, detail=False) == {
        "display_status": "waiting_approval",
        "allowed_actions": ["approve", "reject", "run.dismiss"],
    }
    detail = await agent.run_view(run, detail=True)
    value = detail["approval"]["value"]
    assert value["preview"]["text"] == "hello"
    assert not {"action_key", "request_digest", "execution_scope"} & value.keys()
    content = "文" * 2001
    read.return_value.values["pending_tool_calls"][0]["args"]["content"] = content
    read.return_value.interrupts[0].value["preview"].update(
        text=content[:2000], bytes=6003, truncated=True
    )
    full = await agent.run_view(run, detail=True)
    assert full["approval"]["value"]["preview"]["text"] == content
    for key, bad in (
        ("type", "unknown"),
        ("expires_at", "invalid"),
        ("preview", {"truncated": True}),
    ):
        read.return_value = pending_snapshot()
        read.return_value.interrupts[0].value[key] = bad
        assert (await agent.run_view(run, detail=False))[
            "reason_code"
        ] == "run_state_changed"
    read.return_value = pending_snapshot()
    read.return_value.values["pending_tool_calls"][0]["execution_scope"] = "changed"
    assert (await agent.run_view(run, detail=True))["allowed_actions"] == [
        "run.dismiss"
    ]
    read.side_effect = OSError()
    assert await agent.run_view(run, detail=True) == {
        "display_status": "interrupted",
        "allowed_actions": ["run.dismiss"],
        "reason_code": "snapshot_unavailable",
    }


async def test_expired_commands(task_runtime, monkeypatch):
    agent = task_runtime[0].agent
    sid = new_session(task_runtime)["session_id"]
    rid = agent.runs.create(
        session_id=sid, user_message_id=str(uuid4()), model="one", agent_type="agent"
    )["run_id"]
    agent.runs.mark_interrupted(rid)
    read = AsyncMock(return_value=pending_snapshot(expired=True))
    monkeypatch.setattr(agent.graph, "aget_state", read)
    active = (await agent.snapshot(sid))["active_run"]
    assert active["reason_code"] == "approval_expired"
    assert active["allowed_actions"] == ["reject", "run.dismiss"]
    ids = {"session_id": UUID(sid), "run_id": UUID(rid)}
    with pytest.raises(ConflictError, match="approval_required"):
        await agent.resume(**ids)
    with pytest.raises(ConflictError, match="interrupt_not_found"):
        await agent.decide(**ids, interrupt_id="old", decision="reject")
    with pytest.raises(ConflictError, match="approval_expired"):
        await agent.decide(**ids, interrupt_id="i", decision="approve")
    monkeypatch.setattr(agent.scheduler, "start", lambda sid, rid, coro: coro.close())
    await agent.decide(**ids, interrupt_id="i", decision="reject")
    assert read.await_count == 5
    agent.runs.finish(rid, "completed")
    assert (await agent.snapshot(sid))["active_run"] is None


async def test_history_cursor(task_runtime):
    service, key, values, *_ = task_runtime
    assert await service.history(key) == {"items": [], "next_cursor": None}
    with pytest.raises(NotFoundError, match="task_not_found"):
        await service.history(uuid4(), cursor="bad")
    for limit in (0, 101):
        with pytest.raises(InvalidError, match="invalid_limit"):
            await service.history(key, limit=limit)
    repo = service.agent.sessions
    ids = sorted(
        [new_session(task_runtime)["session_id"] for _ in range(3)], reverse=True
    )
    repo.prepare_delete(new_session(task_runtime)["session_id"])
    stamp = "2020-01-01T00:00:00.000000+00:00"
    with write_transaction(repo.database_path) as db:
        db.execute(
            "UPDATE sessions SET created_at=? WHERE task_id=?", (stamp, str(key))
        )
        plan = db.execute(
            """EXPLAIN QUERY PLAN SELECT * FROM sessions WHERE task_id=?
              AND deletion_state='active' AND (created_at,session_id)<(?,?)
              ORDER BY created_at DESC,session_id DESC LIMIT ?""",
            (str(key), stamp, ids[1], 3),
        )
        assert any("sessions_by_task" in row["detail"] for row in plan)
    first = await service.history(key, limit=2)
    cursor = first["next_cursor"]
    assert decode_cursor(cursor, task_id=str(key)) == (stamp, ids[1])
    repo.update(ids[2], {"title": "renamed"})
    await service.agent.submit(session_id=UUID(ids[0]), text="follow up")
    execution = service.agent.scheduler.tasks.get(ids[0])
    if execution:
        await execution
    new_session(task_runtime)
    last = await service.history(key, cursor=cursor, limit=2)
    assert [item["session_id"] for item in first["items"] + last["items"]] == ids
    assert last["next_cursor"] is None
    other = UUID((await service.create(values))["task_id"])
    with pytest.raises(InvalidError, match="invalid_cursor"):
        await service.history(other, cursor=cursor)
    for bad in (
        "",
        "!",
        cursor + "=",
        encode_cursor(str(key), "2020-01-01", ids[0]),
        encode_cursor(str(key), stamp, "bad"),
    ):
        with pytest.raises(InvalidError, match="invalid_cursor"):
            await service.history(key, cursor=bad)


async def test_batch_status(task_runtime, monkeypatch):
    agent = task_runtime[0].agent
    sessions = [new_session(task_runtime) for _ in range(9)]
    assert agent.runs.latest_by_session([]) == {}
    for index, session in enumerate(sessions[1:], 1):
        args = {
            "session_id": session["session_id"],
            "model": "one",
            "agent_type": "agent",
        }
        done = agent.runs.create(**args, user_message_id=str(uuid4()))
        agent.runs.finish(done["run_id"], "completed")
        if index > 1:
            run = agent.runs.create(**args, user_message_id=str(uuid4()))
            agent.runs.mark_interrupted(run["run_id"])
    with write_transaction(agent.runs.database_path) as db:
        db.execute(
            "UPDATE runs SET created_at='2100-01-01T00:00Z' WHERE status='completed'"
        )
    batch = Mock(wraps=agent.runs.latest_by_session)
    monkeypatch.setattr(agent.runs, "latest_by_session", batch)
    records = Mock(side_effect=AssertionError("unexpected JSONL read"))
    monkeypatch.setattr(agent.conversations, "records", records)
    active = peak = 0

    async def read(config):
        nonlocal active, peak
        active += 1
        peak = max(active, peak)
        await asyncio.sleep(0)
        active -= 1
        if config["configurable"]["thread_id"] == run["run_id"]:
            raise OSError()
        return pending_snapshot()

    graph = AsyncMock(side_effect=read)
    monkeypatch.setattr(agent.graph, "aget_state", graph)
    result = await agent.summarize_sessions(sessions)
    assert [item["display_status"] for item in result] == ["idle", "completed"] + [
        "waiting_approval"
    ] * 6 + ["interrupted"]
    assert all("approval" not in item for item in result)
    assert graph.await_count == 7 and 1 <= peak <= 4
    batch.assert_called_once_with([s["session_id"] for s in sessions])
    records.assert_not_called()
