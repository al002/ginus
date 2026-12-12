"""Read a bounded page of UTF-8 text from an authorized regular file."""

import hashlib
import stat

from ginus.tools.errors import ToolError, ToolResult, ok_result
from ginus.tools.files import resolve_within
from ginus.tools.schemas import ReadFileArgs

MAX_FILE_BYTES = 4 * 1024 * 1024


def read_file(args: ReadFileArgs, runtime) -> ToolResult:
    root = runtime.root(args.root_id)
    path = resolve_within(root, args.path)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ToolError(
            "file_not_found", detail="The path must refer to a regular file."
        )
    if info.st_size > MAX_FILE_BYTES:
        raise ToolError("file_too_large")
    with path.open("rb") as stream:
        raw = stream.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise ToolError("file_too_large")
    if b"\x00" in raw[:8192]:
        raise ToolError("unsupported_binary")

    digest = hashlib.sha256(raw).hexdigest()
    if args.sha256 is not None and args.sha256 != digest:
        raise ToolError("file_changed")
    text = raw.decode("utf-8", errors="replace")
    page = text[args.offset : args.offset + args.limit]
    end = args.offset + len(page)
    eof = end >= len(text)
    return ok_result(
        data={
            "text": page,
            "next_offset": end,
            "eof": eof,
            "sha256": digest,
            "total_chars": len(text),
        },
        source={
            "kind": "file",
            "root_id": args.root_id,
            "path": path.relative_to(root.path).as_posix(),
            "sha256": digest,
        },
        truncated=not eof,
    )
