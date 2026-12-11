import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4


class WorkspaceConflict(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class WorkspaceRepository:
    """Persist workspace metadata; directory management belongs to the caller."""

    def __init__(self, database_path: Path):
        self.database_path = database_path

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
        """Store a directory path and identity already validated by the caller."""
        with self._connect() as connection:
            try:
                row = connection.execute(
                    """INSERT INTO workspaces (
                        workspace_id, name, root_path, root_identity, created_at
                    ) VALUES (?, ?, ?, ?, ?) RETURNING *""",
                    (
                        str(uuid4()),
                        values["name"],
                        values["root_path"],
                        values["root_identity"],
                        datetime.now(UTC).isoformat(),
                    ),
                ).fetchone()
            except sqlite3.IntegrityError as error:
                if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                    raise WorkspaceConflict("workspace_root_conflict") from error
                raise
            return dict(row)

    def get(self, workspace_id: str) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM workspaces WHERE workspace_id = ?", (workspace_id,)
            ).fetchone()
            return dict(row) if row is not None else None

    def delete(self, workspace_id: str) -> bool:
        """Delete an unreferenced workspace record, preserving its directory."""
        with self._connect() as connection:
            try:
                cursor = connection.execute(
                    "DELETE FROM workspaces WHERE workspace_id = ?", (workspace_id,)
                )
            except sqlite3.IntegrityError as error:
                if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_FOREIGNKEY:
                    raise WorkspaceConflict("workspace_in_use") from error
                raise
            return cursor.rowcount > 0
