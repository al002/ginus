"""Ephemeral dependencies and failure normalization for one run."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from langchain_core.messages import BaseMessage
    from langchain_core.runnables import Runnable

    from ginus.agent.budget import Limits
    from ginus.agent.events import RunEmitter
    from ginus.tools.dispatcher import ToolDispatcher
    from ginus.tools.files import RootHandle


class ModelFailure(Exception):
    def __init__(self, code: str, *, retryable: bool = False):
        self.code = code
        self.retryable = retryable
        super().__init__(code)


_ERROR_CODES = {
    "APITimeoutError": "provider_timeout",
    "APIConnectionError": "provider_unreachable",
    "ConnectError": "provider_unreachable",
    "ConnectTimeout": "provider_timeout",
    "ReadTimeout": "provider_timeout",
    "WriteTimeout": "provider_timeout",
    "PoolTimeout": "provider_timeout",
    "AuthenticationError": "provider_auth",
    "PermissionDeniedError": "provider_auth",
    "RateLimitError": "rate_limited",
}


def classify_model_error(error: BaseException) -> ModelFailure:
    code = _ERROR_CODES.get(type(error).__name__)
    if code is None:
        code = {
            401: "provider_auth",
            403: "provider_auth",
            429: "rate_limited",
        }.get(getattr(error, "status_code", None), "provider_error")
    return ModelFailure(code, retryable=code != "provider_auth")


@dataclass(frozen=True)
class RunContext:
    model: Runnable
    dispatcher: ToolDispatcher
    emitter: RunEmitter
    cancel: asyncio.Event
    deadline: float
    limits: Limits
    fingerprint: str
    roots: dict[str, RootHandle]
    system_prompt: str = ""
    summary_model: Runnable | None = None

    def check_cancelled(self) -> None:
        if self.cancel.is_set():
            raise asyncio.CancelledError

    async def call_model(self, messages: list) -> BaseMessage:
        self.check_cancelled()
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise ModelFailure("active_time_exhausted")
        timeout = asyncio.timeout(min(self.limits.model_timeout_s, remaining))
        try:
            async with timeout:
                return await self.model.ainvoke(messages)
        except TimeoutError as error:
            if timeout.expired() and time.monotonic() >= self.deadline:
                raise ModelFailure("active_time_exhausted") from error
            raise ModelFailure("provider_timeout", retryable=True) from error
        except asyncio.CancelledError:
            raise
        except Exception as error:
            raise classify_model_error(error) from error

    async def call_model_stream(self, messages: list) -> BaseMessage:
        """Invoke the model while forwarding only textual output fragments."""
        self.check_cancelled()
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise ModelFailure("active_time_exhausted")
        timeout = asyncio.timeout(min(self.limits.model_timeout_s, remaining))
        try:
            async with timeout:
                stream = self.model.astream(messages)
                answer = None
                async for chunk in stream:
                    self.check_cancelled()
                    if answer is None:
                        answer = chunk
                    else:
                        answer = answer + chunk
                    text = getattr(chunk, "text", "")
                    if text:
                        self.emitter.delta(text)
                if answer is None:
                    raise ModelFailure("provider_error")
                return answer
        except TimeoutError as error:
            if timeout.expired() and time.monotonic() >= self.deadline:
                raise ModelFailure("active_time_exhausted") from error
            raise ModelFailure("provider_timeout", retryable=True) from error
        except asyncio.CancelledError:
            raise
        except ModelFailure:
            raise
        except Exception as error:
            raise classify_model_error(error) from error
