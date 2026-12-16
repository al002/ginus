import json
import sqlite3

import pytest

from ginus.persistence import migrations
from ginus.persistence.database import read_connection, write_transaction
from ginus.storage import bootstrap_database


def seed_previous_version(path, version, monkeypatch):
    """Create an actual pre-task schema with a provider and a conversation."""
    with monkeypatch.context() as patch:
        patch.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:version])
        bootstrap_database(path)
    with write_transaction(path) as db:
        if version == 1:
            db.execute("ALTER TABLE providers DROP COLUMN models")
            db.execute(
                "ALTER TABLE providers ADD COLUMN model TEXT NOT NULL DEFAULT ''"
            )
            db.execute("""INSERT INTO providers
                (provider_id, name, base_url, model, enabled, created_at, updated_at)
                VALUES ('p','P','url','legacy',1,'t','t')""")
        else:
            db.execute("""INSERT INTO providers VALUES
                ('p','P','url','[{"name":"legacy","enabled":true}]',1,'t','t')""")
        db.execute(
            "INSERT INTO workspaces VALUES ('w','W','root','identity','available','t')"
        )
        db.execute("""INSERT INTO sessions VALUES
            ('s','w','p','agent','legacy','title','[]','active','t','t')""")
        db.execute("""INSERT INTO runs VALUES
            ('r','s','u','completed',NULL,'legacy','agent','t','t')""")
        if version == 2:
            db.execute("""INSERT INTO tool_executions VALUES
                ('r','call','scope','write_file','digest',NULL,'{"ok":true}')""")


@pytest.mark.parametrize("version", [0, 1, 2])
def test_upgrade_twice(tmp_path, monkeypatch, version):
    path = tmp_path / "app.sqlite3"
    if version:
        seed_previous_version(path, version, monkeypatch)
    bootstrap_database(path)
    bootstrap_database(path)
    with read_connection(path) as db:
        assert [
            row[0]
            for row in db.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            )
        ] == [1, 2, 3, 4]
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert not db.execute("SELECT * FROM tasks").fetchall()
        indexes = {
            row[0]
            for row in db.execute("SELECT name FROM sqlite_master WHERE type='index'")
        }
        assert {"tasks_due", "sessions_by_task"} <= indexes
        if version:
            assert (
                db.execute(
                    "SELECT task_id FROM sessions WHERE session_id='s'"
                ).fetchone()[0]
                is None
            )
            models = db.execute(
                "SELECT models FROM providers WHERE provider_id='p'"
            ).fetchone()[0]
            assert json.loads(models) == [{"name": "legacy", "enabled": True}]
        if version == 2:
            assert (
                db.execute(
                    "SELECT result FROM tool_executions WHERE run_id='r'"
                ).fetchone()[0]
                == '{"ok":true}'
            )


def test_failed_upgrade_rolls_back(tmp_path, monkeypatch):
    path = tmp_path / "app.sqlite3"
    seed_previous_version(path, 2, monkeypatch)
    script = "003_tasks.sql"
    ddl = (migrations.MIGRATIONS_DIR / script).read_text()
    (tmp_path / script).write_text(ddl + "\nINSERT INTO missing_table VALUES (1);")
    with monkeypatch.context() as patch:
        patch.setattr(migrations, "MIGRATIONS_DIR", tmp_path)
        with pytest.raises(sqlite3.OperationalError, match="missing_table"):
            bootstrap_database(path)
    with read_connection(path) as db:
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE name IN ('tasks','tasks_due','sessions_by_task')"
        ).fetchall()
        assert "task_id" not in {
            row[1] for row in db.execute("PRAGMA table_info(sessions)")
        }
        assert (
            db.execute("SELECT max(version) FROM schema_migrations").fetchone()[0] == 2
        )
    bootstrap_database(path)


@pytest.mark.parametrize(
    "frequency,weekday,local,enabled,planned",
    [
        ("weekly", None, "09:00", 1, "t"),
        ("weekly", 1.5, "09:00", 1, "t"),
        ("daily", 1, "09:00", 1, "t"),
        ("daily", None, "24:00", 1, "t"),
        ("daily", None, "09:00", 1, None),
        ("daily", None, "09:00", 0, "t"),
    ],
)
def test_constraints_on_direct_insert(
    tmp_path, frequency, weekday, local, enabled, planned
):
    path = tmp_path / "app.sqlite3"
    bootstrap_database(path)
    with write_transaction(path) as db:
        db.execute("INSERT INTO providers VALUES ('p','P','url','[]',1,'t','t')")
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
            db.execute(
                """INSERT INTO tasks VALUES
                ('id','name','prompt','p','one','agent',?,?,?,'UTC',?,?,NULL,'t','t')""",
                (frequency, weekday, local, enabled, planned),
            )
