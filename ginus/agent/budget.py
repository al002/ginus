"""Single accounting point for model calls, tool calls, and active time."""

import asyncio
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Limits:
    max_model_calls: int = 10
    max_tool_calls: int = 4
    max_active_ms: int = 120_000
    recursion_limit: int = 32
    max_tool_result_chars: int = 12_000
    max_context_chars: int = 100_000
    model_timeout_s: float = 60.0
    tool_timeout_s: float = 5.0
    fetch_timeout_s: float = 15.0
    fetch_bytes: int = 2 * 1024 * 1024
    fetch_redirects: int = 5


class Budget:
    def __init__(self, usage: dict, limits: Limits, deadline: float):
        self.usage = dict(usage)
        self.usage.setdefault("model_calls", 0)
        self.usage.setdefault("tool_calls", 0)
        self.usage.setdefault("active_ms", 0)
        self.limits = limits
        self.deadline = deadline

    def can_call_model(self) -> bool:
        return self.usage["model_calls"] < self.limits.max_model_calls

    def charge_model(self) -> None:
        self.usage["model_calls"] += 1

    def can_call_tool(self) -> bool:
        return self.usage["tool_calls"] < self.limits.max_tool_calls

    def charge_tool(self) -> None:
        self.usage["tool_calls"] += 1

    def remaining(self) -> float:
        return self.deadline - time.monotonic()

    def timeout(self):
        return asyncio.timeout(max(0, self.remaining()))

    def add_active(self, started_at: float) -> None:
        self.usage["active_ms"] += int((time.monotonic() - started_at) * 1000)
