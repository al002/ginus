import logging
import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from ginus.api.app import ALLOWED_ORIGIN_RE, create_app
from ginus.api.websocket import create_websocket_router
from ginus.persistence.app_db.providers import ProviderRepository

ORIGIN = "http://127.0.0.1:1420"
PORT = 18765
WS_HEADERS = {
    "origin": ORIGIN,
    "host": f"127.0.0.1:{PORT}",
    "sec-websocket-protocol": "ginus.v1, auth.test-sidecar-token",
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("GINUS_API_TOKEN", "test-sidecar-token")
    app = create_app(tmp_path, PORT)
    with TestClient(app, base_url=f"http://127.0.0.1:{PORT}") as test_client:
        yield test_client


def test_health_and_origin(client):
    response = client.get("/v1/health", headers={"Origin": ORIGIN})
    assert response.status_code == 200
    assert response.json() == {"ready": True, "protocol_version": 1}
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert (
        client.get(
            "/v1/health", headers={"Origin": "https://untrusted.example"}
        ).status_code
        == 403
    )
    preflight = client.options(
        "/v1/health",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert preflight.status_code == 200


def test_debug_message(client, caplog):
    message_id = str(uuid4())
    request_id = str(uuid4())
    with (
        caplog.at_level(logging.INFO, logger="ginus"),
        client.websocket_connect("/v1/ws", headers=WS_HEADERS) as ws,
    ):
        assert ws.receive_json()["type"] == "ready"
        ws.send_json(
            {
                "type": "debug.send",
                "request_id": request_id,
                "payload": {"message_id": message_id, "text": "你好 Ginus"},
            }
        )
        assert ws.receive_json() == {
            "type": "ack",
            "request_id": request_id,
            "command": "debug.send",
            "payload": {
                "message_id": message_id,
                "text": "server received：你好 Ginus",
            },
        }
    assert message_id in caplog.text
    assert "你好 Ginus" in caplog.text


def test_ws_origin_rejected(client):
    with (
        pytest.raises(WebSocketDisconnect) as error,
        client.websocket_connect(
            "/v1/ws",
            headers={
                **WS_HEADERS,
                "origin": "https://untrusted.example",
            },
        ),
    ):
        pass
    assert error.value.code == 1008


def test_ping_returns_matching_pong_ack(client):
    request_id = str(uuid4())
    with client.websocket_connect("/v1/ws", headers=WS_HEADERS) as ws:
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "ping", "request_id": request_id, "payload": {}})
        assert ws.receive_json() == {
            "type": "ack",
            "request_id": request_id,
            "command": "ping",
            "payload": {"pong": True},
        }


def test_unknown_websocket_command_uses_dispatch_error(client):
    request_id = str(uuid4())
    with client.websocket_connect("/v1/ws", headers=WS_HEADERS) as ws:
        ws.receive_json()
        ws.send_json(
            {"type": "session.unknown", "request_id": request_id, "payload": {}}
        )
        assert ws.receive_json() == {
            "type": "error",
            "request_id": request_id,
            "error": {
                "code": "invalid_command",
                "message": "Invalid command",
                "retryable": False,
            },
        }


def test_connection_closes_after_heartbeat_timeout(tmp_path):
    app = FastAPI()
    app.state.app_db_path = tmp_path / "app.sqlite3"
    app.state.config_path = tmp_path / "config.json"
    app.include_router(
        create_websocket_router(PORT, ALLOWED_ORIGIN_RE, b"test-sidecar-token", heartbeat_timeout_seconds=0.01)
    )
    with (
        pytest.raises(WebSocketDisconnect) as error,
        TestClient(app).websocket_connect("/v1/ws", headers=WS_HEADERS) as ws,
    ):
        assert ws.receive_json()["type"] == "ready"
        ws.receive_json()
    assert error.value.code == 4408
    assert error.value.reason == "heartbeat_timeout"


def test_ping_keeps_connection_alive(tmp_path):
    app = FastAPI()
    app.state.app_db_path = tmp_path / "app.sqlite3"
    app.state.config_path = tmp_path / "config.json"
    app.include_router(
        create_websocket_router(PORT, ALLOWED_ORIGIN_RE, b"test-sidecar-token", heartbeat_timeout_seconds=0.1)
    )
    with TestClient(app).websocket_connect("/v1/ws", headers=WS_HEADERS) as ws:
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "ping", "request_id": str(uuid4()), "payload": {}})
        assert ws.receive_json()["payload"] == {"pong": True}
        ws.send_json({"type": "ping", "request_id": str(uuid4()), "payload": {}})
        assert ws.receive_json()["payload"] == {"pong": True}


@pytest.fixture
def session_app(tmp_path, monkeypatch):
    monkeypatch.setenv("GINUS_API_TOKEN", "test-sidecar-token")
    monkeypatch.setenv("GINUS_CONFIG_FILE", str(tmp_path / "config.json"))
    return create_app(tmp_path, PORT)


def session_create_payload(provider_id, *, session_id=None, model="chosen", title="New session"):
    return {
        "session_id": session_id or str(uuid4()),
        "provider_id": provider_id,
        "model": model,
        "title": title,
        "content": [{"type": "text", "text": "not persisted yet"}],
    }


def seed_provider(database, models):
    return ProviderRepository(database).create(
        {
            "name": "test",
            "base_url": "https://example.com",
            "models": models,
            "enabled": True,
        }
    )


def test_session_create_creates_workspace_and_session(session_app, tmp_path):
    from ginus.configuration import ConfigStore

    workspace_root = tmp_path / "workspace-root"
    ConfigStore(tmp_path / "config.json").set_workspace_root(str(workspace_root))
    with TestClient(session_app, base_url=f"http://127.0.0.1:{PORT}") as client:
        provider = seed_provider(
            session_app.state.app_db_path, [{"name": "chosen", "enabled": True}]
        )
        payload = session_create_payload(provider["provider_id"])
        request_id = str(uuid4())
        with client.websocket_connect("/v1/ws", headers=WS_HEADERS) as ws:
            assert ws.receive_json()["type"] == "ready"
            ws.send_json(
                {"type": "session.create", "request_id": request_id, "payload": payload}
            )
            ack = ws.receive_json()
            assert ack["type"] == "ack"
            assert ack["request_id"] == request_id
            assert ack["command"] == "session.create"
            session = ack["payload"]["session"]
            workspace = ack["payload"]["workspace"]
            assert session["session_id"] == payload["session_id"]
            assert session["provider_id"] == provider["provider_id"]
            assert session["model"] == "chosen"
            assert session["title"] == payload["title"]
            assert session["extra_roots"] == []
            assert "message_id" not in session
            assert "content" not in session
            assert workspace["workspace_id"] == session["workspace_id"]
            path = workspace_root / payload["session_id"]
            assert workspace["root_path"] == str(path)
            assert path.is_dir()
            assert not (path / "messages.jsonl").exists()

            with sqlite3.connect(session_app.state.app_db_path) as connection:
                assert connection.execute("SELECT count(*) FROM workspaces").fetchone()[0] == 1
                assert connection.execute("SELECT count(*) FROM sessions").fetchone()[0] == 1


def test_session_create_is_idempotent_and_checks_conflicts(session_app):
    with TestClient(session_app, base_url=f"http://127.0.0.1:{PORT}") as client:
        provider = seed_provider(
            session_app.state.app_db_path, [{"name": "chosen", "enabled": True}]
        )
        payload = session_create_payload(provider["provider_id"])
        with client.websocket_connect("/v1/ws", headers=WS_HEADERS) as ws:
            ws.receive_json()
            for _ in range(2):
                ws.send_json(
                    {
                        "type": "session.create",
                        "request_id": str(uuid4()),
                        "payload": payload,
                    }
                )
                assert ws.receive_json()["type"] == "ack"
            ws.send_json(
                {
                    "type": "session.create",
                    "request_id": str(uuid4()),
                    "payload": {**payload, "model": "changed"},
                }
            )
            assert ws.receive_json()["error"]["code"] == "session_id_conflict"

    with sqlite3.connect(session_app.state.app_db_path) as connection:
        assert connection.execute("SELECT count(*) FROM workspaces").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM sessions").fetchone()[0] == 1


@pytest.mark.parametrize(
    "content",
    [
        None,
        "plain string",
        [],
        [{}],
        [{"type": "text"}],
        [{"type": "text", "text": ""}],
        [{"type": "image", "url": "https://example.com/image.png"}],
        [{"type": "text", "text": "valid", "message_id": str(uuid4())}],
    ],
)
def test_session_create_validates_content_without_message_id(session_app, content):
    with TestClient(session_app, base_url=f"http://127.0.0.1:{PORT}") as client:
        provider = seed_provider(
            session_app.state.app_db_path, [{"name": "chosen", "enabled": True}]
        )
        payload = session_create_payload(provider["provider_id"])
        payload["content"] = content
        with client.websocket_connect("/v1/ws", headers=WS_HEADERS) as ws:
            ws.receive_json()
            ws.send_json(
                {"type": "session.create", "request_id": str(uuid4()), "payload": payload}
            )
            assert ws.receive_json()["error"]["code"] == "invalid_command"
    with sqlite3.connect(session_app.state.app_db_path) as connection:
        assert connection.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM workspaces").fetchone()[0] == 0


@pytest.mark.parametrize(
    ("models", "model", "error_code"),
    [
        ([{"name": "disabled", "enabled": False}], "disabled", "model_disabled"),
        ([{"name": "chosen", "enabled": True}], "missing", "model_not_found"),
    ],
)
def test_session_create_rejects_invalid_model_without_orphan_workspace(
    session_app, models, model, error_code
):
    with TestClient(session_app, base_url=f"http://127.0.0.1:{PORT}") as client:
        provider = seed_provider(session_app.state.app_db_path, models)
        payload = session_create_payload(provider["provider_id"], model=model)
        with client.websocket_connect("/v1/ws", headers=WS_HEADERS) as ws:
            ws.receive_json()
            ws.send_json(
                {"type": "session.create", "request_id": str(uuid4()), "payload": payload}
            )
            assert ws.receive_json()["error"]["code"] == error_code

    with sqlite3.connect(session_app.state.app_db_path) as connection:
        assert connection.execute("SELECT count(*) FROM workspaces").fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
