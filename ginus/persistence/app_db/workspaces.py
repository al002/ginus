"""Workspace metadata persistence; directory management belongs to callers."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import cast
from uuid import uuid4

from ginus.errors import ConflictError
from ginus.persistence.database import read_connection, write_transaction
from ginus.persistence.records import Workspace

EDITABLE_FIELDS = ("name", "root_path", "root_identity")


class WorkspaceRepository:
    def __init__(self, database_path: Path):
        self.database_path = database_path

    def create(self, values: dict) -> Workspace:
        """Store a directory path and identity already validated by the caller."""
        with write_transaction(self.database_path) as connection:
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
                raise _translate_integrity_error(error) from error
            return cast(Workspace, dict(row))

    def get(self, workspace_id: str) -> Workspace | None:
        with read_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM workspaces WHERE workspace_id = ?", (workspace_id,)
            ).fetchone()
        return cast(Workspace, dict(row)) if row is not None else None

    def get_by_root_path(self, root_path: str) -> Workspace | None:
        with read_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM workspaces WHERE root_path = ?", (root_path,)
            ).fetchone()
        return cast(Workspace, dict(row)) if row is not None else None

    def update(self, workspace_id: str, changes: dict) -> Workspace | None:
        fields = [field for field in EDITABLE_FIELDS if field in changes]
        if not fields:
            return self.get(workspace_id)
        assignments = ", ".join(f"{field} = ?" for field in fields)
        with write_transaction(self.database_path) as connection:
            try:
                row = connection.execute(
                    f"UPDATE workspaces SET {assignments} "
                    "WHERE workspace_id = ? RETURNING *",
                    [changes[field] for field in fields]
                    + [workspace_id],
                ).fetchone()
            except sqlite3.IntegrityError as error:
                raise _translate_integrity_error(error) from error
            return cast(Workspace, dict(row)) if row is not None else None

    def delete(self, workspace_id: str) -> bool:
        """Delete an unreferenced workspace record, preserving its directory."""
        with write_transaction(self.database_path) as connection:
            try:
                cursor = connection.execute(
                    "DELETE FROM workspaces WHERE workspace_id = ?", (workspace_id,)
                )
            except sqlite3.IntegrityError as error:
                raise _translate_integrity_error(error) from error
            return cursor.rowcount > 0


def _translate_integrity_error(error: sqlite3.IntegrityError) -> ConflictError:
    if error.sqlite_errorcode in (
        sqlite3.SQLITE_CONSTRAINT_UNIQUE,
        sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY,
    ):
        return ConflictError("workspace_root_conflict")
    if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_FOREIGNKEY:
        return ConflictError("workspace_in_use")
    return ConflictError("workspace_conflict")
