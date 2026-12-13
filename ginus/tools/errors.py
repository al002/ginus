"""Stable error codes and result envelopes for read-only tools."""

from typing import NotRequired, TypedDict


class ToolResult(TypedDict):
    ok: bool
    data: dict | None
    source: dict | None
    truncated: bool
    error: dict | None
    sources: NotRequired[list[dict]]


class ToolError(Exception):
    def __init__(self, code: str, *, retryable: bool = False, detail: str | None = None):
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.detail = detail


def tool_error(
    code: str, *, retryable: bool = False, detail: str | None = None
) -> ToolResult:
    return {
        "ok": False,
        "data": None,
        "source": None,
        "truncated": False,
        "error": {"code": code, "message": detail or code, "retryable": retryable},
    }


def ok_result(*, data: dict, source: dict | None, truncated: bool = False) -> ToolResult:
    return {
        "ok": True,
        "data": data,
        "source": source,
        "truncated": truncated,
        "error": None,
    }
