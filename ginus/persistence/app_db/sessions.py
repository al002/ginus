"""Session metadata persistence.

Session metadata lives in SQLite; message files, checkpoints and task
execution belong to the session service and the agent runtime.
"""

from __future__ import annotations

import builtins
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import cast
from uuid import uuid4

from ginus.errors import ConflictError
from ginus.persistence.app_db.providers import require_enabled_model
from ginus.persistence.database import read_connection, write_transaction
from ginus.persistence.records import Session

EDITABLE_FIELDS = ("title", "extra_roots")


class SessionRepository:
    def __init__(self, database_path: Path):
        self.database_path = database_path

    @staticmethod
    def _to_session(row: sqlite3.Row) -> Session:
        session = dict(row)
        session["extra_roots"] = json.loads(session["extra_roots"])
        return cast(Session, session)

    def create(self, values: dict) -> Session:
        """Create a session for an enabled provider model and existing workspace."""
        now = datetime.now(UTC).isoformat()
        # Check-then-insert must hold the write lock so no concurrent update can
        # disable the provider between validation and insertion.
        with write_transaction(self.database_path) as connection:
            require_enabled_model(connection, values["provider_id"], values["model"])
            if (
                connection.execute(
                    "SELECT 1 FROM workspaces WHERE workspace_id = ?",
                    (values["workspace_id"],),
                ).fetchone()
                is None
            ):
                raise ConflictError("workspace_not_found")
            try:
                row = connection.execute(
                    """INSERT INTO sessions (
                        session_id, workspace_id, provider_id, agent_type, model, title,
                        extra_roots, created_at, updated_at, task_id, task_run_source
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING *""",
                    (
                        values.get("session_id") or str(uuid4()),
                        values["workspace_id"],
                        values["provider_id"],
                        values["agent_type"],
                        values["model"],
                        values["title"],
                        json.dumps(values.get("extra_roots", []), ensure_ascii=False),
                        now,
                        now,
                        values.get("task_id"),
                        values.get("task_run_source"),
                    ),
                ).fetchone()
            except sqlite3.IntegrityError as error:
                if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY:
                    raise ConflictError("session_id_conflict") from error
                raise
            return self._to_session(row)

    def list(
        self,
        *,
        deletion_state: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> builtins.list[Session]:
        query = "SELECT * FROM sessions"
        parameters: tuple = ()
        if deletion_state is not None:
            query += " WHERE deletion_state = ?"
            parameters = (deletion_state,)
        query += " ORDER BY updated_at DESC, session_id"
        if limit is not None or offset:
            query += " LIMIT ? OFFSET ?"
            parameters += (limit if limit is not None else -1, offset)
        with read_connection(self.database_path) as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [self._to_session(row) for row in rows]

    def list_for_task(
        self, task_id: str, *, before: tuple[str, str] | None, take: int
    ) -> builtins.list[Session]:
        query = "SELECT * FROM sessions WHERE task_id = ? AND deletion_state = 'active'"
        parameters: tuple = (task_id,)
        if before is not None:
            query += " AND (created_at, session_id) < (?, ?)"
            parameters += before
        query += " ORDER BY created_at DESC, session_id DESC LIMIT ?"
        with read_connection(self.database_path) as connection:
            rows = connection.execute(query, (*parameters, take)).fetchall()
        return [self._to_session(row) for row in rows]

    def get(self, session_id: str) -> Session | None:
        with read_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        return self._to_session(row) if row is not None else None

    def update(self, session_id: str, changes: dict) -> Session | None:
        """Update the title or replace the normalized extra roots of a session."""
        with write_transaction(self.database_path) as connection:
            current = connection.execute(
                "SELECT deletion_state FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if current is None:
                return None
            if current["deletion_state"] == "deleting":
                raise ConflictError("session_deleting")
            fields = [field for field in EDITABLE_FIELDS if field in changes]
            assignments = ", ".join(f"{field} = ?" for field in fields)
            values = [
                json.dumps(changes[field], ensure_ascii=False)
                if field == "extra_roots"
                else changes[field]
                for field in fields
            ]
            row = connection.execute(
                f"""UPDATE sessions SET {assignments + ", " if fields else ""}
                    updated_at = ? WHERE session_id = ? RETURNING *""",
                [*values, datetime.now(UTC).isoformat(), session_id],
            ).fetchone()
            return self._to_session(row)

    def touch(self, session_id: str) -> Session | None:
        """Refresh the activity timestamp without changing session metadata."""
        with write_transaction(self.database_path) as connection:
            row = connection.execute(
                """UPDATE sessions SET updated_at = ?
                    WHERE session_id = ? RETURNING *""",
                (datetime.now(UTC).isoformat(), session_id),
            ).fetchone()
            return self._to_session(row) if row is not None else None

    def prepare_delete(self, session_id: str) -> Session | None:
        """Mark deleting before the caller stops tasks and removes message files."""
        with write_transaction(self.database_path) as connection:
            row = connection.execute(
                """UPDATE sessions SET deletion_state = 'deleting', updated_at = ?
                    WHERE session_id = ? RETURNING *""",
                (datetime.now(UTC).isoformat(), session_id),
            ).fetchone()
            return self._to_session(row) if row is not None else None

    def delete(self, session_id: str) -> bool:
        """Remove metadata after the caller finishes session cleanup."""
        with write_transaction(self.database_path) as connection:
            cursor = connection.execute(
                "DELETE FROM sessions WHERE session_id = ?", (session_id,)
            )
            return cursor.rowcount > 0
