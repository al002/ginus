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


class WriteFileArgs(StrictArguments):
    path: str = Field(
        min_length=1,
        max_length=4096,
        description="File path relative to the session workspace only, e.g. notes/report.txt.",
    )
    content: str


class ListFilesArgs(StrictArguments):
    root_id: str = "workspace"
    path: str = Field(default=".", min_length=1, max_length=4096)
    limit: int = Field(default=100, ge=1, le=200)


class WebSearchArgs(StrictArguments):
    query: str = Field(min_length=1, max_length=1000)
    max_results: int = Field(default=5, ge=1, le=10)
    topic: str = Field(default="general", pattern=r"^(general|news|finance)$")
    search_depth: str = Field(default="basic", pattern=r"^(basic|advanced|fast|ultra-fast)$")
    time_range: str | None = Field(default=None, pattern=r"^(day|week|month|year)$")
    include_domains: list[str] = Field(default_factory=list, max_length=20)
    exclude_domains: list[str] = Field(default_factory=list, max_length=20)
