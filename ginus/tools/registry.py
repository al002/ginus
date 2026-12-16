"""Register tool implementations and expose their schemas to chat models."""

from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from typing import Literal

from pydantic import BaseModel

from ginus.policy import CapabilitySpec, CapabilityUse, capability_spec, mode_allows
from ginus.tools.builtin.fetch_url import fetch_url
from ginus.tools.builtin.list_files import list_files
from ginus.tools.builtin.read_file import read_file
from ginus.tools.builtin.web_search import web_search
from ginus.tools.builtin.write_file import validated_bytes, write_file
from ginus.tools.errors import ToolError, ToolResult
from ginus.tools.files import (
    inspect_write_target,
    relative_write_path,
    verify_write_target,
)
from ginus.tools.network import validate_url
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
    capabilities: tuple[CapabilitySpec, ...]
    describe: Callable[[BaseModel, object], tuple[CapabilityUse, ...]]


def _file_capability(
    capability_id: str,
    args: BaseModel,
    runtime: object,
    *,
    root_id: str,
    path: str,
) -> tuple[CapabilityUse, ...]:
    roots = getattr(runtime, "roots", {})
    root = roots.get(root_id)
    root_authorized = root is not None
    if root_authorized:
        try:
            root.verify()
        except ToolError:
            root_authorized = False
    return (
        CapabilityUse(
            spec=capability_spec(capability_id),
            target={"root_id": root_id, "path": path},
            normalized_arguments=args.model_dump(mode="json"),
            facts={"root_authorized": root_authorized},
        ),
    )


def _describe_read_file(args, runtime):
    return _file_capability(
        "filesystem.read",
        args,
        runtime,
        root_id=args.root_id,
        path=args.path,
    )


def _describe_list_files(args, runtime):
    return _file_capability(
        "filesystem.list_files",
        args,
        runtime,
        root_id=args.root_id,
        path=args.path,
    )


def _describe_write_file(args, runtime):
    root = runtime.root("workspace")
    relative = relative_write_path(root, args.path)
    path = relative.as_posix()
    size = len(validated_bytes(args.content))
    current = inspect_write_target(root, relative)
    approved = getattr(runtime, "expected", None)
    if approved is not None:
        verify_write_target(root, relative, approved)
        expected = approved
    else:
        expected = current
    return (
        CapabilityUse(
            spec=capability_spec("filesystem.write"),
            target={"root_id": "workspace", "path": path},
            normalized_arguments={**args.model_dump(mode="json"), "path": path},
            facts={
                "root_authorized": True,
                "operation": expected.operation,
                "bytes": size,
                "precondition": asdict(expected),
            },
        ),
    )


def _describe_fetch_url(args, runtime):
    allowed = False
    try:
        validate_url(args.url)
    except ToolError:
        pass
    else:
        allowed = True
    return (
        CapabilityUse(
            spec=capability_spec("network.fetch"),
            target={"url": args.url},
            normalized_arguments=args.model_dump(mode="json"),
            facts={"network_allowed": allowed},
        ),
    )


def _describe_web_search(args, runtime):
    return (
        CapabilityUse(
            spec=capability_spec("network.search"),
            target={"service": "tavily"},
            normalized_arguments=args.model_dump(mode="json"),
            facts={"network_allowed": True},
        ),
    )


REGISTRY = {
    "fetch_url": ToolEntry(
        schema=FetchUrlArgs,
        impl=fetch_url,
        concurrency="network",
        description=(
            "Fetch a public HTTP or HTTPS page and return its title, text, and final URL. "
            "JavaScript is disabled. Client-rendered pages may contain very little text."
        ),
        capabilities=(capability_spec("network.fetch"),),
        describe=_describe_fetch_url,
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
        capabilities=(capability_spec("filesystem.read"),),
        describe=_describe_read_file,
    ),
    "write_file": ToolEntry(
        schema=WriteFileArgs,
        impl=write_file,
        concurrency="thread",
        description=(
            "Write a UTF-8 text file (up to 4 MiB) in the session workspace. "
            "The approved content replaces the complete file when the destination "
            "already exists. Provide only a workspace-relative file path. Missing "
            "parent directories are created automatically. Symbolic links and "
            "additional roots are forbidden."
        ),
        capabilities=(capability_spec("filesystem.write"),),
        describe=_describe_write_file,
    ),
    "list_files": ToolEntry(
        schema=ListFilesArgs,
        impl=list_files,
        concurrency="thread",
        description=(
            "List the immediate children of a directory under an authorized root. "
            "Entries are sorted by name. Symbolic links are listed without following them."
        ),
        capabilities=(capability_spec("filesystem.list_files"),),
        describe=_describe_list_files,
    ),
    "web_search": ToolEntry(
        schema=WebSearchArgs,
        impl=web_search,
        concurrency="network",
        description=(
            "Search the public web with Tavily and return a concise answer. "
            "Use this for current information, research, and finding web sources."
        ),
        capabilities=(capability_spec("network.search"),),
        describe=_describe_web_search,
    ),
}


def registry_for(agent_type: str) -> dict[str, ToolEntry]:
    return {
        name: entry
        for name, entry in REGISTRY.items()
        if all(mode_allows(agent_type, spec.id) for spec in entry.capabilities)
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
