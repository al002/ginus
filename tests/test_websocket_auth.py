import asyncio

import pytest

from ginus.api.app import create_app

TOKEN = "test-sidecar-token"


def handshake(app, protocols, origin="http://127.0.0.1:1420", host="127.0.0.1:8765"):
    messages = [{"type": "websocket.connect"}, {"type": "websocket.disconnect", "code": 1000}]
    sent = []

    async def receive():
        return messages.pop(0)

    async def send(message):
        sent.append(message)

    scope = {
        "type": "websocket",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "scheme": "ws",
        "path": "/v1/ws",
        "raw_path": b"/v1/ws",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", host.encode()), (b"origin", origin.encode())],
        "client": ("127.0.0.1", 1234),
        "server": ("127.0.0.1", 8765),
        "subprotocols": protocols,
    }
    asyncio.run(app(scope, receive, send))
    return sent


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("GINUS_API_TOKEN", TOKEN)
    return create_app(tmp_path, 8765)


def test_valid_token_accepts_only_fixed_protocol_and_sends_ready(app):
    app.state.ready = True
    sent = handshake(app, ["ginus.v1", f"auth.{TOKEN}"])
    assert sent[0] == {"type": "websocket.accept", "subprotocol": "ginus.v1", "headers": []}
    assert '"type":"ready"' in sent[1]["text"]
    assert TOKEN not in str(sent)


def test_authenticated_connection_is_rejected_before_startup(app):
    assert handshake(app, ["ginus.v1", f"auth.{TOKEN}"]) == [
        {"type": "websocket.close", "code": 1013, "reason": "service_not_ready"}
    ]


@pytest.mark.parametrize("protocols", [
    [], ["ginus.v1"], ["ginus.v1", "auth.wrong"],
    [f"auth.{TOKEN}"], ["ginus.v1", f"auth.{TOKEN}", "auth.wrong"],
    ["ginus.v1", "ginus.v1", f"auth.{TOKEN}"],
])
def test_rejects_missing_wrong_and_ambiguous_credentials(app, protocols):
    assert handshake(app, protocols) == [{"type": "websocket.close", "code": 1008, "reason": ""}]


@pytest.mark.parametrize("host,origin", [
    ("localhost:8765", "http://127.0.0.1:1420"),
    ("127.0.0.1:8765", "https://example.com"),
])
def test_valid_token_still_requires_host_and_origin(app, host, origin):
    assert handshake(app, ["ginus.v1", f"auth.{TOKEN}"], host=host, origin=origin)[0]["type"] == "websocket.close"


@pytest.mark.parametrize("token", ["bad token", "bad@token", "非ascii"])
def test_invalid_configured_token_fails_at_startup(monkeypatch, tmp_path, token):
    monkeypatch.setenv("GINUS_API_TOKEN", token)
    with pytest.raises(RuntimeError, match="WebSocket token characters"):
        create_app(tmp_path, 8765)
