import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from ginus.errors import ConflictError
from ginus.persistence.app_db.providers import ProviderRepository
from ginus.persistence.app_db.workspaces import WorkspaceRepository


@pytest.fixture
def repository(tmp_path):
    database = tmp_path / "app.sqlite3"
    ddl = Path("ginus/persistence/app_db/001_initial.sql").read_text()
    with sqlite3.connect(database) as connection:
        connection.executescript(ddl)
    return WorkspaceRepository(database)


@pytest.fixture
def values(tmp_path):
    return {
        "name": "Session workspace",
        "root_path": str(tmp_path / "workspaces" / str(uuid4())),
        "root_identity": "device:inode",
    }


def test_create_and_delete_persist_metadata(repository, values):
    workspace = repository.create(values)
    UUID(workspace["workspace_id"])
    assert workspace == {
        **values,
        "workspace_id": workspace["workspace_id"],
        "state": "available",
        "created_at": workspace["created_at"],
    }
    assert datetime.fromisoformat(workspace["created_at"]).tzinfo == UTC
    assert not Path(values["root_path"]).exists()

    restarted = WorkspaceRepository(repository.database_path)
    with sqlite3.connect(restarted.database_path) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute("SELECT * FROM workspaces").fetchone()
        assert dict(row) == workspace

    assert restarted.delete(workspace["workspace_id"]) is True
    assert restarted.delete(workspace["workspace_id"]) is False
    with sqlite3.connect(restarted.database_path) as connection:
        assert connection.execute("SELECT * FROM workspaces").fetchall() == []


@pytest.mark.parametrize("field", ["root_path", "root_identity"])
def test_duplicate_root_rolls_back(repository, values, field):
    workspace = repository.create(values)
    duplicate = {
        **values,
        "root_path": values["root_path"] + "-other",
        "root_identity": "other-device:inode",
    }
    duplicate[field] = values[field]
    with pytest.raises(ConflictError) as error:
        repository.create(duplicate)
    assert error.value.code == "workspace_root_conflict"
    with sqlite3.connect(repository.database_path) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute("SELECT * FROM workspaces").fetchall()
        assert [dict(row) for row in rows] == [workspace]

    other = repository.create({**duplicate, field: values[field] + "-distinct"})
    assert other["workspace_id"] != workspace["workspace_id"]


@pytest.mark.parametrize("deletion_state", ["active", "deleting"])
def test_delete_referenced_workspace(repository, values, deletion_state):
    workspace = repository.create(values)
    provider = ProviderRepository(repository.database_path).create(
        {
            "name": "test",
            "base_url": "https://example.com",
            "models": [{"name": "test-model", "enabled": True}],
            "enabled": True,
        }
    )
    session_id = str(uuid4())
    with sqlite3.connect(repository.database_path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(
            """INSERT INTO sessions (
                session_id, workspace_id, provider_id, agent_type, model, title,
                deletion_state, created_at, updated_at
            ) VALUES (?, ?, ?, 'agent', ?, ?, ?, ?, ?)""",
            (
                session_id,
                workspace["workspace_id"],
                provider["provider_id"],
                "test-model",
                "test",
                deletion_state,
                workspace["created_at"],
                workspace["created_at"],
            ),
        )

    with pytest.raises(ConflictError) as error:
        repository.delete(workspace["workspace_id"])
    assert error.value.code == "workspace_in_use"
    with sqlite3.connect(repository.database_path) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute("SELECT * FROM workspaces").fetchone()
        assert dict(row) == workspace
        assert (
            connection.execute("SELECT session_id FROM sessions").fetchone()[0]
            == session_id
        )
        connection.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))

    assert repository.delete(workspace["workspace_id"]) is True


def test_delete_preserves_workspace_files(repository, values):
    root = Path(values["root_path"])
    root.mkdir(parents=True)
    document = root / "notes.txt"
    document.write_text("user content", encoding="utf-8")
    workspace = repository.create(values)

    assert repository.delete(workspace["workspace_id"]) is True
    assert document.read_text(encoding="utf-8") == "user content"


def test_missing_database_is_not_created(tmp_path, values):
    database = tmp_path / "missing.sqlite3"
    repository = WorkspaceRepository(database)
    with pytest.raises(sqlite3.OperationalError):
        repository.create(values)
    with pytest.raises(sqlite3.OperationalError):
        repository.delete(str(uuid4()))
    assert not database.exists()
