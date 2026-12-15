"""Provider metadata persistence."""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import cast
from uuid import uuid4

from ginus.errors import ConflictError
from ginus.persistence.database import read_connection, write_transaction
from ginus.persistence.records import Provider

# ``name`` is immutable after creation: it identifies the provider in URLs and
# keys its API key in the credential file.
EDITABLE_FIELDS = ("base_url", "models", "enabled")


def require_enabled_model(
    connection: sqlite3.Connection, provider_id: str, model: str
) -> None:
    """Validate a provider/model pair while the caller holds its write lock."""
    row = connection.execute(
        "SELECT enabled, models FROM providers WHERE provider_id = ?",
        (provider_id,),
    ).fetchone()
    if row is None:
        raise ConflictError("provider_not_found")
    if not row["enabled"]:
        raise ConflictError("provider_disabled")
    models = json.loads(row["models"])
    selected = next(
        (
            item
            for item in models
            if isinstance(item, dict) and item.get("name") == model
        ),
        None,
    )
    if selected is None:
        raise ConflictError("model_not_found")
    if not selected.get("enabled", True):
        raise ConflictError("model_disabled")


class ProviderRepository:
    def __init__(self, database_path: Path):
        self.database_path = database_path

    @staticmethod
    def _to_provider(row: sqlite3.Row) -> Provider:
        provider = dict(row)
        provider["models"] = json.loads(provider["models"])
        return cast(Provider, provider)

    def create(self, values: dict) -> Provider:
        now = datetime.now(UTC).isoformat()
        with write_transaction(self.database_path) as connection:
            try:
                row = connection.execute(
                    """INSERT INTO providers (
                        provider_id, name, base_url, models, enabled,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING *""",
                    (
                        values.get("provider_id", str(uuid4())),
                        values["name"],
                        values["base_url"],
                        json.dumps(values.get("models", []), ensure_ascii=False),
                        values["enabled"],
                        now,
                        now,
                    ),
                ).fetchone()
            except sqlite3.IntegrityError as error:
                raise _translate_integrity_error(error) from error
            return self._to_provider(row)

    def list(self) -> list[Provider]:
        with read_connection(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM providers ORDER BY created_at, provider_id"
            ).fetchall()
        return [self._to_provider(row) for row in rows]

    def get(self, provider_id: str) -> Provider | None:
        with read_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM providers WHERE provider_id = ?", (provider_id,)
            ).fetchone()
        return self._to_provider(row) if row is not None else None

    def get_by_name(self, name: str) -> Provider | None:
        with read_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM providers WHERE name = ?", (name,)
            ).fetchone()
        return self._to_provider(row) if row is not None else None

    def update(self, provider_id: str, changes: dict) -> Provider | None:
        fields = [field for field in EDITABLE_FIELDS if field in changes]
        if not fields:
            return self.get(provider_id)
        assignments = ", ".join(f"{field} = ?" for field in fields)
        values = [
            json.dumps(changes[field], ensure_ascii=False)
            if field == "models"
            else changes[field]
            for field in fields
        ]
        with write_transaction(self.database_path) as connection:
            try:
                row = connection.execute(
                    f"""UPDATE providers SET {assignments}, updated_at = ?
                        WHERE provider_id = ? RETURNING *""",
                    [*values, datetime.now(UTC).isoformat(), provider_id],
                ).fetchone()
            except sqlite3.IntegrityError as error:
                raise _translate_integrity_error(error) from error
            return self._to_provider(row) if row is not None else None

    def delete(self, provider_id: str) -> bool:
        with write_transaction(self.database_path) as connection:
            try:
                cursor = connection.execute(
                    "DELETE FROM providers WHERE provider_id = ?", (provider_id,)
                )
            except sqlite3.IntegrityError as error:
                raise _translate_integrity_error(error) from error
            return cursor.rowcount > 0


def _translate_integrity_error(error: sqlite3.IntegrityError) -> ConflictError:
    if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
        return ConflictError("provider_name_conflict")
    if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_FOREIGNKEY:
        return ConflictError("provider_in_use")
    return ConflictError("provider_conflict")
