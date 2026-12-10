import logging
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from ginus.api.app import create_app
from starlette.websockets import WebSocketDisconnect

ORIGIN = "http://127.0.0.1:1420"
PORT = 18765
WS_HEADERS = {"origin": ORIGIN, "host": f"127.0.0.1:{PORT}"}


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
    with caplog.at_level(logging.INFO, logger="ginus"):
        with client.websocket_connect("/v1/ws", headers=WS_HEADERS) as ws:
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
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect(
            "/v1/ws",
            headers={
                **WS_HEADERS,
                "origin": "https://untrusted.example",
            },
        ):
            pass
    assert error.value.code == 1008
