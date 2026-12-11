"""User-level Ginus configuration.

This file deliberately lives outside ``<app-data>``.  The latter contains
application state, while this module stores user-selected locations that may
be changed without moving the database or session history.
"""

import json
import os
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from ginus.paths import ConfigDirectoryError, user_config_dir


class ConfigStoreError(Exception):
    """A configuration file could not be read or safely written."""


class ConfigValidationError(ConfigStoreError):
    """A configured value is syntactically valid JSON but unusable."""


def config_path() -> Path:
    """Return the platform-specific user configuration file path.

    ``GINUS_CONFIG_FILE`` is intended for tests and managed installations and
    must be an absolute path. Linux honors the XDG config directory;
    macOS uses ``~/.config/ginus/config.json``. Windows uses
    ``%APPDATA%\\ginus\\config.json``.
    """

    override = os.environ.get("GINUS_CONFIG_FILE")
    if override is not None:
        path = Path(override).expanduser()
        if not path.is_absolute():
            raise ConfigStoreError("config_store_unavailable")
        return path

    try:
        return user_config_dir() / "config.json"
    except ConfigDirectoryError as error:
        raise ConfigStoreError("config_store_unavailable") from error


def default_workspace_root() -> Path:
    """Return the default per-user workspace parent directory."""

    return (Path.home() / "Ginus").resolve()


def normalize_workspace_root(value: str | os.PathLike[str]) -> Path:
    """Expand and normalize a workspace root without requiring it to exist."""

    try:
        if not value or "\0" in os.fspath(value):
            raise ValueError("Empty path or NUL byte")
        if os.name == "nt" and os.path.isreserved(value):
            raise ValueError("Reserved Windows path")
        path = Path(value).expanduser()
        if not path.is_absolute():
            raise ConfigValidationError("workspace_root_must_be_absolute")
        return path.resolve(strict=False)
    except (TypeError, ValueError, OSError, RuntimeError) as error:
        raise ConfigValidationError("workspace_root_invalid") from error


_thread_lock = threading.RLock()


class ConfigStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def locked(self):
        try:
            with _thread_lock:
                directory = self.path.parent
                directory.mkdir(parents=True, exist_ok=True)
                lock_path = directory / (self.path.name + ".lock")
                fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o666)
                try:
                    if os.name == "nt":
                        import msvcrt

                        if os.fstat(fd).st_size == 0:
                            os.write(fd, b"\0")
                        os.lseek(fd, 0, os.SEEK_SET)
                        msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(fd, fcntl.LOCK_EX)
                    yield self
                finally:
                    os.close(fd)
        except ConfigStoreError:
            raise
        except PermissionError as error:
            raise ConfigStoreError("config_store_permissions") from error
        except OSError as error:
            raise ConfigStoreError("config_store_unavailable") from error

    def read(self) -> dict:
        try:
            with self.path.open(encoding="utf-8") as stream:
                data = json.load(stream)
        except FileNotFoundError:
            return {}
        except (ValueError, UnicodeError) as error:
            raise ConfigStoreError("config_store_corrupt") from error
        if not isinstance(data, dict):
            raise ConfigStoreError("config_store_corrupt")
        if "workspace_root" in data:
            value = data["workspace_root"]
            if not isinstance(value, str) or not value.strip():
                raise ConfigStoreError("config_store_corrupt")
            try:
                normalize_workspace_root(value)
            except ConfigValidationError as error:
                raise ConfigStoreError("config_store_corrupt") from error
        return data

    def get_workspace_root(self) -> Path:
        with self.locked():
            data = self.read()
            value = data.get("workspace_root")
            return (
                default_workspace_root()
                if value is None
                else normalize_workspace_root(value)
            )

    def set_workspace_root(self, value: str) -> Path:
        path = normalize_workspace_root(value)
        with self.locked():
            data = self.read()
            try:
                path.mkdir(parents=True, exist_ok=True, mode=0o700)
                # Check actual write access without changing permissions on an
                # existing user directory or relying on os.access().
                with tempfile.TemporaryFile(dir=path):
                    pass
            except (FileExistsError, NotADirectoryError) as error:
                raise ConfigValidationError("workspace_root_not_directory") from error
            except PermissionError as error:
                raise ConfigStoreError("workspace_root_permissions") from error
            except OSError as error:
                raise ConfigStoreError("workspace_root_unavailable") from error
            data["workspace_root"] = str(path)
            self.write(data)
        return path

    def write(self, data: dict):
        temporary = self.path.with_name(f".config-{uuid4().hex}")
        try:
            with temporary.open("x", encoding="utf-8") as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            if os.name != "nt":
                directory_fd = os.open(self.path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
        finally:
            temporary.unlink(missing_ok=True)
