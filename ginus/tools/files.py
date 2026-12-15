"""Read, write and list files relative to an authorized root."""

import errno
import hashlib
import heapq
import os
import secrets
import stat
from collections.abc import Callable
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from os import path as os_path
from os import stat_result
from pathlib import Path, PureWindowsPath
from typing import Literal

from ginus.persistence.records import Workspace
from ginus.tools.errors import ToolError

MAX_FILE_BYTES = 4 * 1024 * 1024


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
    def from_workspace(cls, workspace: Workspace) -> "RootHandle":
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


def _check_directory(info: stat_result) -> None:
    if _is_link(info):
        raise ToolError("symlink_forbidden")
    if not stat.S_ISDIR(info.st_mode):
        raise ToolError("not_directory")


@dataclass(frozen=True)
class WritePrecondition:
    operation: Literal["create", "replace"]
    root_identity: str
    relative_path: str
    parent_path: str
    parent_identity: str
    target_identity: str | None
    target_sha256: str | None


def inspect_write_target(root: RootHandle, relative: Path) -> WritePrecondition:
    """Capture the nearest existing parent without creating anything."""
    root.verify()
    parent = root.path
    identity = root.identity
    try:
        for part in relative.parent.parts:
            child = parent / part
            info = child.lstat()
            _check_directory(info)
            parent, identity = child, _identity(info)
        target = parent / relative.name
        info = target.lstat()
    except FileNotFoundError:
        return WritePrecondition(
            "create",
            root.identity,
            relative.as_posix(),
            parent.relative_to(root.path).as_posix(),
            identity,
            None,
            None,
        )
    if _is_link(info):
        raise ToolError("symlink_forbidden")
    if not stat.S_ISREG(info.st_mode):
        raise ToolError("not_regular_file")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(
        os.open(target, flags | getattr(os, "O_NONBLOCK", 0)), "rb"
    ) as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ToolError("approval_stale")
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return WritePrecondition(
        "replace",
        root.identity,
        relative.as_posix(),
        relative.parent.as_posix(),
        identity,
        _identity(info),
        digest,
    )


@contextmanager
def _write_directory(root: RootHandle, parent: Path):
    """Pin the verified directory so a path swap cannot redirect replacement."""
    root.verify()
    if os.name == "nt":
        # Reject junctions and reparse points before descending.
        directory = root.path
        for part in parent.parts:
            directory /= part
            with suppress(FileExistsError):
                directory.mkdir(mode=0o700)
            _check_directory(directory.lstat())
        yield resolve_within(root, str(parent)), None
        return

    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(root.path, flags)
    try:
        if _identity(os.fstat(fd)) != root.identity:
            raise ToolError("root_identity_changed")
        for part in parent.parts:
            try:
                _check_directory(os.stat(part, dir_fd=fd, follow_symlinks=False))
            except FileNotFoundError:
                with suppress(FileExistsError):
                    os.mkdir(part, mode=0o700, dir_fd=fd)
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        directory = resolve_within(root, str(parent))
        if not os.path.samestat(directory.lstat(), os.fstat(fd)):
            raise ToolError("root_identity_changed")
        yield Path("."), fd
    finally:
        os.close(fd)


def relative_write_path(root: RootHandle, value: str) -> Path:
    path = Path(value)
    if path.is_absolute():
        # Keep symlinks and traversal components visible to the checks below.
        try:
            path = path.relative_to(root.path)
        except ValueError as error:
            raise ToolError("path_outside_root") from error
    relative = _relative_path(str(path))
    if not relative.name or value.endswith((os.sep, os.sep + ".")):
        raise ToolError("invalid_path")

    return relative


def write_within(
    root: RootHandle,
    value: str,
    raw: bytes,
    *,
    before_commit: Callable[[], None] | None = None,
) -> Path:
    """Replace the directory entry without modifying any hard-linked copies."""
    relative = relative_write_path(root, value)
    with _write_directory(root, relative.parent) as (directory, fd):
        target = directory / relative.name
        try:
            info = os.stat(target, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            info = None
        if info is not None:
            if _is_link(info):
                raise ToolError("symlink_forbidden")
            if not stat.S_ISREG(info.st_mode):
                raise ToolError("not_regular_file")

        temporary = directory / f".ginus-{secrets.token_hex(16)}.tmp"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        stream_fd = os.open(temporary, flags, 0o600, dir_fd=fd)
        try:
            with os.fdopen(stream_fd, "wb") as stream:
                stream.write(raw)
                if info is not None and os.name != "nt":
                    os.fchmod(stream.fileno(), info.st_mode & 0o777)
            parent = resolve_within(root, str(relative.parent))
            if fd is not None and not os.path.samestat(parent.lstat(), os.fstat(fd)):
                raise ToolError("root_identity_changed")
            if before_commit is not None:
                before_commit()
            os.replace(temporary, target, src_dir_fd=fd, dst_dir_fd=fd)
        except BaseException:
            with suppress(FileNotFoundError):
                os.unlink(temporary, dir_fd=fd)
            raise
    return relative
