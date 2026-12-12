"""Schema migrations for the application database.

Each migration runs as one transaction: the DDL and the ``schema_migrations``
row are committed together, so a crash mid-migration leaves the previous
schema intact.
"""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent / "app_db"


@dataclass(frozen=True)
class Migration:
    version: int
    script: str


MIGRATIONS: tuple[Migration, ...] = (Migration(1, "001_initial.sql"),)


def apply_migrations(connection: sqlite3.Connection) -> None:
    applied = _applied_versions(connection)
    for migration in MIGRATIONS:
        if migration.version not in applied:
            _apply(connection, migration)
            applied.add(migration.version)
    expected = [migration.version for migration in MIGRATIONS]
    if sorted(applied) != expected:
        raise RuntimeError(
            f"Unsupported app database schema versions: {sorted(applied)}"
        )


def _applied_versions(connection: sqlite3.Connection) -> set[int]:
    exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'"
    ).fetchone()
    if exists is None:
        return set()
    return {row[0] for row in connection.execute("SELECT version FROM schema_migrations")}


def _apply(connection: sqlite3.Connection, migration: Migration) -> None:
    ddl = (MIGRATIONS_DIR / migration.script).read_text(encoding="utf-8")
    try:
        # executescript commits any pending transaction before running, so the
        # BEGIN must be inside the script. Statements that follow it, including
        # the version insert below, share that transaction.
        connection.executescript("BEGIN IMMEDIATE;\n" + ddl)
        connection.execute(
            "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
            (migration.version, datetime.now(UTC).isoformat()),
        )
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
