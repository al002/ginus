import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4


class SessionConflict(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class SessionRepository:
    """Persist session metadata; files and task execution belong to the caller."""

    def __init__(self, database_path: Path):
        self.database_path = database_path

    @staticmethod
    def _deserialize(row: sqlite3.Row) -> dict:
        session = dict(row)
        session["extra_roots"] = json.loads(session["extra_roots"])
        return session

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(
            self.database_path.resolve().as_uri() + "?mode=rw", uri=True
        )
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA synchronous = FULL")
            with connection:
                yield connection
        finally:
            connection.close()

    def create(self, values: dict) -> dict:
        """Create with an enabled provider/model and already validated roots."""
        now = datetime.now(UTC).isoformat()
        with self._connect() as connection:
            # Keep configuration checks and insertion in one write transaction.
            connection.execute("BEGIN IMMEDIATE")
            provider = connection.execute(
                "SELECT enabled, models FROM providers WHERE provider_id = ?",
                (values["provider_id"],),
            ).fetchone()
            if provider is None:
                raise SessionConflict("provider_not_found")
            if not provider["enabled"]:
                raise SessionConflict("provider_disabled")
            models = json.loads(provider["models"])
            selected = next(
                (model for model in models if model["name"] == values["model"]),
                None,
            )
            if selected is None:
                raise SessionConflict("model_not_found")
            if not selected.get("enabled", True):
                raise SessionConflict("model_disabled")
            if connection.execute(
                "SELECT 1 FROM workspaces WHERE workspace_id = ?",
                (values["workspace_id"],),
            ).fetchone() is None:
                raise SessionConflict("workspace_not_found")
            try:
                row = connection.execute(
                    """INSERT INTO sessions (
                        session_id, workspace_id, provider_id, model, title,
                        extra_roots, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING *""",
                    (
                        values.get("session_id", str(uuid4())),
                        values["workspace_id"],
                        values["provider_id"],
                        values["model"],
                        values["title"],
                        json.dumps(values.get("extra_roots", []), ensure_ascii=False),
                        now,
                        now,
                    ),
                ).fetchone()
            except sqlite3.IntegrityError as error:
                if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY:
                    raise SessionConflict("session_id_conflict") from error
                raise
            return self._deserialize(row)

    def list(self, *, deletion_state: str | None = None) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM sessions"
                + (" WHERE deletion_state = ?" if deletion_state is not None else "")
                + " ORDER BY created_at, session_id",
                (deletion_state,) if deletion_state is not None else (),
            ).fetchall()
            return [self._deserialize(row) for row in rows]

    def get(self, session_id: str) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            return self._deserialize(row) if row is not None else None

    def update(self, session_id: str, changes: dict) -> dict | None:
        """Update the title or replace normalized extra_roots of an active session."""
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT deletion_state FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if current is None:
                return None
            if current["deletion_state"] == "deleting":
                raise SessionConflict("session_deleting")
            fields = [field for field in ("title", "extra_roots") if field in changes]
            assignments = ", ".join(f"{field} = ?" for field in fields)
            row = connection.execute(
                f"""UPDATE sessions SET {assignments + ", " if assignments else ""}
                    updated_at = ? WHERE session_id = ? RETURNING *""",
                [
                    json.dumps(changes[field], ensure_ascii=False)
                    if field == "extra_roots"
                    else changes[field]
                    for field in fields
                ]
                + [datetime.now(UTC).isoformat(), session_id],
            ).fetchone()
            return self._deserialize(row)

    def prepare_delete(self, session_id: str) -> dict | None:
        """Mark deleting before the caller stops tasks and removes message files."""
        with self._connect() as connection:
            row = connection.execute(
                """UPDATE sessions SET deletion_state = 'deleting', updated_at = ?
                    WHERE session_id = ? RETURNING *""",
                (datetime.now(UTC).isoformat(), session_id),
            ).fetchone()
            return self._deserialize(row) if row is not None else None

    def delete(self, session_id: str) -> bool:
        """Remove metadata after the caller finishes session cleanup."""
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM sessions WHERE session_id = ?", (session_id,)
            )
            return cursor.rowcount > 0
