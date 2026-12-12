import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from ginus.errors import ConflictError
from ginus.persistence.app_db.providers import ProviderRepository
from ginus.persistence.app_db.sessions import SessionRepository
from ginus.persistence.app_db.workspaces import WorkspaceRepository


@pytest.fixture
def repository(tmp_path):
    database = tmp_path / "app.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.executescript(
            Path("ginus/persistence/app_db/001_initial.sql").read_text()
        )
    return SessionRepository(database)


@pytest.fixture
def values(repository, tmp_path):
    provider = ProviderRepository(repository.database_path).create(
        {
            "name": "test",
            "base_url": "https://example.com",
            "models": [
                {"name": "chosen", "enabled": True},
                {"name": "other", "enabled": True},
                {"name": "disabled", "enabled": False},
            ],
            "enabled": True,
        }
    )
    workspace = WorkspaceRepository(repository.database_path).create(
        {"name": "test", "root_path": str(tmp_path), "root_identity": "device:inode"}
    )
    return {
        "session_id": str(uuid4()),
        "workspace_id": workspace["workspace_id"],
        "provider_id": provider["provider_id"],
        "model": "chosen",
        "title": "Session title",
    }


def test_create_and_restart(repository, values):
    session = repository.create(values)
    assert session == {
        **values,
        "extra_roots": [],
        "deletion_state": "active",
        "created_at": session["created_at"],
        "updated_at": session["created_at"],
    }
    assert datetime.fromisoformat(session["created_at"]).tzinfo == UTC
    assert "messages_relpath" not in session
    restarted = SessionRepository(repository.database_path)
    assert restarted.get(session["session_id"]) == session
    assert restarted.list() == [session]
    with sqlite3.connect(repository.database_path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(sessions)")}
        assert "model" in columns
        assert "messages_relpath" not in columns


def test_generate_session_id(repository, values):
    values.pop("session_id")
    session = repository.create(values)
    UUID(session["session_id"])
    assert repository.get(session["session_id"]) == session


def test_extra_roots_and_title_updates(repository, values, tmp_path):
    roots = [
        {
            "root_id": str(uuid4()),
            "root_path": str(tmp_path / "附加目录"),
            "root_identity": "extra:identity",
            "state": "available",
            "created_at": datetime.now(UTC).isoformat(),
        }
    ]
    session = repository.create({**values, "extra_roots": roots})
    assert session["extra_roots"] == roots
    updated = repository.update(session["session_id"], {"title": "Renamed"})
    assert updated == {
        **session,
        "title": "Renamed",
        "updated_at": updated["updated_at"],
    }
    assert updated["updated_at"] >= session["updated_at"]
    with sqlite3.connect(repository.database_path) as connection:
        stored = connection.execute("SELECT extra_roots FROM sessions").fetchone()[0]
    assert json.loads(stored) == roots

    roots[0]["state"] = "unavailable"
    assert repository.update(session["session_id"], {"extra_roots": roots})[
        "extra_roots"
    ] == roots
    assert SessionRepository(repository.database_path).get(session["session_id"])[
        "extra_roots"
    ] == roots
    cleared = repository.update(session["session_id"], {"extra_roots": []})
    assert cleared["extra_roots"] == []
    assert cleared["model"] == "chosen"
    assert cleared["created_at"] == session["created_at"]


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"provider_id": "missing"}, "provider_not_found"),
        ({"workspace_id": "missing"}, "workspace_not_found"),
        ({"model": "unknown"}, "model_not_found"),
        ({"model": "disabled"}, "model_disabled"),
    ],
)
def test_create_rejects_invalid_selection(repository, values, changes, code):
    with pytest.raises(ConflictError) as error:
        repository.create({**values, **changes})
    assert error.value.code == code
    assert repository.list() == []
    assert repository.create(values)["model"] == "chosen"


def test_disabled_provider(repository, values):
    providers = ProviderRepository(repository.database_path)
    providers.update(values["provider_id"], {"enabled": False})
    with pytest.raises(ConflictError) as error:
        repository.create(values)
    assert error.value.code == "provider_disabled"
    assert repository.list() == []


def test_provider_without_models(repository, values):
    ProviderRepository(repository.database_path).update(
        values["provider_id"], {"models": []}
    )
    with pytest.raises(ConflictError) as error:
        repository.create(values)
    assert error.value.code == "model_not_found"
    assert repository.list() == []


def test_model_snapshot_survives_provider_changes(repository, values):
    session = repository.create(values)
    ProviderRepository(repository.database_path).update(
        values["provider_id"], {"models": [], "enabled": False}
    )
    assert repository.get(session["session_id"]) == session
    assert repository.update(session["session_id"], {"title": "Still here"})[
        "model"
    ] == "chosen"


def test_duplicate_session_id_rolls_back(repository, values):
    session = repository.create(values)
    with pytest.raises(ConflictError) as error:
        repository.create({**values, "model": "other", "title": "Duplicate"})
    assert error.value.code == "session_id_conflict"
    assert repository.list() == [session]


def test_deletion_state_and_filters(repository, values):
    session = repository.create(values)
    other = repository.create({**values, "session_id": str(uuid4())})
    deleting = repository.prepare_delete(session["session_id"])
    assert deleting["deletion_state"] == "deleting"
    assert deleting["updated_at"] >= session["updated_at"]
    assert deleting["model"] == session["model"]
    assert repository.list(deletion_state="active") == [other]
    assert repository.list(deletion_state="deleting") == [deleting]
    assert repository.list() == sorted(
        [deleting, other], key=lambda row: (row["created_at"], row["session_id"])
    )
    assert (
        repository.prepare_delete(session["session_id"])["deletion_state"] == "deleting"
    )
    before = repository.get(session["session_id"])
    with pytest.raises(ConflictError) as error:
        repository.update(session["session_id"], {"title": "Rejected"})
    assert error.value.code == "session_deleting"
    assert repository.get(session["session_id"]) == before
    assert repository.delete(session["session_id"]) is True
    assert repository.delete(session["session_id"]) is False
    assert repository.get(session["session_id"]) is None
    assert repository.list(deletion_state="deleting") == []
    assert repository.list() == [other]


def test_missing_session(repository):
    session_id = str(uuid4())
    assert repository.get(session_id) is None
    assert repository.update(session_id, {"title": "Missing"}) is None
    assert repository.prepare_delete(session_id) is None
    assert repository.delete(session_id) is False


@pytest.mark.parametrize("operation", ["create", "update"])
def test_extra_roots_must_be_an_array(repository, values, operation):
    if operation == "create":
        with pytest.raises(sqlite3.IntegrityError):
            repository.create({**values, "extra_roots": {}})
        assert repository.list() == []
    else:
        session = repository.create(values)
        with pytest.raises(sqlite3.IntegrityError):
            repository.update(
                session["session_id"], {"title": "Rejected", "extra_roots": {}}
            )
        assert repository.get(session["session_id"]) == session


@pytest.mark.parametrize("model", [None, "", "   "])
def test_model_column_requires_a_name(repository, values, model):
    session = repository.create(values)
    with (
        sqlite3.connect(repository.database_path) as connection,
        pytest.raises(sqlite3.IntegrityError),
    ):
        connection.execute("UPDATE sessions SET model = ?", (model,))
    assert repository.get(session["session_id"]) == session


def test_delete_only_removes_session_metadata(repository, values, tmp_path):
    session = repository.create(values)
    message_file = tmp_path / "messages.jsonl"
    message_file.write_text("user data", encoding="utf-8")
    repository.prepare_delete(session["session_id"])
    assert repository.delete(session["session_id"]) is True
    assert message_file.read_text(encoding="utf-8") == "user data"
    assert (
        ProviderRepository(repository.database_path).get(values["provider_id"])
        is not None
    )
    with sqlite3.connect(repository.database_path) as connection:
        assert (
            connection.execute("SELECT workspace_id FROM workspaces").fetchone()[0]
            == values["workspace_id"]
        )
