"""End-to-end task conversations through the local service."""

import asyncio
import json
from collections import Counter
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage

from ginus.api.app import create_app
from ginus.configuration import ConfigStore
from ginus.persistence.app_db.providers import ProviderRepository
from ginus.persistence.database import read_connection
from ginus.tools.registry import REGISTRY

REPORT = "reports/daily.md"


@pytest.fixture
def clock():
    return Mock(return_value=datetime.fromisoformat("2026-12-15T00:59Z"))


@pytest.fixture
def client(tmp_path, monkeypatch, clock):
    monkeypatch.setenv("GINUS_API_TOKEN", "test-sidecar-token")
    monkeypatch.setenv("GINUS_CONFIG_FILE", str(tmp_path / "config.json"))
    monkeypatch.setenv("GINUS_CREDENTIALS_FILE", str(tmp_path / "credentials.json"))
    app = create_app(tmp_path, 18765, clock=clock)
    ConfigStore(app.state.config_path).set_workspace_root(str(tmp_path / "work"))
    headers = {
        "Origin": "http://127.0.0.1:1420",
        "Authorization": "Bearer test-sidecar-token",
    }
    with TestClient(app, base_url="http://127.0.0.1:18765", headers=headers) as client:
        yield client


@pytest.fixture
def config(client):
    provider = ProviderRepository(client.app.state.app_db_path).create(
        {
            "name": "test",
            "base_url": "https://example.com",
            "enabled": True,
            "models": [{"name": "one"}, {"name": "two"}],
        }
    )
    return {
        "name": "Daily",
        "prompt": "report",
        "provider_id": provider["provider_id"],
        "model": "one",
        "agent_type": "agent",
        "frequency": "weekdays",
        "weekday": None,
        "local_time": "09:00",
        "timezone": "Asia/Shanghai",
        "enabled": False,
    }


@pytest.fixture
def model(client, monkeypatch):
    # Each prompt has its own script so independent sessions can interleave.
    scripts = {}
    results = {}
    calls = asyncio.Queue()

    async def invoke(messages):
        last = messages[-1]
        if isinstance(last, ToolMessage):
            results[last.tool_call_id] = last.content
        prompt = next(m.content for m in reversed(messages) if m.type == "human")
        calls.put_nowait(prompt)
        answer = scripts[prompt].pop(0)
        return AIMessage(content=answer) if isinstance(answer, str) else answer

    fake = Mock(spec=["ainvoke", "bind_tools"])
    fake.ainvoke = invoke
    fake.bind_tools.return_value = fake
    factory = client.app.state.agent_service.executor.factory
    monkeypatch.setattr(factory, "_model", lambda **kwargs: fake)
    return scripts, results, calls


def write(call_id):
    return AIMessage(
        content="",
        tool_calls=[
            {
                "id": call_id,
                "name": "write_file",
                "args": {"path": REPORT, "content": call_id},
            }
        ],
    )


@pytest.fixture
def writes(client, monkeypatch):
    counts = Counter()
    entry = REGISTRY["write_file"]

    def counted(args, runtime):
        result = entry.impl(args, runtime)
        # The dispatcher still holds its durable reservation during the commit.
        with read_connection(client.app.state.app_db_path) as db:
            (row,) = (
                db.execute("""SELECT session_id, run_id, execution_scope, tool_call_id
                FROM tool_executions JOIN runs USING(run_id)
                WHERE result IS NULL AND tool_name='write_file'""")
            )
        counts[tuple(row)] += 1
        return result

    monkeypatch.setitem(REGISTRY, "write_file", replace(entry, impl=counted))
    return counts


def only_write(writes, sid, rid, call):
    ((session, run, scope, tool),) = writes.elements()
    assert scope and (session, run, tool) == (sid, rid, call)


def create(client, config):
    response = client.post("/v1/tasks", json=config)
    assert response.status_code == 201, response.text
    return "/v1/tasks/" + response.json()["task_id"]


def launch(client, path, expected="completed"):
    response = client.post(path + "/run")
    assert response.status_code == 202, response.text
    receipt = response.json()
    sid, rid = receipt["session_id"], receipt["run_id"]

    async def settle():
        task = client.app.state.agent_service.scheduler.tasks.get(sid)
        if task:
            await asyncio.wait_for(asyncio.shield(task), 5)

    client.portal.call(settle)
    with read_connection(client.app.state.app_db_path) as db:
        row = db.execute(
            "SELECT status,user_message_id FROM runs WHERE session_id=? AND run_id=?",
            (sid, rid),
        ).fetchone()
    assert tuple(row) == (expected, receipt["user_message_id"])
    assert records(client, sid)[0]["message_id"] == receipt["user_message_id"]
    return sid, rid


def records(client, sid):
    file = client.app.state.app_db_path.parent / "sessions" / sid / "messages.jsonl"
    return [json.loads(line) for line in file.read_text(encoding="utf8").splitlines()]


@contextmanager
def connect(client):
    headers = {
        "host": "127.0.0.1:18765",
        "sec-websocket-protocol": "ginus.v1, auth.test-sidecar-token",
    }
    with client.websocket_connect("/v1/ws", headers=headers) as socket:
        yield Conversation(socket)


class Conversation:
    def __init__(self, socket):
        self.socket = socket
        self.pending = []

    def receive(self, matches):
        for i, event in enumerate(self.pending):
            if matches(event):
                return self.pending.pop(i)
        while True:
            event = self.socket.receive_json()
            if matches(event):
                return event
            self.pending.append(event)

    def command(self, name, *, error=None, **payload):
        key = str(uuid4())
        self.socket.send_json({"type": name, "request_id": key, "payload": payload})
        reply = self.receive(lambda event: event.get("request_id") == key)
        if error:
            assert reply["error"]["code"] == error, reply
            return
        assert reply["type"] == "ack", reply
        return reply["payload"]

    def subscribe(self, sid):
        self.sid = sid
        return self.command("session.subscribe", session_id=sid)

    def status(self, rid, phase):
        event = self.receive(
            lambda e: (
                e["type"] == "run.status"
                and e["session_id"] == self.sid
                and e["run_id"] == rid
                and e["phase"] in ("completed", "failed", "cancelled", "interrupted")
            )
        )
        assert event["phase"] == phase, event
        return event

    def send(self, text, phase="completed"):
        run = self.command("message.send", session_id=self.sid, text=text)
        return self.status(run["run_id"], phase)

    def decide(self, rid, card, decision, error=None):
        self.command(
            "run.decide",
            session_id=self.sid,
            run_id=rid,
            interrupt_id=card["interrupt_id"],
            decision=decision,
            error=error,
        )
        if not error:
            self.status(rid, "completed")


def test_paused_task_and_follow_up(client, config, model, writes, tmp_path):
    scripts, _, _ = model
    scripts.update(report=["first", "second"], save=[write("follow"), "saved"])
    path = create(client, config)
    a, first = launch(client, path)
    b, second = launch(client, path)
    root = tmp_path / "work"
    assert set(root.iterdir()) == {root / a, root / b}
    assert {s["session_id"] for s in client.get("/v1/sessions").json()} == {a, b}
    with connect(client) as ws:
        snapshot = ws.subscribe(a)
        assert snapshot["messages"][1]["content"][0]["text"] == "first"
        event = ws.send("save", "interrupted")
        rid = event["run_id"]
        before = records(client, a)
        assert len(before) == 3 and before[-1]["text"] == "save"
        assert not writes and not (root / a / REPORT).exists()
        ws.decide(rid, event["approval"], "approve")
    after = records(client, a)
    assert after[:-1] == before
    assert after[-1]["role"] == "assistant" and after[-1]["run_id"] == rid
    assert after[-1]["content"][0]["text"] == "saved"
    assert (root / a / REPORT).read_text() == "follow"
    only_write(writes, a, rid, "follow")
    with read_connection(client.app.state.app_db_path) as db:
        assert Counter(r[0] for r in db.execute("SELECT run_id FROM runs")) == Counter(
            [first, second, rid]
        )
    task = client.get(path).json()
    assert task["enabled"] is False and task["next_run_at"] is None


def test_edit_rerun_and_delete(client, config, model, writes, tmp_path):
    scripts, _, _ = model
    scripts.update(report=[write("old"), "saved"], revised=["new"], follow=["answer"])
    path = create(client, config)
    a, rid = launch(client, path, "interrupted")
    url = f"/v1/sessions/{a}"
    original = client.get(url).json()
    assert original["task_id"] == path.split("/")[-1]
    with connect(client) as ws:
        snapshot = ws.subscribe(a)
        card = snapshot["active_run"]["approval"]
        assert snapshot["messages"][0]["text"] == "report"

    root = tmp_path / "other"
    ConfigStore(client.app.state.config_path).set_workspace_root(str(root))
    updated = config | {"prompt": "revised", "model": "two"}
    assert client.put(path, json=updated).status_code == 200
    b, _ = launch(client, path)
    new = client.get(f"/v1/sessions/{b}").json()
    assert new["model"] == "two" and original["model"] == "one"
    assert new["workspace_id"] != original["workspace_id"]
    assert records(client, b)[0]["text"] == "revised"
    assert (root / b).is_dir()
    assert client.delete(path).status_code == 204
    assert client.get(path + "/sessions").status_code == 404
    sessions = {s["session_id"]: s for s in client.get("/v1/sessions").json()}
    assert sessions[a]["task_id"] is sessions[b]["task_id"] is None
    restored = client.get(url).json()
    assert restored["task_id"] is None
    assert restored["workspace_id"] == original["workspace_id"]
    with connect(client) as ws:
        reopened = ws.subscribe(a)
        assert reopened["messages"] == snapshot["messages"]
        assert reopened["active_run"]["approval"] == card
        assert reopened["active_run"]["run_id"] == rid
        ws.decide(rid, card, "approve")
        ws.send("follow")
    assert (tmp_path / "work" / a / REPORT).read_text() == "old"
    assert not (root / b / REPORT).exists()
    assert records(client, a)[-1]["content"][0]["text"] == "answer"
    only_write(writes, a, rid, "old")


def test_chat_and_task_approval_isolation(client, config, model, writes, tmp_path):
    scripts, results, _ = model
    read = AIMessage(
        content="",
        tool_calls=[{"id": "read", "name": "read_file", "args": {"path": "note.txt"}}],
    )
    scripts.update(
        chat=[write("chat"), "saved"], report=[write("task"), read, "read note"]
    )
    path = create(client, config)
    a = str(uuid4())
    root = tmp_path / "work"
    with connect(client) as chat, connect(client) as task:
        chat.command(
            "session.create",
            session_id=a,
            provider_id=config["provider_id"],
            agent_type="agent",
            title="Chat",
            model="one",
        )
        chat.subscribe(a)
        event = chat.send("chat", "interrupted")
        rid = event["run_id"]
        card = event["approval"]
        b, other = launch(client, path, "interrupted")
        pending = task.subscribe(b)["active_run"]
        (root / b / "note.txt").write_text("independent data")
        task.decide(other, card, "approve", error="interrupt_not_found")
        assert not writes and not any(root.glob("*/reports/daily.md"))
        chat.decide(rid, card, "approve")
        task.decide(other, pending["approval"], "reject")
    assert "approval_rejected" in results["task"]
    assert "independent data" in results["read"]
    assert (root / a / REPORT).read_text() == "chat"
    assert not (root / b / REPORT).exists()
    only_write(writes, a, rid, "chat")
    for sid, run, reply in [(a, rid, "saved"), (b, other, "read note")]:
        with connect(client) as ws:
            snapshot = ws.subscribe(sid)
            assert snapshot["active_run"] is None
            user, assistant = snapshot["messages"]
            assert user["role"] == "user"
            assert assistant["run_id"] == run
            assert assistant["content"][0]["text"] == reply
    assert [s["display_status"] for s in client.get("/v1/sessions").json()] == [
        "completed"
    ] * 2


def test_due_while_previous_waits(client, config, clock, model):
    scripts, results, calls = model
    scripts.update(report=[write("due"), "second", "rejected"], follow=["answer"])
    path = create(client, config | {"enabled": True})
    history = path + "/sessions"
    assert client.get(history).json()["items"] == []

    async def trigger(delta):
        clock.return_value += delta
        client.app.state.task_scheduler.wake.set()
        async with asyncio.timeout(5):
            assert await calls.get() == "report"
            tasks = client.app.state.agent_service.scheduler.tasks
            await asyncio.gather(*tasks.values())

    client.portal.call(trigger, timedelta(minutes=1))
    (first,) = client.get(history).json()["items"]
    assert first["display_status"] == "waiting_approval"
    a = first["session_id"]
    with connect(client) as ws:
        pending = ws.subscribe(a)["active_run"]
        card = pending["approval"]
        rid = pending["run_id"]
        assert "approve" in pending["allowed_actions"]

    client.portal.call(trigger, timedelta(days=1))
    second, old = client.get(history).json()["items"]
    b = second["session_id"]
    assert b != a and old["session_id"] == a
    assert second["display_status"] == "completed"
    assert old["display_status"] == "waiting_approval"
    assert records(client, b)[-1]["content"][0]["text"] == "second"
    with connect(client) as ws:
        expired = ws.subscribe(a)["active_run"]
        assert expired["reason_code"] == "approval_expired"
        assert expired["approval"] == card
        assert expired["allowed_actions"] == ["reject", "run.dismiss"]
        ws.decide(rid, card, "reject")
        assert "approval_rejected" in results["due"]
        ws.send("follow")
    page = client.get(history, params={"limit": 1}).json()
    assert [s["session_id"] for s in page["items"]] == [b]
    assert page["next_cursor"]
    last = client.get(history, params={"cursor": page["next_cursor"]}).json()
    assert last["next_cursor"] is None
    (item,) = last["items"]
    assert item["session_id"] == a and item["display_status"] == "completed"
