"""Register tool implementations and expose their schemas to chat models."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from ginus.tools.builtin.fetch_url import fetch_url
from ginus.tools.builtin.list_files import list_files
from ginus.tools.builtin.read_file import read_file
from ginus.tools.builtin.web_search import web_search
from ginus.tools.builtin.write_file import write_file
from ginus.tools.errors import ToolResult
from ginus.tools.schemas import (
    FetchUrlArgs,
    ListFilesArgs,
    ReadFileArgs,
    WebSearchArgs,
    WriteFileArgs,
)


@dataclass(frozen=True)
class ToolEntry:
    schema: type[BaseModel]
    impl: Callable[..., ToolResult | Awaitable[ToolResult]]
    concurrency: Literal["network", "thread"]
    description: str


REGISTRY = {
    "fetch_url": ToolEntry(
        schema=FetchUrlArgs,
        impl=fetch_url,
        concurrency="network",
        description=(
            "Fetch a public HTTP or HTTPS page and return its title, text, and final URL. "
            "JavaScript is disabled. Client-rendered pages may contain very little text."
        ),
    ),
    "read_file": ToolEntry(
        schema=ReadFileArgs,
        impl=read_file,
        concurrency="thread",
        description=(
            "Read a page of a UTF-8 text file up to 4 MiB using a path relative to an "
            "authorized root. Offsets and limits count decoded Unicode code points. "
            "Pass next_offset and the returned raw-byte sha256 to read the next page. "
            "A changed digest returns file_changed."
        ),
    ),
    "write_file": ToolEntry(
        schema=WriteFileArgs,
        impl=write_file,
        concurrency="thread",
        description=(
            "Create or fully replace a UTF-8 text file (up to 4 MiB) in the session "
            "workspace. Provide only a workspace-relative file path, never an absolute "
            "path. The parent directory must exist. Symbolic links and additional "
            "roots are forbidden. Read existing files before rewriting."
        ),
    ),
    "list_files": ToolEntry(
        schema=ListFilesArgs,
        impl=list_files,
        concurrency="thread",
        description=(
            "List the immediate children of a directory under an authorized root. "
            "Entries are sorted by name. Symbolic links are listed without following them."
        ),
    ),
    "web_search": ToolEntry(
        schema=WebSearchArgs,
        impl=web_search,
        concurrency="network",
        description=(
            "Search the public web with Tavily and return a concise answer. "
            "Use this for current information, research, and finding web sources."
        ),
    ),
}


def registry_for(agent_type: str) -> dict[str, ToolEntry]:
    return {
        name: entry
        for name, entry in REGISTRY.items()
        if name != "write_file" or agent_type == "agent"
    }


def tool_schemas(registry: dict[str, ToolEntry] = REGISTRY) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": entry.description,
                "parameters": entry.schema.model_json_schema(),
            },
        }
        for name, entry in registry.items()
    ]
