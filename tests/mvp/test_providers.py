import json
import os
import sqlite3
import stat
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from ginus.api.app import create_app

PORT = 18765
BASE_URL = f"http://127.0.0.1:{PORT}"
HEADERS = {
    "Origin": "http://127.0.0.1:1420",
    "Authorization": "Bearer test-sidecar-token",
}
PAYLOAD = {
    "name": "openai",
    "base_url": "https://openrouter.ai/api/v1",
    "models": [
        {"name": "gpt-5.4-nano", "enabled": True},
        {"name": "gpt-4.1-mini", "enabled": False},
    ],
}


def test_provider_credentials(client, app, tmp_path):
    secret = "test-secret-first"
    replacement = "test-secret-replacement"
    response = client.post("/v1/providers", json={**PAYLOAD, "api_key": secret})
    assert response.status_code == 201
    assert secret not in response.text
    path = response.headers["Location"]
    credentials = tmp_path / "credentials.json"
    assert json.loads(credentials.read_text())["providers"] == {"openai": secret}
    if os.name != "nt":
        assert stat.S_IMODE(credentials.stat().st_mode) == 0o600
        assert (
            stat.S_IMODE((tmp_path / "credentials.json.lock").stat().st_mode) == 0o600
        )

    response = client.patch(path, json={"api_key": replacement})
    assert response.status_code == 200
    assert replacement not in response.text
    assert json.loads(credentials.read_text())["providers"] == {"openai": replacement}
    response = client.patch(path, json={"name": "renamed", "api_key": secret})
    assert response.status_code == 200
    assert json.loads(credentials.read_text())["providers"] == {"renamed": secret}
    assert secret.encode() not in app.state.app_db_path.read_bytes()
    assert replacement.encode() not in app.state.app_db_path.read_bytes()


def test_credentials_validation_redacts_input(client):
    response = client.post("/v1/providers", json={**PAYLOAD, "api_key": ["secret"]})
    assert response.status_code == 422
    assert "secret" not in response.text


def test_corrupt_credentials_do_not_create_provider(client, tmp_path):
    (tmp_path / "credentials.json").write_text("invalid")
    (tmp_path / "credentials.json").chmod(0o600)
    response = client.post("/v1/providers", json={**PAYLOAD, "api_key": "secret"})
    assert response.status_code == 503
    assert response.json() == {"detail": "credential_store_corrupt"}
    assert client.get("/v1/providers").json() == []


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("GINUS_API_TOKEN", "test-sidecar-token")
    monkeypatch.setenv("GINUS_CREDENTIALS_FILE", str(tmp_path / "credentials.json"))
    return create_app(tmp_path, PORT)


@pytest.fixture
def client(app):
    with TestClient(app, base_url=BASE_URL, headers=HEADERS) as client:
        yield client


@pytest.fixture
def provider(client):
    response = client.post("/v1/providers", json=PAYLOAD)
    assert response.status_code == 201
    return response.json()


def test_crud_and_restart(app):
    with TestClient(app, base_url=BASE_URL, headers=HEADERS) as client:
        assert client.get("/v1/providers").json() == []
        response = client.post("/v1/providers", json=PAYLOAD)
        assert response.status_code == 201
        created = response.json()
        UUID(created["provider_id"])
        path = f"/v1/providers/{created['name']}"
        assert response.headers["Location"] == BASE_URL + path
        assert created == {
            **PAYLOAD,
            "provider_id": created["provider_id"],
            "enabled": True,
            "created_at": created["created_at"],
            "updated_at": created["updated_at"],
        }
        assert client.get(path).json() == created
        assert client.get("/v1/providers").json() == [created]
        response = client.patch(
            path,
            json={
                "name": "  Renamed  ",
                "models": [{"name": "other", "enabled": True}],
                "api_key": "test-renamed-key",
            },
        )
        assert response.status_code == 200
        updated = response.json()
        assert updated["name"] == "Renamed"
        assert updated["models"] == [{"name": "other", "enabled": True}]
        assert updated["created_at"] == created["created_at"]
        assert updated["updated_at"] >= created["updated_at"]
        assert updated["base_url"] == created["base_url"]
        assert client.get(path).status_code == 404
        path = f"/v1/providers/{updated['name']}"

    with TestClient(app, base_url=BASE_URL, headers=HEADERS) as client:
        assert client.get(path).json() == updated
        response = client.delete(path)
        assert response.status_code == 204
        assert response.content == b""
        assert client.get("/v1/providers").json() == []
        assert client.get(path).status_code == 404


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
def test_missing_provider(client, method):
    arguments = {"json": {"name": "updated"}} if method == "patch" else {}
    response = getattr(client, method)(f"/v1/providers/{uuid4()}", **arguments)
    assert response.status_code == 404
    assert response.json() == {"detail": "provider_not_found"}
    assert (
        getattr(client, method)("/v1/providers/invalid", **arguments).status_code == 404
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"name": "   "},
        {"adapter": "openai_compatible"},
        {"models": [{"name": ""}]},
        {"models": [{"name": " "}]},
        {"models": [{"name": "same"}, {"name": " same "}]},
        {"models": [{"name": "model", "enabled": None}]},
        {"models": [{"name": "model", "enabled": "invalid"}]},
        {"models": [{"name": "model", "unknown": True}]},
        {"models": [{"enabled": True}]},
        {"models": ["legacy"]},
        {"models": "model"},
        {"models": [1]},
        {"models": [None]},
        {"models": None},
        {"model": "legacy"},
        {"base_url": "ftp://localhost"},
        {"base_url": "not a URL"},
        {"name": None},
        {"credential_state": "configured"},
        {"credential_ref": "credential://untrusted"},
        {"provider_id": str(uuid4())},
    ],
)
def test_create_validation(client, changes):
    response = client.post("/v1/providers", json={**PAYLOAD, **changes})
    assert response.status_code == 422
    assert client.get("/v1/providers").json() == []


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"name": " "},
        {"models": None},
        {"models": [{"name": ""}]},
        {"models": [{"name": " "}]},
        {"models": [{"name": "same"}, {"name": " same "}]},
        {"models": [{"name": "model", "enabled": None}]},
        {"models": [{"name": "model", "enabled": "invalid"}]},
        {"models": [{"name": "model", "unknown": True}]},
        {"models": [{"enabled": True}]},
        {"models": ["legacy"]},
        {"models": "model"},
        {"models": [1]},
        {"models": [None]},
        {"model": "legacy"},
        {"enabled": None},
        {"base_url": None},
        {"base_url": "file:///tmp/test"},
        {"adapter": "ollama"},
        {"credential_version": str(uuid4())},
    ],
)
def test_patch_validation(client, provider, changes):
    path = f"/v1/providers/{provider['name']}"
    assert client.patch(path, json=changes).status_code == 422
    assert client.get(path).json() == provider


def test_enabled_configuration(client):
    response = client.post("/v1/providers", json={**PAYLOAD, "enabled": False})
    assert response.status_code == 201
    provider = response.json()
    assert provider["enabled"] is False
    path = f"/v1/providers/{provider['name']}"
    for enabled in (False, True):
        response = client.patch(path, json={"enabled": enabled})
        assert response.status_code == 200
        assert response.json()["enabled"] is enabled
        provider = response.json()
    assert client.delete(path).status_code == 204
    assert client.delete(path).status_code == 404


@pytest.mark.parametrize("model_fields", [{}, {"models": []}])
def test_create_without_models(client, model_fields):
    response = client.post(
        "/v1/providers",
        json={
            "name": "empty",
            "base_url": PAYLOAD["base_url"],
            **model_fields,
        },
    )
    assert response.status_code == 201
    assert response.json()["models"] == []
    assert client.get(response.headers["Location"]).json() == response.json()


def test_models_normalization_and_individual_enabled_state(client, app):
    response = client.post(
        "/v1/providers",
        json={
            **PAYLOAD,
            "models": [{"name": " first "}, {"name": "second", "enabled": False}],
        },
    )
    assert response.status_code == 201
    path = response.headers["Location"]
    models = [
        {"name": "first", "enabled": True},
        {"name": "second", "enabled": False},
    ]
    assert response.json()["models"] == models
    assert client.patch(path, json={"enabled": False}).json()["models"] == models

    models[0]["enabled"] = False
    models[1]["enabled"] = True
    response = client.patch(path, json={"models": models})
    assert response.status_code == 200
    assert response.json()["enabled"] is False
    assert response.json()["models"] == models
    assert client.get(path).json()["models"] == models
    assert client.get("/v1/providers").json()[0]["models"] == models

    response = client.patch(path, json={"models": [{"name": " third "}]})
    assert response.status_code == 200
    assert response.json()["models"] == [{"name": "third", "enabled": True}]
    with sqlite3.connect(app.state.app_db_path) as connection:
        stored = connection.execute("SELECT models FROM providers").fetchone()[0]
    assert json.loads(stored) == [{"name": "third", "enabled": True}]

    response = client.patch(path, json={"models": []})
    assert response.status_code == 200
    assert response.json()["models"] == []
    assert client.get(path).json()["models"] == []


def test_create_name_conflict(client, provider):
    response = client.post("/v1/providers", json={**PAYLOAD, "name": "  openai  "})
    assert response.status_code == 409
    assert response.json() == {"detail": "provider_name_conflict"}
    assert client.get("/v1/providers").json() == [provider]
    response = client.post("/v1/providers", json={**PAYLOAD, "name": "OpenAI"})
    assert response.status_code == 201
    assert response.json()["name"] == "OpenAI"


def test_update_name_conflict_rolls_back(client, provider):
    response = client.post("/v1/providers", json={**PAYLOAD, "name": "ollama"})
    assert response.status_code == 201
    other = response.json()
    path = f"/v1/providers/{other['name']}"
    response = client.patch(
        path,
        json={
            "name": "  openai  ",
            "models": [{"name": "changed", "enabled": True}],
            "enabled": True,
        },
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "provider_name_conflict"}
    assert client.get(path).json() == other
    response = client.patch(path, json={"name": "ollama"})
    assert response.status_code == 200
    assert client.get(f"/v1/providers/{provider['name']}").json() == provider


def test_delete_referenced_provider(client, provider, tmp_path):
    workspace_id, session_id = str(uuid4()), str(uuid4())
    with sqlite3.connect(tmp_path / "data/app.sqlite3") as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute(
            """INSERT INTO workspaces (
                workspace_id, name, root_path, root_identity, created_at
            ) VALUES (?, 'test', ?, 'test-identity', ?)""",
            (workspace_id, str(tmp_path), provider["created_at"]),
        )
        connection.execute(
            """INSERT INTO sessions (
                session_id, workspace_id, provider_id, model, title,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'test', ?, ?)""",
            (
                session_id,
                workspace_id,
                provider["provider_id"],
                provider["models"][0]["name"],
                provider["created_at"],
                provider["created_at"],
            ),
        )
    path = f"/v1/providers/{provider['name']}"
    response = client.delete(path)
    assert response.status_code == 409
    assert response.json() == {"detail": "provider_in_use"}
    assert client.get(path).json() == provider


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/v1/providers", PAYLOAD),
        ("GET", "/v1/providers", None),
        ("GET", f"/v1/providers/{uuid4()}", None),
        ("PATCH", f"/v1/providers/{uuid4()}", {"name": "test"}),
        ("DELETE", f"/v1/providers/{uuid4()}", None),
    ],
)
def test_routes_require_token_host_and_origin(client, method, path, body):
    for headers, expected in [
        ({"Authorization": ""}, 401),
        ({"Host": "localhost:18765"}, 403),
        ({"Origin": "https://example.com"}, 403),
    ]:
        response = client.request(method, path, json=body, headers=headers)
        assert response.status_code == expected
    assert client.get("/v1/providers").json() == []
