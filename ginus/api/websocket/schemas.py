from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DebugMessage(BaseModel):
    message_id: UUID
    text: str = Field(min_length=1, max_length=4000)


class DebugCommand(BaseModel):
    type: Literal["debug.send"]
    request_id: UUID
    payload: DebugMessage


class EmptyPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PingCommand(BaseModel):
    type: Literal["ping"]
    request_id: UUID
    payload: EmptyPayload


class UserContentBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["text"]
    text: str = Field(min_length=1, max_length=4000)


class SessionCreatePayload(BaseModel):
    session_id: UUID
    provider_id: UUID
    model: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=200)
    content: list[UserContentBlock] = Field(min_length=1)


class SessionCreateCommand(BaseModel):
    type: Literal["session.create"]
    request_id: UUID
    payload: SessionCreatePayload


