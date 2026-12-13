"""Validate arguments and execute read-only tools with time limits."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

import httpx
from pydantic import ValidationError

from ginus.credentials import CredentialStore
from ginus.tools.errors import ToolError, ToolResult, tool_error
from ginus.tools.files import RootHandle

if TYPE_CHECKING:
    from collections.abc import Mapping

    from ginus.tools.registry import ToolEntry

logger = logging.getLogger("ginus.tools.dispatcher")


class ToolDispatcher:
    def __init__(
        self,
        *,
        registry: Mapping[str, ToolEntry],
        roots: dict[str, RootHandle],
        http: httpx.AsyncClient,
        limits,
        cancel: asyncio.Event,
        credentials: CredentialStore,
    ):
        self.registry = registry
        self.roots = roots
        self.http = http
        self.limits = limits
        self.cancel = cancel
        self.credentials = credentials

    def credential(self, namespace: str, name: str) -> str | None:
        with self.credentials.locked():
            return self.credentials.read().get(namespace, {}).get(name)

    def root(self, root_id: str) -> RootHandle:
        root = self.roots.get(root_id)
        if root is None:
            raise ToolError("unknown_root")
        return root

    async def execute(self, *, name: str, arguments: dict) -> ToolResult:
        self._check_cancelled()
        entry = self.registry.get(name)
        if entry is None:
            return tool_error("unknown_tool")
        try:
            args = entry.schema.model_validate(arguments)
        except ValidationError:
            return tool_error("invalid_arguments")

        try:
            if entry.concurrency == "network":
                async with asyncio.timeout(self.limits.fetch_timeout_s):
                    result = await entry.impl(args, self)
            else:
                async with asyncio.timeout(self.limits.tool_timeout_s):
                    result = await asyncio.to_thread(entry.impl, args, self)
        except ToolError as error:
            logger.error(
                "[tool:%s] failed code=%s detail=%s",
                name,
                error.code,
                error.detail or error.code,
            )
            result = tool_error(error.code, retryable=error.retryable, detail=error.detail)
        except (TimeoutError, httpx.TimeoutException):
            logger.error("[tool:%s] timed out", name)
            result = tool_error("tool_timeout", retryable=True)
        except (OSError, httpx.RequestError):
            logger.exception("[tool:%s] network or OS error", name)
            result = tool_error("io_error", retryable=True)
        except Exception as error:
            logger.exception("[tool:%s] unexpected tool failure", name)
            result = tool_error(
                "tool_failed", retryable=True, detail=str(error) or type(error).__name__
            )

        self._check_cancelled()
        return result

    def _check_cancelled(self) -> None:
        if self.cancel.is_set():
            raise asyncio.CancelledError
