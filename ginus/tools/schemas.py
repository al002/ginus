"""Argument schemas for the built-in tools."""

from pydantic import BaseModel, ConfigDict, Field


class StrictArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class FetchUrlArgs(StrictArguments):
    url: str = Field(min_length=1, max_length=2048)


class ReadFileArgs(StrictArguments):
    root_id: str = "workspace"
    path: str = Field(min_length=1, max_length=4096)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=8000, ge=1, le=16000)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class ListFilesArgs(StrictArguments):
    root_id: str = "workspace"
    path: str = Field(default=".", min_length=1, max_length=4096)
    limit: int = Field(default=100, ge=1, le=200)
