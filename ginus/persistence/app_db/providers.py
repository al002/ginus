import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4


class ProviderConflict(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class ProviderRepository:
    def __init__(self, database_path: Path):
        self.database_path = database_path

    @staticmethod
    def _deserialize(row: sqlite3.Row) -> dict:
        provider = dict(row)
        provider["models"] = json.loads(provider["models"])
        return provider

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
        now = datetime.now(UTC).isoformat()
        with self._connect() as connection:
            try:
                row = connection.execute(
                    """INSERT INTO providers (
                        provider_id, name, base_url, models, enabled,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING *""",
                    (
                        str(uuid4()),
                        values["name"],
                        values["base_url"],
                        json.dumps(values.get("models", []), ensure_ascii=False),
                        values["enabled"],
                        now,
                        now,
                    ),
                ).fetchone()
            except sqlite3.IntegrityError as error:
                if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                    raise ProviderConflict("provider_name_conflict") from error
                raise
            return self._deserialize(row)

    def list(self) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM providers ORDER BY created_at, provider_id"
            ).fetchall()
            return [self._deserialize(row) for row in rows]

    def get(self, provider_id: str) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM providers WHERE provider_id = ?", (provider_id,)
            ).fetchone()
            return self._deserialize(row) if row is not None else None

    def get_by_name(self, name: str) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM providers WHERE name = ?", (name,)
            ).fetchone()
            return self._deserialize(row) if row is not None else None

    def update(self, provider_id: str, changes: dict) -> dict | None:
        with self._connect() as connection:
            fields = [
                field
                for field in ("name", "base_url", "models", "enabled")
                if field in changes
            ]
            assignments = ", ".join(f"{field} = ?" for field in fields)
            try:
                row = connection.execute(
                    f"""UPDATE providers SET {assignments + ", " if assignments else ""}
                        updated_at = ?
                        WHERE provider_id = ? RETURNING *""",
                    [
                        json.dumps(changes[field], ensure_ascii=False)
                        if field == "models"
                        else changes[field]
                        for field in fields
                    ]
                    + [datetime.now(UTC).isoformat(), provider_id],
                ).fetchone()
            except sqlite3.IntegrityError as error:
                if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                    raise ProviderConflict("provider_name_conflict") from error
                raise
            return self._deserialize(row) if row is not None else None

    def prepare_delete(self, provider_id: str) -> dict | None:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM providers WHERE provider_id = ?", (provider_id,)
            ).fetchone()
            if row is None:
                return None
            if connection.execute(
                "SELECT 1 FROM sessions WHERE provider_id = ? LIMIT 1", (provider_id,)
            ).fetchone():
                raise ProviderConflict("provider_in_use")
            connection.execute(
                "UPDATE providers SET enabled = 0 WHERE provider_id = ?", (provider_id,)
            )
            return self._deserialize(row)

    def delete(self, provider_id: str) -> bool:
        with self._connect() as connection:
            try:
                cursor = connection.execute(
                    "DELETE FROM providers WHERE provider_id = ?", (provider_id,)
                )
            except sqlite3.IntegrityError as error:
                if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_FOREIGNKEY:
                    raise ProviderConflict("provider_in_use") from error
                raise
            return cursor.rowcount > 0
