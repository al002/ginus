"""Durable reservations for local and external side effects."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from ginus.persistence.database import read_connection, write_transaction
from ginus.tools.errors import ToolResult, tool_error


@dataclass(frozen=True)
class ToolExecution:
    run_id: str
    tool_call_id: str
    scope: str
    tool_name: str
    arguments_digest: str
    approval_digest: str | None

    @property
    def key(self) -> tuple[str, str, str]:
        return self.run_id, self.tool_call_id, self.scope


def arguments_digest(session_id: str, agent_type: str, arguments: dict) -> str:
    encoded = json.dumps(
        [session_id, agent_type, arguments],
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


class ToolExecutions:
    def __init__(self, database_path: Path):
        self.database_path = database_path

    def lookup(self, call: ToolExecution) -> ToolResult | None:
        with read_connection(self.database_path) as db:
            row = db.execute(
                """SELECT tool_name, arguments_digest, approval_digest, result
                   FROM tool_executions
                   WHERE run_id = ? AND tool_call_id = ? AND execution_scope = ?""",
                call.key,
            ).fetchone()
        if row is None:
            return None
        if (
            row["tool_name"] != call.tool_name
            or row["arguments_digest"] != call.arguments_digest
            or row["approval_digest"] != call.approval_digest
        ):
            return tool_error("tool_execution_mismatch")
        if row["result"] is None:
            return tool_error("tool_outcome_unknown")
        return json.loads(row["result"])

    def reserve(self, call: ToolExecution) -> bool:
        with write_transaction(self.database_path) as db:
            inserted = db.execute(
                """INSERT INTO tool_executions(
                       run_id, tool_call_id, execution_scope, tool_name,
                       arguments_digest, approval_digest
                   ) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""",
                (
                    *call.key,
                    call.tool_name,
                    call.arguments_digest,
                    call.approval_digest,
                ),
            )
            return inserted.rowcount == 1

    def finish(self, call: ToolExecution, result: ToolResult) -> None:
        with write_transaction(self.database_path) as db:
            db.execute(
                """UPDATE tool_executions SET result = ?
                   WHERE run_id = ? AND tool_call_id = ? AND execution_scope = ?
                     AND result IS NULL""",
                (json.dumps(result), *call.key),
            )
