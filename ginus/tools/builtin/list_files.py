"""List the immediate entries of an authorized directory."""

from ginus.tools.errors import ToolResult, ok_result
from ginus.tools.files import directory_entries
from ginus.tools.schemas import ListFilesArgs


def list_files(args: ListFilesArgs, runtime) -> ToolResult:
    entries = directory_entries(runtime.root(args.root_id), args.path, args.limit + 1)
    return ok_result(
        data={"entries": entries[: args.limit]},
        source=None,
        truncated=len(entries) > args.limit,
    )
