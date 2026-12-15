"""WebSocket command envelopes.

Every command is strict about unknown fields: an unrecognized field usually
means the client speaks a different protocol revision, and silently ignoring
it would hide that.
"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from ginus.limits import MAX_MESSAGE_CHARS


class DebugMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: UUID
    text: str = Field(min_length=1, max_length=4000)


class DebugCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["debug.send"]
    request_id: UUID
    payload: DebugMessage


class EmptyPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PingCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["ping"]
    request_id: UUID
    payload: EmptyPayload


class SessionCreatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    session_id: UUID
    provider_id: UUID
    agent_type: Literal["agent", "ask", "plan"]
    model: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)


class SessionCreateCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["session.create"]
    request_id: UUID
    payload: SessionCreatePayload


class MessageSendPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    session_id: UUID
    text: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class MessageSendCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["message.send"]
    request_id: UUID
    payload: MessageSendPayload


class MessageEditPayload(MessageSendPayload):
    message_id: UUID
    revision: int = Field(gt=0)


class MessageEditCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["message.edit"]
    request_id: UUID
    payload: MessageEditPayload


class RunTargetPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    run_id: UUID


class RunCancelCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["run.cancel"]
    request_id: UUID
    payload: RunTargetPayload


class RunResumeCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["run.resume"]
    request_id: UUID
    payload: RunTargetPayload


class RunDismissCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["run.dismiss"]
    request_id: UUID
    payload: RunTargetPayload


class RunDecisionPayload(RunTargetPayload):
    interrupt_id: str = Field(min_length=1, max_length=200)
    decision: Literal["approve", "reject"]


class RunDecisionCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["run.decide"]
    request_id: UUID
    payload: RunDecisionPayload


class SessionSubscribePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    after_seq: int = Field(default=0, ge=0)


class SessionSubscribeCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["session.subscribe"]
    request_id: UUID
    payload: SessionSubscribePayload
