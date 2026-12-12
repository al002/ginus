"""Thread- and process-safe JSON files with atomic replacement.

The user configuration and the provider credential file are small JSON
documents that several requests may touch concurrently. This module provides
the locking, permission and durability primitives they share; callers add
their own document schema and translate ``StoreError`` codes into their
public error names.
"""

import json
import os
import stat
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

# Serializes all stores in this process. Callers must not nest ``locked()``.
_process_lock = threading.Lock()


class StoreError(Exception):
    """A coded low-level failure: ``permissions``, ``unavailable`` or ``corrupt``."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class JsonFile:
    """A JSON document guarded by ``<name>.lock`` and replaced atomically.

    ``private`` adds the hardening required for secrets: owner-only directory
    and file modes, ``O_NOFOLLOW`` opens and an owner check on every access.
    """

    def __init__(self, path: Path, *, private: bool = False):
        self.path = path
        self.private = private

    @contextmanager
    def locked(self):
        with _process_lock:
            directory = self.path.parent
            try:
                directory.mkdir(
                    parents=True,
                    exist_ok=True,
                    mode=0o700 if self.private else 0o777,
                )
                if self.private:
                    _harden_directory(directory)
                lock_path = directory / (self.path.name + ".lock")
                fd = os.open(
                    lock_path,
                    os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0),
                    0o600 if self.private else 0o666,
                )
                try:
                    if self.private:
                        _harden_file(fd)
                    _lock_fd(fd)
                    yield self
                finally:
                    os.close(fd)
            except StoreError:
                raise
            except PermissionError as error:
                raise StoreError("permissions") from error
            except OSError as error:
                raise StoreError("unavailable") from error

    def read(self) -> dict | None:
        """Return the parsed object, or ``None`` when the file does not exist."""
        if self.private and self.path.is_symlink():
            raise StoreError("permissions")
        try:
            fd = os.open(
                self.path,
                os.O_RDONLY | (os.O_NOFOLLOW if self.private else 0),
            )
        except FileNotFoundError:
            return None
        except PermissionError as error:
            raise StoreError("permissions") from error
        except OSError as error:
            raise StoreError("unavailable") from error
        try:
            if self.private:
                _harden_file(fd)
            with os.fdopen(fd, encoding="utf-8") as stream:
                fd = -1
                try:
                    data = json.load(stream)
                except (ValueError, UnicodeError) as error:
                    raise StoreError("corrupt") from error
        finally:
            if fd != -1:
                os.close(fd)
        if not isinstance(data, dict):
            raise StoreError("corrupt")
        return data

    def write(self, data: dict) -> None:
        fd = -1
        temporary = None
        try:
            # mkstemp creates the file with mode 0600 and a unique name in the
            # target directory, so os.replace never crosses filesystems.
            fd, temporary = tempfile.mkstemp(
                prefix=f".{self.path.name}-", dir=self.path.parent
            )
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                fd = -1
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            temporary = None
            if os.name != "nt":
                directory_fd = os.open(self.path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
        except PermissionError as error:
            raise StoreError("permissions") from error
        except OSError as error:
            raise StoreError("unavailable") from error
        finally:
            if fd != -1:
                os.close(fd)
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass


def _lock_fd(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        if os.fstat(fd).st_size == 0:
            os.write(fd, b"\0")
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX)


def _harden_directory(path: Path) -> None:
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise StoreError("permissions")
    if os.name == "nt":
        return
    if info.st_uid != os.geteuid():
        raise StoreError("permissions")
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        current = os.fstat(fd)
        if current.st_uid != os.geteuid() or (current.st_dev, current.st_ino) != (
            info.st_dev,
            info.st_ino,
        ):
            raise StoreError("permissions")
        if stat.S_IMODE(current.st_mode) != 0o700:
            os.fchmod(fd, 0o700)
    finally:
        os.close(fd)


def _harden_file(fd: int) -> None:
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode):
        raise StoreError("permissions")
    if os.name == "nt":
        return
    if info.st_uid != os.geteuid():
        raise StoreError("permissions")
    if stat.S_IMODE(info.st_mode) != 0o600:
        os.fchmod(fd, 0o600)
