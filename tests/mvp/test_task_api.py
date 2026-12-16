import asyncio
from datetime import datetime, timedelta
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from ginus.api.app import create_app
from ginus.configuration import ConfigStore
from ginus.persistence.app_db.providers import ProviderRepository

BASE = "http://127.0.0.1:18765"
HEADERS = {
    "Origin": "http://127.0.0.1:1420",
    "Authorization": "Bearer test-sidecar-token",
}
TASKS = "/v1/tasks"


@pytest.fixture
def clock():
    return Mock(return_value=datetime.fromisoformat("2026-12-15T00:00Z"))


@pytest.fixture
def app(tmp_path, monkeypatch, clock):
    monkeypatch.setenv("GINUS_API_TOKEN", "test-sidecar-token")
    monkeypatch.setenv("GINUS_CONFIG_FILE", str(tmp_path / "config.json"))
    app = create_app(tmp_path, 18765, clock=clock)
    ConfigStore(app.state.config_path).set_workspace_root(str(tmp_path / "work"))
    return app


@pytest.fixture
def client(app):
    with TestClient(app, base_url=BASE, headers=HEADERS) as client:
        yield client


@pytest.fixture
def payload(client, app):
    provider = ProviderRepository(app.state.app_db_path).create(
        {
            "name": "test",
            "base_url": "https://example.com",
            "enabled": True,
            "models": [{"name": "one"}],
        }
    )
    return {
        "name": "Report",
        "prompt": "private task",
        "provider_id": provider["provider_id"],
        "model": "one",
        "agent_type": "agent",
        "frequency": "daily",
        "weekday": None,
        "local_time": "09:00",
        "timezone": "Asia/Shanghai",
        "enabled": False,
    }


@pytest.fixture
def path(client, payload):
    response = client.post(TASKS, json=payload)
    assert response.status_code == 201
    task = response.json()
    assert task["enabled"] is False and task["next_run_at"] is None
    return f"{TASKS}/{UUID(task['task_id'])}"


def test_before_startup(app):
    client = TestClient(app, base_url=BASE)
    assert client.get(TASKS).status_code == 401
    response = client.get(TASKS, headers=HEADERS)
    assert response.status_code == 503
    assert response.json() == {"detail": "service_not_ready"}


def test_configuration(app, client, path, payload, clock):
    # Keep the overdue plan unclaimed while testing idempotent configuration edits.
    client.portal.call(app.state.task_scheduler.stop)
    service = app.state.task_service
    original = client.get(path).json()
    assert original.items() >= payload.items()
    clock.return_value += timedelta(minutes=1)
    other = client.post(TASKS, json=payload).json()
    assert client.get(TASKS).json() == [other, original]
    enabled = client.patch(path + "/enabled", json={"enabled": True}).json()
    assert enabled["enabled"] is True
    planned = datetime.fromisoformat(enabled["next_run_at"])
    assert planned == datetime.fromisoformat("2026-12-15T01:00Z")
    assert planned == datetime.fromisoformat(
        service.repository.get(original["task_id"])["next_run_at"]
    )
    clock.return_value += timedelta(hours=2)
    assert client.patch(path + "/enabled", json={"enabled": True}).json() == enabled
    changed = payload | {"enabled": True, "name": "Updated"}
    updated = client.put(path, json=changed).json()
    assert updated.items() >= changed.items()
    assert updated["next_run_at"] == enabled["next_run_at"]
    assert client.get(TASKS).json() == [updated, other]
    assert (
        client.patch(path + "/enabled", json={"enabled": False}).json()["next_run_at"]
        is None
    )
    assert app.state.task_service is service


def test_validation(client, path, payload):
    invalid = [{k: v for k, v in payload.items() if k != field} for field in payload]
    invalid.extend(
        payload | {k: "private"}
        for k in (
            "task_id",
            "created_at",
            "updated_at",
            "next_run_at",
            "last_launch_error",
            "workspace_root",
            "unknown",
        )
    )
    invalid.extend([payload | {"enabled": 1}, payload | {"timezone": "invalid/zone"}])
    for request, url in ((client.post, TASKS), (client.put, path)):
        for body in invalid:
            response = request(url, json=body)
            assert response.status_code == 422
            assert all(
                "input" not in e and "ctx" not in e for e in response.json()["detail"]
            )
            assert "private" not in response.text
    for body in (
        {},
        {"enabled": 1},
        {"enabled": "true"},
        {"enabled": True, "name": "x"},
    ):
        assert client.patch(path + "/enabled", json=body).status_code == 422
    assert client.get(TASKS + "/bad").status_code == 422
    for limit in (0, 101):
        assert (
            client.get(path + "/sessions", params={"limit": limit}).status_code == 422
        )
    bad = client.get(path + "/sessions?cursor=bad")
    assert bad.status_code == 422 and bad.json() == {"detail": "invalid_cursor"}


@pytest.fixture
def blocked_model(app, client, monkeypatch):
    entered, release = asyncio.Event(), asyncio.Event()

    async def invoke(*args, **kwargs):
        entered.set()
        await asyncio.wait_for(release.wait(), 10)
        return AIMessage(content="done")

    factory = app.state.agent_service.executor.factory
    model = Mock(spec=["ainvoke", "bind_tools"])
    model.ainvoke = invoke
    model.bind_tools.return_value = model
    monkeypatch.setattr(factory, "_model", lambda **kwargs: model)
    monkeypatch.setattr(factory, "_api_key", lambda provider: None)
    try:
        yield entered
    finally:
        client.portal.call(release.set)


def test_launch_and_subscribe(client, path, payload, blocked_model):
    response = client.post(path + "/run")
    assert response.status_code == 202
    accepted = response.json()
    assert set(accepted) == {"session_id", "run_id", "user_message_id", "status"}
    assert accepted["status"] == "running"
    sid = accepted["session_id"]
    client.portal.call(asyncio.wait_for, blocked_model.wait(), 5)
    headers = {
        "host": "127.0.0.1:18765",
        "sec-websocket-protocol": "ginus.v1, auth.test-sidecar-token",
    }
    with client.websocket_connect("/v1/ws", headers=headers) as ws:
        assert ws.receive_json()["type"] == "ready"
        ws.send_json(
            {
                "type": "session.subscribe",
                "request_id": str(uuid4()),
                "payload": {"session_id": sid},
            }
        )
        snapshot = ws.receive_json()
        assert snapshot["type"] == "session.snapshot"
        assert snapshot["active_run"]["run_id"] == accepted["run_id"]
        (user,) = snapshot["messages"]
        assert user["role"] == "user" and user["text"] == payload["prompt"]
        assert user["message_id"] == accepted["user_message_id"]


def test_lost_receipt_history_and_delete(client, path, blocked_model):
    sid = client.post(path + "/run").json()["session_id"]
    client.post(path + "/run")
    history = path + "/sessions"
    first = client.get(history, params={"limit": 1}).json()
    assert first["next_cursor"]
    second = client.get(history, params={"cursor": first["next_cursor"]}).json()
    assert second["next_cursor"] is None
    items = first["items"] + second["items"]
    assert len(items) == 2 and items[1]["session_id"] == sid
    assert items[0]["session_id"] != sid
    for item in items:
        assert item["display_status"] == "running"
        assert item["task_id"] == path.split("/")[-1]
        assert not {"messages", "approval", "args", "prompt"} & item.keys()
    deleted = client.delete(path)
    assert deleted.status_code == 204 and deleted.content == b""
    for url in (path, history):
        missing = client.get(url)
        assert missing.status_code == 404 and missing.json() == {
            "detail": "task_not_found"
        }
    assert client.get(f"/v1/sessions/{sid}").json()["task_id"] is None


def test_model_conflict(client, app, path, payload):
    ProviderRepository(app.state.app_db_path).update(
        payload["provider_id"], {"models": [{"name": "one", "enabled": False}]}
    )
    response = client.post(path + "/run")
    assert response.status_code == 409
    assert response.json() == {"detail": "model_disabled"}
    assert client.get(path).json()["last_launch_error"] == "model_disabled"
    assert client.get(path + "/sessions").json()["items"] == []


def test_failed_submission(client, app, path, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("/private/path secret-token")

    monkeypatch.setattr(app.state.agent_service.conversations, "append_user", fail)
    response = client.post(path + "/run")
    assert response.status_code == 500
    sid = UUID(response.json()["session_id"])
    assert response.json() == {"detail": "task_launch_failed", "session_id": str(sid)}
    assert client.get(path).json()["last_launch_error"] == "task_launch_failed"
    assert client.get(f"/v1/sessions/{sid}").status_code == 200
