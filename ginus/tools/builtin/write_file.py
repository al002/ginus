"""Create or replace a UTF-8 text file in the session workspace."""

import hashlib

from ginus.tools.errors import ToolError, ToolResult, ok_result
from ginus.tools.files import MAX_FILE_BYTES, write_within
from ginus.tools.schemas import WriteFileArgs


def write_file(args: WriteFileArgs, runtime) -> ToolResult:
    root = runtime.root("workspace")
    raw = args.content.encode("utf-8")
    if len(raw) > MAX_FILE_BYTES:
        raise ToolError("file_too_large")
    if b"\x00" in raw:
        raise ToolError("unsupported_binary")

    path = write_within(
        root, args.path, raw, before_commit=getattr(runtime, "before_commit", None)
    )
    digest = hashlib.sha256(raw).hexdigest()
    return ok_result(
        data={"bytes_written": len(raw), "sha256": digest},
        source={
            "kind": "file",
            "root_id": root.root_id,
            "path": path.as_posix(),
            "sha256": digest,
        },
    )
