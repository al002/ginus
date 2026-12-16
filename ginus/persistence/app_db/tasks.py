"""Task configuration and atomic schedule changes in the application database."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict, cast
from uuid import uuid4

from ginus.errors import InvalidError
from ginus.persistence.app_db.providers import require_enabled_model
from ginus.persistence.database import read_connection, write_transaction
from ginus.persistence.records import Task
from ginus.services.task_schedule import (
    ScheduleRule,
    TaskConfig,
    next_run_after,
    planned_time,
    utc_text,
)


def _now() -> datetime:
    return datetime.now(UTC)


def _task(row: sqlite3.Row) -> Task:
    return cast(Task, dict(row))


def _get(connection: sqlite3.Connection, task_id: str) -> Task | None:
    row = connection.execute(
        "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
    ).fetchone()
    return _task(row) if row is not None else None


def _parameters(
    connection: sqlite3.Connection,
    values: TaskConfig,
    now: datetime,
    previous: Task | None,
) -> dict:
    require_enabled_model(connection, str(values.provider_id), values.model)
    return {
        **values.model_dump(mode="json"),
        "now": utc_text(now),
        "next": planned_time(previous, values, now=now),
    }


class DueCandidate(TypedDict):
    task_id: str
    next_run_at: str


class TaskRepository:
    def __init__(self, database_path: Path, *, clock: Callable[[], datetime] = _now):
        self.database_path = database_path
        self.clock = clock

    def list(self) -> list[Task]:
        with read_connection(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM tasks ORDER BY updated_at DESC, task_id DESC"
            ).fetchall()
        return [_task(row) for row in rows]

    def get(self, task_id: str) -> Task | None:
        with read_connection(self.database_path) as connection:
            return _get(connection, task_id)

    def create(self, values: TaskConfig) -> Task:
        with write_transaction(self.database_path) as connection:
            params = _parameters(connection, values, self.clock(), None)
            row = connection.execute(
                """INSERT INTO tasks (
                    task_id, name, prompt, provider_id, model, agent_type,
                    frequency, weekday, local_time, timezone, enabled,
                    next_run_at, created_at, updated_at
                ) VALUES (
                    :id, :name, :prompt, :provider_id, :model, :agent_type,
                    :frequency, :weekday, :local_time, :timezone, :enabled,
                    :next, :now, :now
                ) RETURNING *""",
                {**params, "id": str(uuid4())},
            ).fetchone()
            return _task(row)

    def replace(self, task_id: str, values: TaskConfig) -> Task | None:
        with write_transaction(self.database_path) as connection:
            current = _get(connection, task_id)
            if current is None:
                return None
            params = _parameters(connection, values, self.clock(), current)
            row = connection.execute(
                """UPDATE tasks SET
                    name = :name, prompt = :prompt, provider_id = :provider_id,
                    model = :model, agent_type = :agent_type, frequency = :frequency,
                    weekday = :weekday, local_time = :local_time, timezone = :timezone,
                    enabled = :enabled, next_run_at = :next, updated_at = :now
                WHERE task_id = :id RETURNING *""",
                {**params, "id": task_id},
            ).fetchone()
            return _task(row)

    def set_enabled(self, task_id: str, enabled: bool) -> Task | None:
        if type(enabled) is not bool:
            raise InvalidError("invalid_enabled")
        with write_transaction(self.database_path) as connection:
            current = _get(connection, task_id)
            if current is None or bool(current["enabled"]) == enabled:
                return current
            now = self.clock()
            next_run_at = None
            if enabled:
                require_enabled_model(
                    connection, current["provider_id"], current["model"]
                )
                rule = ScheduleRule.from_task(current)
                next_run_at = utc_text(next_run_after(rule, after=now))
            row = connection.execute(
                """UPDATE tasks SET enabled = ?, next_run_at = ?, updated_at = ?
                WHERE task_id = ? RETURNING *""",
                (enabled, next_run_at, utc_text(now), task_id),
            ).fetchone()
            return _task(row)

    def delete(self, task_id: str) -> bool:
        with write_transaction(self.database_path) as connection:
            return (
                connection.execute(
                    "DELETE FROM tasks WHERE task_id = ?", (task_id,)
                ).rowcount
                > 0
            )

    def record_launch(self, task_id: str, error_code: str | None) -> None:
        """Record only the sanitized launch code supplied by the task service."""
        with write_transaction(self.database_path) as connection:
            connection.execute(
                "UPDATE tasks SET last_launch_error = ? WHERE task_id = ?",
                (error_code, task_id),
            )

    def list_due(self, *, now: datetime, batch_size: int) -> list[DueCandidate]:
        with read_connection(self.database_path) as db:
            rows = db.execute(
                """SELECT task_id, next_run_at FROM tasks
                   WHERE enabled = 1 AND next_run_at <= ?
                   ORDER BY next_run_at, task_id LIMIT ?""",
                (utc_text(now), batch_size),
            )
            return [DueCandidate(task_id=row[0], next_run_at=row[1]) for row in rows]

    def claim_due(self, task_id: str, *, observed: str) -> Task | None:
        """Claim one run per task and skip its older missed occurrences."""
        with write_transaction(self.database_path) as db:
            now = self.clock()
            params = {"id": task_id, "observed": observed, "now": utc_text(now)}
            row = db.execute(
                """SELECT * FROM tasks WHERE task_id = :id AND enabled = 1
                   AND next_run_at = :observed AND next_run_at <= :now""",
                params,
            ).fetchone()
            if row is None:
                return None
            rule = ScheduleRule.from_task(_task(row))
            params["next"] = utc_text(next_run_after(rule, after=now))
            claimed = db.execute(
                """UPDATE tasks SET next_run_at = :next
                   WHERE task_id = :id AND enabled = 1 AND next_run_at = :observed
                   AND next_run_at <= :now AND :next > :now RETURNING *""",
                params,
            ).fetchone()
            return _task(claimed) if claimed else None
