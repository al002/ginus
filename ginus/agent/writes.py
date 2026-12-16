"""Keep confirmed write facts independent of the model's final response."""

import json
from dataclasses import dataclass, field

from langchain_core.messages import ToolMessage

from ginus.tools.errors import Source, ToolResult

UNKNOWN = "tool_outcome_unknown"


@dataclass
class WriteOutcomes:
    sources: list[Source] = field(default_factory=list)
    unknown: bool = False

    def record(self, result: ToolResult) -> None:
        if (result.get("error") or {}).get("code") == UNKNOWN:
            self.unknown = True
        source = result.get("source")
        if (
            result.get("ok")
            and isinstance(source, dict)
            and source.get("path")
            and source.get("sha256")
            and source not in self.sources
        ):
            self.sources.append(source)

    def restore(self, values: dict) -> None:
        for message in values.get("messages", []):
            if isinstance(message, ToolMessage) and message.name == "write_file":
                try:
                    payload = json.loads(message.content)
                except (ValueError, TypeError):
                    continue
                if isinstance(payload, dict):
                    self.record(payload)
        terminal = values.get("result") or {}
        if (terminal.get("error") or {}).get("code") == UNKNOWN:
            self.unknown = True

    def stopped(self, text: str = "") -> dict:
        error = None
        if self.unknown:
            text = "无法确认写入结果，请检查目标文件。"
            error = {"code": UNKNOWN, "message": text, "retryable": False}
        lines = [f"已写入 {s['path']}（SHA-256 {s['sha256']}）" for s in self.sources]
        return {
            "status": "failed" if error else "cancelled",
            "text": "\n\n".join(filter(None, [text, *lines])),
            "sources": list(self.sources),
            "error": error,
        }
