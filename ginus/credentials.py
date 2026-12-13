"""Provider API key storage.

Keys live outside the application database in provider and integration-specific
namespaces. Provider names are immutable after creation, so that mapping stays
stable while other integrations can evolve independently.
"""

import os
from contextlib import contextmanager
from pathlib import Path

from ginus.errors import UnavailableError
from ginus.json_store import JsonFile, StoreError
from ginus.paths import ConfigDirectoryError, user_config_dir


class CredentialStoreError(UnavailableError):
    pass


def credentials_path() -> Path:
    override = os.environ.get("GINUS_CREDENTIALS_FILE")
    if override is not None:
        path = Path(override).expanduser()
        if not path.is_absolute():
            raise CredentialStoreError("credential_store_unavailable")
        return path
    try:
        return user_config_dir() / "credentials.json"
    except ConfigDirectoryError as error:
        raise CredentialStoreError("credential_store_unavailable") from error


def _store_error(error: StoreError) -> CredentialStoreError:
    return CredentialStoreError(f"credential_store_{error.code}")


class CredentialStore:
    def __init__(self, path: Path):
        self.path = path
        self._file = JsonFile(path, private=True)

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
            return {"providers": {}}
        providers = data.get("providers", {})
        if not isinstance(providers, dict):
            raise CredentialStoreError("credential_store_corrupt")
        for key, value in providers.items():
            if (
                not isinstance(key, str)
                or not key
                or key != key.strip()
                or not isinstance(value, str)
                or not value
            ):
                raise CredentialStoreError("credential_store_corrupt")
        web_search = data.get("web_search", {})
        if not isinstance(web_search, dict):
            raise CredentialStoreError("credential_store_corrupt")
        if any(
            not isinstance(key, str)
            or not key
            or not isinstance(value, str)
            for key, value in web_search.items()
        ):
            raise CredentialStoreError("credential_store_corrupt")
        data.setdefault("providers", providers)
        return data

    def write(self, data: dict) -> None:
        try:
            self._file.write(data)
        except StoreError as error:
            raise _store_error(error) from error
