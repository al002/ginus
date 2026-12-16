import asyncio
import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from ginus.api.app import create_app
from ginus.configuration import ConfigStore
from ginus.persistence.app_db.providers import ProviderRepository

HEADERS = {
    "origin": "http://127.0.0.1:1420",
    "host": "127.0.0.1:18765",
    "sec-websocket-protocol": "ginus.v1, auth.test-sidecar-token",
}


def command(ws, name, **payload):
    key = str(uuid4())
    ws.send_json({"request_id": key, "type": name, "payload": payload})
    while True:
        frame = ws.receive_json()
        if frame.get("request_id") == key:
            return frame


def status(ws, expected):
    while True:
        event = ws.receive_json()
        if event.get("phase") in ("interrupted", "completed", "failed", "cancelled"):
            assert event["display_status"] == expected, event
            return event


def subscribe(ws, sid):
    reply = command(ws, "session.subscribe", session_id=sid)
    return reply["payload"]


@pytest.fixture
def chat(tmp_path, monkeypatch, request):
    monkeypatch.setenv("GINUS_API_TOKEN", "test-sidecar-token")
    monkeypatch.setenv("GINUS_CONFIG_FILE", str(tmp_path / "config.json"))
    clock = Mock(return_value=datetime(2026, 12, 15, tzinfo=UTC))
    app = create_app(tmp_path, 18765, clock=clock)
    root = tmp_path / "work"
    ConfigStore(app.state.config_path).set_workspace_root(str(root))
    with TestClient(app, base_url="http://127.0.0.1:18765") as client:
        service = app.state.agent_service
        service.scheduler.capacity = asyncio.Semaphore(1)
        factory = service.executor.factory
        model = Mock(spec=["bind_tools", "ainvoke"])
        model.bind_tools.return_value = model
        model.ainvoke = AsyncMock(
            side_effect=[
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "a",
                            "name": "write_file",
                            "args": {"path": "./a.txt", "content": "文" * 2001},
                        },
                        *getattr(request, "param", []),
                    ],
                ),
                AIMessage(content="done"),
                AIMessage(content="done"),
            ]
        )
        monkeypatch.setattr(factory, "_model", lambda **kwargs: model)
        monkeypatch.setattr(factory, "_api_key", lambda provider: None)
        provider = ProviderRepository(app.state.app_db_path).create(
            {
                "name": "test",
                "base_url": "https://example.com",
                "enabled": True,
                "models": [{"name": "one"}],
            }
        )

        def create(ws):
            sid = str(uuid4())
            reply = command(
                ws,
                "session.create",
                session_id=sid,
                provider_id=provider["provider_id"],
                agent_type="agent",
                title="test",
                model="one",
            )
            assert reply["type"] == "ack", reply
            subscribe(ws, sid)
            return sid

        with client.websocket_connect("/v1/ws", headers=HEADERS) as ws:
            sid = create(ws)
            sent = command(ws, "message.send", session_id=sid, text="同意")
            event = status(ws, "waiting_approval")
            assert event["run_id"] == sent["payload"]["run_id"]
            assert event["interrupt"] == event["approval"]
            assert not list((root / sid).iterdir())
            assert not service.scheduler.tasks and not service.scheduler.executions
            assert not service.scheduler.cancel
        target = {"session_id": sid, "run_id": event["run_id"]}
        with client.websocket_connect("/v1/ws", headers=HEADERS) as ws:
            snapshot = subscribe(ws, sid)
            assert len(snapshot["messages"]) == 1
            active = snapshot["active_run"]
            assert active["display_status"] == "waiting_approval"
            assert active["approval"] == event["approval"]
            yield (
                client,
                ws,
                create,
                target,
                active["approval"],
                root / sid / "a.txt",
                clock,
                model,
            )


def test_subscribe_and_decide(chat):
    client, ws, create, target, approval, path, clock, model = chat
    sid = target["session_id"]
    value = approval["value"]
    assert set(value) == {"type", "tool_name", "target", "preview", "expires_at"}
    assert value["preview"] == {
        "operation": "create",
        "bytes": 6003,
        "text": "文" * 2001,
        "impact": "创建新文件",
    }
    assert (
        command(ws, "message.send", session_id=sid, text="同意")["error"]["code"]
        == "run_open"
    )
    assert command(ws, "run.resume", **target)["error"]["code"] == "approval_required"
    payload = dict(**target, decision="approve", interrupt_id=approval["interrupt_id"])
    assert command(ws, "run.decide", **payload, args={})["type"] == "error"
    assert (
        command(ws, "run.decide", **(payload | {"interrupt_id": "old"}))["error"][
            "code"
        ]
        == "interrupt_not_found"
    )
    with client.websocket_connect("/v1/ws", headers=HEADERS) as other:
        second = create(other)
        assert (
            command(other, "run.decide", **(payload | {"session_id": second}))["type"]
            == "error"
        )
        command(other, "message.send", session_id=second, text="hello")
        status(other, "completed")
    clock.return_value += timedelta(minutes=9)
    assert command(ws, "run.decide", **payload)["type"] == "ack"
    status(ws, "completed")
    assert path.read_text() == "文" * 2001
    assert model.ainvoke.await_count == 3
    records = subscribe(ws, sid)["messages"]
    assert [row["role"] for row in records] == ["user", "assistant"]
    assert records[-1]["run_id"] == target["run_id"]


def test_concurrent_decisions(chat):
    client, ws, _, target, approval, path, *_ = chat
    start = Barrier(2)

    def decide(sock, decision):
        start.wait(timeout=5)
        return command(
            sock,
            "run.decide",
            **target,
            interrupt_id=approval["interrupt_id"],
            decision=decision,
        )

    with (
        client.websocket_connect("/v1/ws", headers=HEADERS) as first,
        client.websocket_connect("/v1/ws", headers=HEADERS) as other,
        ThreadPoolExecutor(2) as pool,
    ):
        accepted = pool.submit(decide, first, "approve")
        rejected = pool.submit(decide, other, "reject")
        replies = [accepted.result(), rejected.result()]
    assert sorted(r["type"] for r in replies) == ["ack", "error"]
    status(ws, "completed")
    assert path.exists() == (replies[0]["type"] == "ack")


@pytest.mark.parametrize("action", ["reject", "dismiss"])
def test_expiry_boundary(chat, action):
    _, ws, _, target, approval, path, clock, _ = chat
    clock.return_value += timedelta(minutes=10)
    payload = dict(**target, interrupt_id=approval["interrupt_id"])
    reply = command(ws, "run.decide", **payload, decision="approve")
    assert reply["error"]["code"] == "approval_expired"
    active = subscribe(ws, target["session_id"])["active_run"]
    assert active["allowed_actions"] == ["reject", "run.dismiss"]
    if action == "reject":
        assert command(ws, "run.decide", **payload, decision=action)["type"] == "ack"
        status(ws, "completed")
    else:
        assert command(ws, "run.dismiss", **target)["type"] == "ack"
    assert command(ws, "run.decide", **payload, decision="approve")["type"] == "error"
    assert not path.exists()


def test_expiry_while_queued(chat):
    client, ws, _, target, approval, path, clock, model = chat
    capacity = client.app.state.agent_service.scheduler.capacity
    client.portal.call(capacity.acquire)
    try:
        reply = command(
            ws,
            "run.decide",
            **target,
            interrupt_id=approval["interrupt_id"],
            decision="approve",
        )
        assert reply["type"] == "ack"
        clock.return_value += timedelta(minutes=10)
    finally:
        client.portal.call(capacity.release)
    status(ws, "completed")
    assert not path.exists()
    assert "approval_expired" in model.ainvoke.call_args.args[0][-1].content


def test_fingerprint_change_keeps_checkpoint(chat, monkeypatch):
    _, ws, _, target, approval, path, _, model = chat
    monkeypatch.setattr(
        "ginus.agent.factory.compute_fingerprint", lambda **kwargs: "changed"
    )
    reply = command(
        ws,
        "run.decide",
        **target,
        interrupt_id=approval["interrupt_id"],
        decision="approve",
    )
    assert reply["type"] == "ack"
    event = status(ws, "interrupted")
    assert event["reason_code"] == "run_state_changed"
    assert event["allowed_actions"] == ["run.dismiss"]
    assert not path.exists() and model.ainvoke.await_count == 1
    snapshot = subscribe(ws, target["session_id"])
    assert len(snapshot["messages"]) == 1
    assert snapshot["active_run"]["approval"] == approval


def test_dismiss_then_new_turn_requires_new_approval(chat):
    _, ws, _, target, approval, path, _, model = chat
    assert command(ws, "run.dismiss", **target)["type"] == "ack"
    sid = target["session_id"]
    snapshot = subscribe(ws, sid)
    assert snapshot["active_run"] is None
    assert len(snapshot["messages"]) == 2
    assert snapshot["messages"][-1]["status"] == "cancelled"
    model.ainvoke.side_effect = [
        AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "a",
                    "name": "write_file",
                    "args": {"path": "./a.txt", "content": "文" * 2001},
                }
            ],
        )
    ]
    assert command(ws, "message.send", session_id=sid, text="同意")["type"] == "ack"
    event = status(ws, "waiting_approval")
    assert event["run_id"] != target["run_id"]
    assert event["approval"]["interrupt_id"] != approval["interrupt_id"]
    assert not path.exists()


def test_deleted_session_cannot_decide(chat):
    client, ws, _, target, approval, path, _, _ = chat
    service = client.app.state.agent_service
    client.portal.call(service.delete_session, target["session_id"])
    reply = command(
        ws,
        "run.decide",
        **target,
        interrupt_id=approval["interrupt_id"],
        decision="approve",
    )
    assert reply["type"] == "error"
    assert not path.exists()


@pytest.mark.parametrize(
    "chat",
    [[{"id": "b", "name": "write_file", "args": {"path": "b.txt", "content": "B"}}]],
    indirect=True,
)
@pytest.mark.parametrize("stop", ["before", "after", "dismiss", "unknown"])
def test_stop_between_writes(chat, stop, monkeypatch):
    from ginus.tools.registry import REGISTRY

    _, ws, _, target, approval, path, _, model = chat
    entered, release = Event(), Event()
    entry = REGISTRY["write_file"]

    def controlled(args, runtime):
        if stop == "dismiss":
            return entry.impl(args, runtime)
        if stop == "after":
            result = entry.impl(args, runtime)
        entered.set()
        assert release.wait(5)
        if stop == "unknown":
            raise OSError("outcome uncertain")
        return result if stop == "after" else entry.impl(args, runtime)

    monkeypatch.setitem(REGISTRY, "write_file", replace(entry, impl=controlled))
    assert (
        command(
            ws,
            "run.decide",
            **target,
            interrupt_id=approval["interrupt_id"],
            decision="approve",
        )["type"]
        == "ack"
    )
    if stop == "dismiss":
        status(ws, "waiting_approval")
        assert command(ws, "run.dismiss", **target)["type"] == "ack"
    else:
        try:
            assert entered.wait(5)
            assert command(ws, "run.cancel", **target)["type"] == "ack"
        finally:
            release.set()
        status(ws, "failed" if stop == "unknown" else "cancelled")
    records = subscribe(ws, target["session_id"])["messages"]
    assert [row["role"] for row in records] == ["user", "assistant"]
    text = records[-1]["content"][0]["text"]
    if stop in ("after", "dismiss"):
        assert (
            path.name in text and hashlib.sha256(path.read_bytes()).hexdigest() in text
        )
    else:
        assert not path.exists()
    if stop == "unknown":
        assert "检查目标文件" in text
    assert not path.with_name("b.txt").exists()
    assert model.ainvoke.await_count == 1
