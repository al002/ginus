"""User-level Ginus configuration.

This file deliberately lives outside ``<app-data>``.  The latter contains
application state, while this module stores user-selected locations that may
be changed without moving the database or session history.
"""

import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from ginus.errors import UnavailableError
from ginus.json_store import JsonFile, StoreError
from ginus.paths import ConfigDirectoryError, user_config_dir


class ConfigStoreError(UnavailableError):
    """A configuration file could not be read or safely written."""


class ConfigValidationError(ConfigStoreError):
    """A configured value is syntactically valid JSON but unusable."""

    status_code = 422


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


def _store_error(error: StoreError) -> ConfigStoreError:
    return ConfigStoreError(f"config_store_{error.code}")


class ConfigStore:
    def __init__(self, path: Path):
        self.path = path
        self._file = JsonFile(path)

    @contextmanager
    def locked(self):
        try:
            with self._file.locked():
                yield self
        except StoreError as error:
            raise _store_error(error) from error

    def read(self) -> dict:
        try:
            data = self._file.read()
        except StoreError as error:
            raise _store_error(error) from error
        if data is None:
            return {}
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
            self._write(data)
        return path

    def _write(self, data: dict) -> None:
        try:
            self._file.write(data)
        except StoreError as error:
            raise _store_error(error) from error
