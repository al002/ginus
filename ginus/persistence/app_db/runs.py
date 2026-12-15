import json
from datetime import UTC, datetime
from pathlib import Path
from typing import cast
from uuid import uuid4

from ginus.persistence.database import read_connection, write_transaction
from ginus.persistence.records import Run, RunSummary

OPEN_STATUSES = ("running", "interrupted")
TERMINAL_STATUSES = ("completed", "failed", "cancelled")


def _now() -> str:
    return datetime.now(UTC).isoformat()


class RunRepository:
    def __init__(self, database_path: Path):
        self.database_path = database_path

    def create(
        self, *, session_id: str, user_message_id: str, model: str, agent_type: str
    ) -> Run:
        now = _now()
        with write_transaction(self.database_path) as connection:
            row = connection.execute(
                """INSERT INTO runs (run_id, session_id, user_message_id, status, model,
                                     agent_type, created_at, updated_at)
                   VALUES (?, ?, ?, 'running', ?, ?, ?, ?) RETURNING *""",
                (
                    str(uuid4()),
                    session_id,
                    user_message_id,
                    model,
                    agent_type,
                    now,
                    now,
                ),
            ).fetchone()
            return cast(Run, dict(row))

    def get(self, run_id: str) -> Run | None:
        with read_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        return cast(Run, dict(row)) if row is not None else None

    def latest_by_session(self, session_ids: list[str]) -> dict[str, RunSummary]:
        if not session_ids:
            return {}
        with read_connection(self.database_path) as connection:
            rows = connection.execute(
                """WITH ranked AS (
                    SELECT session_id, run_id, status,
                           row_number() OVER (
                               PARTITION BY session_id
                               ORDER BY (status IN ('running', 'interrupted')) DESC,
                                        created_at DESC, run_id DESC
                           ) AS position
                    FROM runs
                    WHERE session_id IN (SELECT value FROM json_each(?))
                )
                SELECT session_id, run_id, status FROM ranked WHERE position = 1""",
                (json.dumps(session_ids),),
            ).fetchall()
        return {row["session_id"]: cast(RunSummary, dict(row)) for row in rows}

    def get_open(self, session_id: str) -> Run | None:
        """会话当前 running 或 interrupted 的 run；协议里的 run_busy/run_open 判据。"""
        with read_connection(self.database_path) as connection:
            row = connection.execute(
                """SELECT * FROM runs
                   WHERE session_id = ? AND status IN ('running', 'interrupted')
                   ORDER BY created_at DESC, run_id DESC LIMIT 1""",
                (session_id,),
            ).fetchone()
        return cast(Run, dict(row)) if row is not None else None

    def get_by_message_id(self, session_id: str, user_message_id: str) -> Run | None:
        with read_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM runs WHERE session_id = ? AND user_message_id = ?",
                (session_id, user_message_id),
            ).fetchone()
        return cast(Run, dict(row)) if row is not None else None

    def claim_decision(self, *, session_id: str, run_id: str) -> Run | None:
        with write_transaction(self.database_path) as connection:
            row = connection.execute(
                """UPDATE runs SET status = 'running', updated_at = ?
                   WHERE run_id = ? AND session_id = ? AND status = 'interrupted'
                     AND EXISTS (SELECT 1 FROM sessions
                                 WHERE session_id = runs.session_id
                                   AND deletion_state = 'active')
                   RETURNING *""",
                (_now(), run_id, session_id),
            ).fetchone()
            return cast(Run, dict(row)) if row else None

    def claim_resume(self, run_id: str) -> Run | None:
        """interrupted/cancelled → running；并发 resume 只有一个能成功。"""
        with write_transaction(self.database_path) as connection:
            row = connection.execute(
                """UPDATE runs SET status = 'running', updated_at = ?
                   WHERE run_id = ? AND status IN ('interrupted', 'cancelled') RETURNING *""",
                (_now(), run_id),
            ).fetchone()
            return cast(Run, dict(row)) if row is not None else None

    def claim_edit(self, run_id: str) -> Run | None:
        with write_transaction(self.database_path) as connection:
            row = connection.execute(
                """UPDATE runs SET status = 'running', updated_at = ?
                   WHERE run_id = ? AND status IN ('completed','failed','cancelled')
                   RETURNING *""",
                (_now(), run_id),
            ).fetchone()
            return cast(Run, dict(row)) if row else None

    def remove_turns(self, session_id: str, message_ids: list[str]) -> list[str]:
        with write_transaction(self.database_path) as connection:
            deleted = []
            for message_id in message_ids:
                row = connection.execute(
                    """DELETE FROM runs WHERE session_id = ? AND user_message_id = ?
                       RETURNING run_id""",
                    (session_id, message_id),
                ).fetchone()
                if row:
                    deleted.append(row["run_id"])
            return deleted

    def finish(
        self, run_id: str, status: str, error_code: str | None = None
    ) -> Run | None:
        """running/interrupted → 终态。重复调用（发布重试）返回 None，不报错。

        interrupted 也可终结，用于 run.dismiss 放弃未决轮次。
        """
        assert status in TERMINAL_STATUSES
        with write_transaction(self.database_path) as connection:
            row = connection.execute(
                """UPDATE runs SET status = ?, error_code = ?, updated_at = ?
                   WHERE run_id = ? AND status IN ('running', 'interrupted')
                   RETURNING *""",
                (status, error_code, _now(), run_id),
            ).fetchone()
            return cast(Run, dict(row)) if row is not None else None

    def mark_interrupted(self, run_id: str) -> bool:
        with write_transaction(self.database_path) as connection:
            cursor = connection.execute(
                """UPDATE runs SET status = 'interrupted', updated_at = ?
                   WHERE run_id = ? AND status = 'running'""",
                (_now(), run_id),
            )

            return cursor.rowcount == 1

    def recover_row(
        self, *, session_id: str, user_message_id: str, model: str, agent_type: str
    ) -> Run:
        """为 orphan turn 补中断的 run 数据；重复调用返回已有行。"""
        existing = self.get_by_message_id(session_id, user_message_id)
        if existing is not None:
            return existing
        now = _now()
        with write_transaction(self.database_path) as connection:
            row = connection.execute(
                """INSERT INTO runs (run_id, session_id, user_message_id, status, model,
                                     agent_type, created_at, updated_at)
                   VALUES (?, ?, ?, 'interrupted', ?, ?, ?, ?) RETURNING *""",
                (
                    str(uuid4()),
                    session_id,
                    user_message_id,
                    model,
                    agent_type,
                    now,
                    now,
                ),
            ).fetchone()
            return cast(Run, dict(row))

    def list_by_status(self, status: str) -> list[Run]:
        with read_connection(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM runs WHERE status = ? ORDER BY created_at", (status,)
            ).fetchall()
        return [cast(Run, dict(row)) for row in rows]
