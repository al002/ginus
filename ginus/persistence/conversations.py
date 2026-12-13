import json
import os
import shutil
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

_TERMINAL_BYTES = b"\n"


class ConversationCorrupt(Exception):
    pass


class ConversationStore:
    def __init__(self, data_dir: Path):
        self._sessions_dir = data_dir / "sessions"
        self._guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}
        self._last_seq: dict[str, int] = {}

    def path(self, session_id: str) -> Path:
        if str(UUID(session_id)) != session_id:
            raise ValueError("invalid session id")
        return self._sessions_dir / session_id / "messages.jsonl"

    def _lock(self, session_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(session_id, threading.Lock())

    # ---- append ----

    def append_user(self, session_id: str, *, text: str, agent_type: str) -> dict:
        return self._append(
            session_id,
            {
                "role": "user",
                "agent_type": agent_type,
                "text": text,
            },
        )

    def append_assistant(
        self,
        session_id: str,
        *,
        run_id: str,
        status: str,
        content: list[dict],
        error: dict | None,
    ) -> dict:
        return self._append(
            session_id,
            {
                "role": "assistant",
                "run_id": run_id,
                "status": status,
                "content": content,
                "error": error,
            },
        )

    def _append(self, session_id: str, fields: dict) -> dict:
        with self._lock(session_id):
            record = {
                "v": 1,
                "message_id": str(uuid4()),
                "seq": self._next_seq(session_id),
                **fields,
                "created_at": datetime.now(UTC).isoformat(timespec="milliseconds"),
            }
            self._write_line(session_id, record)
            self._last_seq[session_id] = record["seq"]
            return record

    def _next_seq(self, session_id: str) -> int:
        cached = self._last_seq.get(session_id)
        if cached is not None:
            return cached + 1
        return self.last_seq(session_id) + 1

    def _write_line(self, session_id: str, record: dict) -> None:
        path = self.path(session_id)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            remaining = memoryview(line.encode("utf-8"))
            while remaining:
                count = os.write(fd, remaining)
                if count == 0:
                    raise OSError("Could not write the conversation record")
                remaining = remaining[count:]
            os.fsync(fd)
        finally:
            os.close(fd)

    def truncate_after_question(
        self, session_id: str, message_id: str, run_id: str, *, text: str | None = None
    ) -> tuple[dict, list[str]]:
        """Keep the original question and earlier turns, including legacy revisions."""
        with self._lock(session_id):
            rows = self.records(session_id)
            index = next((i for i, row in enumerate(rows)
                          if row["role"] == "user" and row["message_id"] == message_id), None)
            if (index is None or index + 1 >= len(rows)
                    or rows[index + 1].get("run_id") != run_id
                    or (text is None and rows[index + 1].get("status") != "cancelled")):
                raise ConversationCorrupt("Missing stopped turn")
            if text is not None:
                rows[index].update(text=text, created_at=datetime.now(UTC).isoformat(timespec="milliseconds"))
            removed = [r["message_id"] for r in rows[index + 2:] if r["role"] == "user"]
            path = self.path(session_id)
            # Keep the revision monotonic even across a restart during generation.
            rows[index]["seq"] = max(r["seq"] for r in rows) + 1
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
                name = Path(temp.name)
            try:
                with name.open("w", encoding="utf-8") as stream:
                    for row in rows[:index + 1]:
                        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(name, path)
            finally:
                name.unlink(missing_ok=True)
            self._last_seq[session_id] = rows[index]["seq"]
            return rows[index], removed

    # ---- read ----

    def records(self, session_id: str, after_seq: int = 0) -> list[dict]:
        path = self.path(session_id)
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return []
        chunks = data.split(b"\n")
        trailing_partial = bool(data) and not data.endswith(b"\n")
        result = []
        positions = {}
        for index, raw in enumerate(chunks):
            if not raw:
                continue
            try:
                record = json.loads(raw)
            except ValueError as error:
                if trailing_partial and index == len(chunks) - 1:
                    break
                raise ConversationCorrupt(f"line {index + 1}") from error
            # A regenerated answer supersedes the stopped version in its turn.
            if record.get("role") == "assistant" and (rid := record.get("run_id")):
                if rid in positions:
                    position = positions[rid]
                    record["turn_seq"] = result[position].get("turn_seq", result[position]["seq"])
                    result[position] = record
                    continue
                positions[rid] = len(result)
            result.append(record)
        return [record for record in result if record["seq"] > after_seq]

    def tail(self, session_id: str) -> dict | None:
        records = self.records(session_id)
        return records[-1] if records else None

    def last_seq(self, session_id: str) -> int:
        return max((row["seq"] for row in self.records(session_id)), default=0)

    def has_assistant(self, session_id: str, run_id: str) -> bool:
        return self.assistant_record(session_id, run_id) is not None

    def assistant_record(self, session_id: str, run_id: str) -> dict | None:
        for record in reversed(self.records(session_id)):
            if record.get("role") == "assistant" and record.get("run_id") == run_id:
                return record
        return None

    def session_ids(self) -> list[str]:
        if not self._sessions_dir.exists():
            return []
        return sorted(
            entry.name
            for entry in self._sessions_dir.iterdir()
            if entry.is_dir() and (entry / "messages.jsonl").exists()
        )

    def delete_session(self, session_id: str) -> None:
        directory = self.path(session_id).parent
        with self._lock(session_id):
            try:
                shutil.rmtree(directory)
            except FileNotFoundError:
                if directory.exists():
                    raise
            self._last_seq.pop(session_id, None)

    # ---- repair ----

    def repair_tail(self, session_id: str) -> bool:
        path = self.path(session_id)
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return False
        if not data or data.endswith(_TERMINAL_BYTES):
            return False
        keep = data.rfind(_TERMINAL_BYTES) + 1
        with open(path, "r+b") as stream:
            stream.truncate(keep)
            stream.flush()
            os.fsync(stream.fileno())
        self._last_seq.pop(session_id, None)
        return True
