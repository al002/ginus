"""Shared platform-specific application paths."""

import os
import sys
from pathlib import Path


class ConfigDirectoryError(ValueError):
    pass


def user_config_dir() -> Path:
    """Return the Ginus config directory without creating it."""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if not appdata or not Path(appdata).is_absolute():
            raise ConfigDirectoryError("APPDATA must be an absolute path")
        return Path(appdata) / "ginus"

    config_home = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if sys.platform == "darwin" or not config_home.is_absolute():
        config_home = Path.home() / ".config"
    return config_home / "ginus"
