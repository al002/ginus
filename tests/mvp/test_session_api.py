import sqlite3
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from ginus.api.app import create_app
from ginus.persistence.app_db.providers import ProviderRepository
from ginus.persistence.app_db.sessions import SessionRepository
from ginus.persistence.app_db.workspaces import WorkspaceRepository

PORT = 18765
BASE_URL = f"http://127.0.0.1:{PORT}"
HEADERS = {
    "Origin": "http://127.0.0.1:1420",
    "Authorization": "Bearer test-sidecar-token",
}


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("GINUS_API_TOKEN", "test-sidecar-token")
    monkeypatch.setenv("GINUS_CONFIG_FILE", str(tmp_path / "config.json"))
    return create_app(tmp_path, PORT)


@pytest.fixture
def client(app):
    with TestClient(app, base_url=BASE_URL, headers=HEADERS) as client:
        yield client


def seed_session(database, workspace_path):
    provider = ProviderRepository(database).create(
        {
            "name": "test",
            "base_url": "https://example.com",
            "models": [{"name": "chosen", "enabled": True}],
            "enabled": True,
        }
    )
    workspace = WorkspaceRepository(database).create(
        {
            "name": "test",
            "root_path": str(workspace_path),
            "root_identity": "workspace:identity",
        }
    )
    return SessionRepository(database).create(
        {
            "workspace_id": workspace["workspace_id"],
            "provider_id": provider["provider_id"],
            "model": "chosen",
            "agent_type": "agent",
            "title": "Original title",
        }
    )


@pytest.fixture
def session(client, app, tmp_path):
    return seed_session(app.state.app_db_path, tmp_path)


@pytest.fixture
def root(tmp_path):
    return {
        "root_id": str(uuid4()),
        "root_path": str(tmp_path / "extra"),
        "root_identity": "extra:identity",
        "state": "available",
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }


def test_list_get_update_delete_and_restart(app, tmp_path):
    with TestClient(app, base_url=BASE_URL, headers=HEADERS) as client:
        assert client.get("/v1/sessions").json() == []
        session = seed_session(app.state.app_db_path, tmp_path)
        path = f"/v1/sessions/{session['session_id']}"
        response = client.get(path)
        assert response.status_code == 200
        created = response.json()
        assert set(created) == set(session)
        for field in ("session_id", "workspace_id", "provider_id", "model", "title"):
            assert created[field] == session[field]
        assert created["extra_roots"] == []
        assert created["deletion_state"] == "active"
        summary = created | {"display_status": "idle"}
        assert client.get("/v1/sessions").json() == [summary]
        assert client.get("/v1/sessions?limit=1").json() == [summary]
        assert client.get("/v1/sessions?offset=1").json() == []
        for query in ("limit=0", "limit=101", "offset=-1"):
            assert client.get(f"/v1/sessions?{query}").status_code == 422
        response = client.patch(path, json={"title": "  Renamed  "})
        assert response.status_code == 200
        updated = response.json()
        assert updated == {
            **created,
            "title": "Renamed",
            "updated_at": updated["updated_at"],
        }
        assert updated["updated_at"] >= created["updated_at"]

    with TestClient(app, base_url=BASE_URL, headers=HEADERS) as client:
        assert client.get(path).json() == updated
        response = client.delete(path)
        assert response.status_code == 204
        assert response.content == b""
        assert client.get(path).status_code == 404
        assert client.get("/v1/sessions").json() == []
        assert client.delete(path).status_code == 404

    assert (
        ProviderRepository(app.state.app_db_path).get(session["provider_id"])
        is not None
    )
    with sqlite3.connect(app.state.app_db_path) as connection:
        assert connection.execute("SELECT count(*) FROM workspaces").fetchone()[0] == 1


def test_update_and_clear_extra_roots(client, session, root, app):
    path = f"/v1/sessions/{session['session_id']}"
    response = client.patch(path, json={"extra_roots": [root]})
    assert response.status_code == 200
    assert response.json()["extra_roots"] == [root]
    assert response.json()["title"] == session["title"]
    assert client.get(path).json()["extra_roots"] == [root]
    assert SessionRepository(app.state.app_db_path).get(session["session_id"])[
        "extra_roots"
    ] == [root]

    response = client.patch(path, json={"title": "Updated", "extra_roots": []})
    assert response.status_code == 200
    assert response.json()["title"] == "Updated"
    assert response.json()["extra_roots"] == []


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"title": ""},
        {"title": " "},
        {"title": None},
        {"title": 1},
        {"extra_roots": None},
        {"extra_roots": {}},
        {"extra_roots": [None]},
        {"extra_roots": [{}]},
        {"extra_roots": "[]"},
        {"session_id": str(uuid4())},
        {"workspace_id": str(uuid4())},
        {"provider_id": str(uuid4())},
        {"task_id": str(uuid4())},
        {"model": "other"},
        {"deletion_state": "deleting"},
        {"messages_relpath": "messages.jsonl"},
        {"created_at": "2026-12-11T00:00:00Z"},
        {"unknown": "value"},
    ],
)
def test_invalid_updates_do_not_modify_session(client, session, changes, app):
    path = f"/v1/sessions/{session['session_id']}"
    assert client.patch(path, json=changes).status_code == 422
    assert (
        SessionRepository(app.state.app_db_path).get(session["session_id"]) == session
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"root_id": "workspace"},
        {"root_path": "relative/path"},
        {"root_identity": " "},
        {"state": "invalid"},
        {"created_at": "invalid"},
        {"unknown": True},
    ],
)
def test_invalid_root_metadata(client, session, root, changes):
    path = f"/v1/sessions/{session['session_id']}"
    response = client.patch(path, json={"extra_roots": [{**root, **changes}]})
    assert response.status_code == 422
    assert client.get(path).json()["extra_roots"] == []


@pytest.mark.parametrize("field", ["root_id", "root_path", "root_identity"])
def test_duplicate_roots(client, session, root, field):
    other = {
        **root,
        "root_id": str(uuid4()),
        "root_path": root["root_path"] + "-other",
        "root_identity": "other:identity",
    }
    other[field] = root[field]
    path = f"/v1/sessions/{session['session_id']}"
    assert client.patch(path, json={"extra_roots": [root, other]}).status_code == 422
    assert client.get(path).json()["extra_roots"] == []


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
@pytest.mark.parametrize("session_id", [str(uuid4()), "invalid"])
def test_missing_and_invalid_session_ids(client, method, session_id):
    arguments = {"json": {"title": "Updated"}} if method == "patch" else {}
    response = getattr(client, method)(f"/v1/sessions/{session_id}", **arguments)
    if session_id == "invalid":
        assert response.status_code == 422
    else:
        assert response.status_code == 404
        assert response.json() == {"detail": "session_not_found"}


def test_deleting_session_and_list_filter(client, session, app):
    repository = SessionRepository(app.state.app_db_path)
    repository.prepare_delete(session["session_id"])
    path = f"/v1/sessions/{session['session_id']}"
    assert client.get(path).json()["deletion_state"] == "deleting"
    response = client.patch(path, json={"title": "Rejected"})
    assert response.status_code == 409
    assert response.json() == {"detail": "session_deleting"}
    assert client.get("/v1/sessions?deletion_state=active").json() == []
    assert len(client.get("/v1/sessions?deletion_state=deleting").json()) == 1
    assert client.get("/v1/sessions?deletion_state=invalid").status_code == 422
    assert client.delete(path).status_code == 204
    assert repository.get(session["session_id"]) is None


def test_failed_delete_can_be_retried(client, session, app, monkeypatch):
    repository = SessionRepository(app.state.app_db_path)
    path = f"/v1/sessions/{session['session_id']}"

    def fail_delete(self, session_id):
        assert repository.get(session_id)["deletion_state"] == "deleting"
        raise sqlite3.OperationalError("temporary deletion failure")

    with monkeypatch.context() as patch:
        patch.setattr(SessionRepository, "delete", fail_delete)
        with pytest.raises(
            sqlite3.OperationalError, match="temporary deletion failure"
        ):
            client.delete(path)
    assert repository.get(session["session_id"])["deletion_state"] == "deleting"
    assert client.delete(path).status_code == 204
    assert repository.get(session["session_id"]) is None


@pytest.mark.parametrize("method", ["list", "get", "patch", "delete"])
def test_session_routes_require_token_host_and_origin(client, session, method, app):
    path = "/v1/sessions"
    if method != "list":
        path += f"/{session['session_id']}"
    arguments = {"json": {"title": "Updated"}} if method == "patch" else {}
    for headers, expected in [
        ({"Authorization": ""}, 401),
        ({"Host": "localhost:18765"}, 403),
        ({"Origin": "https://example.com"}, 403),
    ]:
        response = client.request(
            "GET" if method == "list" else method.upper(),
            path,
            headers=headers,
            **arguments,
        )
        assert response.status_code == expected
    assert (
        SessionRepository(app.state.app_db_path).get(session["session_id"]) == session
    )


def test_create_endpoint_is_not_exposed(client):
    assert client.post("/v1/sessions", json={}).status_code == 405
    assert client.get("/v1/sessions").json() == []
