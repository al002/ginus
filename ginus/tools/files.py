"""Open files and list directories relative to an authorized root."""

import errno
import heapq
import stat
from dataclasses import dataclass
from os import path as os_path
from os import stat_result
from pathlib import Path, PureWindowsPath

from ginus.tools.errors import ToolError


@dataclass(frozen=True)
class RootHandle:
    root_id: str
    path: Path
    identity: str

    @classmethod
    def open(cls, root_id: str, path: str) -> "RootHandle":
        resolved = Path(path).expanduser().resolve(strict=True)
        info = resolved.stat()
        if not stat.S_ISDIR(info.st_mode):
            raise ToolError("root_not_directory")
        return cls(root_id, resolved, _identity(info))

    @classmethod
    def from_workspace(cls, workspace: dict) -> "RootHandle":
        return cls(
            "workspace", Path(workspace["root_path"]), workspace["root_identity"]
        )

    def verify(self) -> None:
        try:
            info = self.path.lstat()
        except OSError as error:
            raise ToolError("root_unavailable") from error
        if (
            _is_link(info)
            or not stat.S_ISDIR(info.st_mode)
            or _identity(info) != self.identity
        ):
            raise ToolError("root_identity_changed")


def _identity(info: stat_result) -> str:
    return f"{info.st_dev}:{info.st_ino}"


def _relative_path(value: str) -> Path:
    if "\0" in value:
        raise ToolError("invalid_path")
    relative = Path(value)
    windows = PureWindowsPath(value)
    if (
        relative.anchor
        or windows.anchor
        or ".." in relative.parts
        or ".." in windows.parts
    ):
        raise ToolError("path_outside_root")
    is_reserved = getattr(os_path, "isreserved", None)
    if is_reserved is not None and any(is_reserved(part) for part in relative.parts):
        raise ToolError("invalid_path")
    return relative


def resolve_within(root: RootHandle, value: str) -> Path:
    relative = _relative_path(value)
    root.verify()
    path = root.path
    try:
        for part in relative.parts:
            path = path / part
            if _is_link(path.lstat()):
                raise ToolError("symlink_forbidden")
        if not path.resolve(strict=True).is_relative_to(root.path):
            raise ToolError("path_outside_root")
    except OSError as error:
        if (
            isinstance(error, (FileNotFoundError, NotADirectoryError))
            or error.errno == errno.ENAMETOOLONG
        ):
            raise ToolError("file_not_found") from error
        raise
    return path


def directory_entries(root: RootHandle, value: str, limit: int) -> list[dict]:
    path = resolve_within(root, value)
    if not path.is_dir():
        raise ToolError("file_not_found")
    selected = heapq.nsmallest(limit, path.iterdir(), key=lambda entry: entry.name)
    result = []
    for entry in selected:
        try:
            info = entry.lstat()
        except FileNotFoundError:
            continue
        result.append({"name": entry.name, "type": _kind(info), "size": info.st_size})
    return result


def _is_link(info: stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _kind(info: stat_result) -> str:
    if _is_link(info):
        return "symlink"
    if stat.S_ISREG(info.st_mode):
        return "file"
    if stat.S_ISDIR(info.st_mode):
        return "directory"
    return "other"
