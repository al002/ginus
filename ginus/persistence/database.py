"""SQLite access for the application database.

The application is a single-process sidecar, but HTTP request handlers run in
worker threads and the WebSocket endpoint touches the database from the event
loop's thread executor. Every write therefore runs inside ``BEGIN IMMEDIATE``
with a busy timeout, and every connection applies the same PRAGMAs so locks,
synchronous mode and foreign keys cannot drift between modules.
"""

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

BUSY_TIMEOUT_MILLISECONDS = 5000


@contextmanager
def read_connection(database_path: Path) -> Generator[sqlite3.Connection]:
    """Yield an autocommit connection for a single read statement."""
    connection = _connect(database_path)
    try:
        yield connection
    finally:
        connection.close()


@contextmanager
def write_transaction(
    database_path: Path, *, create: bool = False
) -> Generator[sqlite3.Connection]:
    """Yield a connection inside an immediate write transaction."""
    connection = _connect(database_path, create=create)
    try:
        connection.execute("BEGIN IMMEDIATE")
        try:
            yield connection
        except BaseException:
            connection.rollback()
            raise
        connection.commit()
    finally:
        connection.close()


def _connect(database_path: Path, *, create: bool = False) -> sqlite3.Connection:
    # mode=rw keeps a typo in the app-data path from silently creating a fresh
    # database; only the startup bootstrap may create the file.
    mode = "rwc" if create else "rw"
    connection = sqlite3.connect(
        database_path.resolve().as_uri() + f"?mode={mode}",
        uri=True,
        isolation_level=None,
        timeout=BUSY_TIMEOUT_MILLISECONDS / 1000,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MILLISECONDS}")
    connection.execute("PRAGMA synchronous = FULL")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection
