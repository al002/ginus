"""Validate arguments and execute tools with time limits."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Awaitable, Callable
from copy import copy
from typing import TYPE_CHECKING, cast

import httpx
from pydantic import ValidationError

from ginus.credentials import CredentialStore
from ginus.persistence.app_db.tool_executions import (
    ToolExecution,
    ToolExecutions,
    arguments_digest,
)
from ginus.policy import (
    ApprovalGrant,
    PolicyDecision,
    PolicyEngine,
    PolicyRequest,
)
from ginus.tools.errors import ToolError, ToolResult, tool_error
from ginus.tools.files import RootHandle

if TYPE_CHECKING:
    from collections.abc import Mapping

    from ginus.tools.registry import ToolEntry

logger = logging.getLogger("ginus.tools.dispatcher")


class PolicyApprovalRequired(Exception):
    def __init__(self, *, request: PolicyRequest, decision: PolicyDecision):
        self.request = request
        self.decision = decision
        super().__init__(decision.reason_code)


class ToolDispatcher:
    before_commit: Callable[[], None] | None = None

    def __init__(
        self,
        *,
        registry: Mapping[str, ToolEntry],
        roots: dict[str, RootHandle],
        http: httpx.AsyncClient,
        limits,
        cancel: asyncio.Event,
        credentials: CredentialStore,
        policy: PolicyEngine | None = None,
        executions: ToolExecutions | None = None,
    ):
        self.executions = executions
        self.registry = registry
        self.roots = roots
        self.http = http
        self.limits = limits
        self.cancel = cancel
        self.credentials = credentials
        self.policy = policy or PolicyEngine.default()

    def credential(self, namespace: str, name: str) -> str | None:
        with self.credentials.locked():
            return self.credentials.read().get(namespace, {}).get(name)

    def root(self, root_id: str) -> RootHandle:
        root = self.roots.get(root_id)
        if root is None:
            raise ToolError("unknown_root")
        return root

    async def execute(
        self,
        *,
        name: str,
        arguments: dict,
        session_id: str = "",
        run_id: str = "",
        tool_call_id: str = "",
        agent_type: str = "agent",
        approval: ApprovalGrant | None = None,
        execution_scope: str = "",
    ) -> ToolResult:
        self._check_cancelled()
        entry = self.registry.get(name)
        if entry is None:
            return tool_error("unknown_tool")
        try:
            args = entry.schema.model_validate(arguments)
        except ValidationError:
            return tool_error("invalid_arguments")

        consequential = any(spec.side_effect != "none" for spec in entry.capabilities)
        store = self.executions
        call = None
        if consequential and store is not None:
            if not session_id or not run_id or not tool_call_id:
                return tool_error("missing_execution_identity")
            if approval is not None and (
                approval.session_id != session_id
                or approval.run_id != run_id
                or approval.tool_call_id != tool_call_id
            ):
                return tool_error("approval_stale")
            # The scope is persisted before dispatch. Regenerating a turn can reuse
            # both the run ID and a provider-generated tool call ID.
            call = ToolExecution(
                run_id,
                tool_call_id,
                execution_scope,
                name,
                arguments_digest(session_id, agent_type, args.model_dump(mode="json")),
                approval.request_digest if approval else None,
            )
            # Describing the target can observe changes caused by the original call.
            previous = await asyncio.to_thread(store.lookup, call)
            if previous is not None:
                return previous

        try:
            capabilities = await asyncio.to_thread(entry.describe, args, self)
        except ToolError as error:
            return tool_error(error.code, detail=error.detail)
        except Exception:
            logger.exception("[tool:%s] capability description failed", name)
            return tool_error("capability_invalid")
        declared = {
            (
                capability.id,
                capability.version,
                capability.resource,
                capability.side_effect,
            )
            for capability in entry.capabilities
        }
        if any(
            (
                use.spec.id,
                use.spec.version,
                use.spec.resource,
                use.spec.side_effect,
            )
            not in declared
            for use in capabilities
        ):
            return tool_error("capability_invalid")
        request = PolicyRequest(
            session_id=session_id,
            run_id=run_id,
            tool_call_id=tool_call_id,
            agent_type=agent_type,
            tool_name=name,
            capabilities=capabilities,
            roots=self.roots,
        )
        decision = (
            self.policy.verify_approval(request, approval)
            if approval is not None
            else self.policy.evaluate(request)
        )
        if decision.effect == "deny":
            return tool_error(decision.reason_code)
        if decision.effect == "ask":
            raise PolicyApprovalRequired(request=request, decision=decision)

        if (
            store is not None
            and call is not None
            and not await asyncio.to_thread(store.reserve, call)
        ):
            previous = await asyncio.to_thread(store.lookup, call)
            return previous or tool_error("tool_outcome_unknown")
        self._check_cancelled()
        try:
            if entry.concurrency == "network":
                async with asyncio.timeout(self.limits.fetch_timeout_s):
                    result = await cast(Awaitable[ToolResult], entry.impl(args, self))
            elif consequential:
                result = await self._thread_effect(entry, args)
            else:
                async with asyncio.timeout(self.limits.tool_timeout_s):
                    result = await asyncio.to_thread(
                        cast(Callable[..., ToolResult], entry.impl), args, self
                    )
        except ToolError as error:
            logger.error(
                "[tool:%s] failed code=%s detail=%s",
                name,
                error.code,
                error.detail or error.code,
            )
            result = tool_error(
                error.code, retryable=error.retryable, detail=error.detail
            )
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

        else:
            if store is not None and call is not None:
                try:
                    await asyncio.to_thread(store.finish, call, result)
                except Exception:
                    logger.exception("Could not persist tool result for %s", name)
        self._check_cancelled()
        return result

    async def _thread_effect(self, entry, args) -> ToolResult:
        stopped = threading.Event()
        deadline = time.monotonic() + self.limits.tool_timeout_s
        runtime = copy(self)

        def check_commit():
            if stopped.is_set() or self.cancel.is_set() or time.monotonic() >= deadline:
                raise ToolError("write_aborted")

        runtime.before_commit = check_commit

        def invoke():
            check_commit()
            return entry.impl(args, runtime)

        worker = asyncio.create_task(asyncio.to_thread(invoke))
        try:
            async with asyncio.timeout(self.limits.tool_timeout_s):
                return await asyncio.shield(worker)
        except (TimeoutError, asyncio.CancelledError) as error:
            stopped.set()
            # Once execution has begun, drain the worker before reporting a result.
            await asyncio.gather(worker, return_exceptions=True)
            if (
                isinstance(error, TimeoutError)
                and not worker.cancelled()
                and worker.exception() is None
            ):
                return worker.result()
            raise

    def _check_cancelled(self) -> None:
        if self.cancel.is_set():
            raise asyncio.CancelledError
