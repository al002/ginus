"""Stable error codes and result envelopes for tools."""

from typing import NotRequired, TypedDict


class Source(TypedDict):
    kind: str
    root_id: NotRequired[str]
    path: NotRequired[str]
    sha256: NotRequired[str]
    url: NotRequired[str]
    title: NotRequired[str | None]
    fetched_at: NotRequired[str]


class ToolResult(TypedDict):
    ok: bool
    data: dict | None
    source: Source | None
    truncated: bool
    error: dict | None
    sources: NotRequired[list[Source]]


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


def ok_result(*, data: dict, source: Source | None, truncated: bool = False) -> ToolResult:
    return {
        "ok": True,
        "data": data,
        "source": source,
        "truncated": truncated,
        "error": None,
    }
