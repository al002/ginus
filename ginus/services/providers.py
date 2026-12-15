"""Provider configuration use cases.

Provider metadata is stored in SQLite; API keys live in a separate private
JSON file keyed by provider ``name``. The name is fixed at creation and cannot
be updated, so the key mapping never has to follow a rename. This service owns
the ordering between the two stores so callers never compensate by hand.
"""

import logging
from urllib.parse import urlparse

from ginus.credentials import CredentialStore
from ginus.errors import AppError, ConflictError, NotFoundError
from ginus.persistence.app_db.providers import ProviderRepository
from ginus.persistence.records import Provider

logger = logging.getLogger("ginus")

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class ProviderService:
    def __init__(self, repository: ProviderRepository, credentials: CredentialStore):
        self.repository = repository
        self.credentials = credentials

    def list(self) -> list[Provider]:
        return self.repository.list()

    def get(self, name: str) -> Provider:
        provider = self.repository.get_by_name(name)
        if provider is None:
            raise NotFoundError("provider_not_found")
        return provider

    def create(self, values: dict, api_key: str | None) -> Provider:
        if (
            values["enabled"]
            and api_key is None
            and not _is_loopback(values["base_url"])
        ):
            raise ConflictError("provider_credentials_missing")
        # Insert metadata first: a name conflict must fail before the existing
        # provider's key is touched.
        provider = self.repository.create(values)
        try:
            # Always write the entry, including clearing it when no key was
            # given, so a re-created name never inherits a stale key left by
            # an earlier failed cleanup.
            self._write_credential(provider["name"], api_key)
        except BaseException:
            self._delete_metadata_quietly(provider["provider_id"])
            raise
        return provider

    def update(self, name: str, changes: dict, api_key: str | None) -> Provider:
        if "name" in changes:
            raise ConflictError("provider_name_immutable")
        current = self.get(name)
        enabled = changes.get("enabled", bool(current["enabled"]))
        base_url = changes.get("base_url", current["base_url"])
        if (
            enabled
            and api_key is None
            and not _is_loopback(base_url)
            and not self._has_credential(name)
        ):
            raise ConflictError("provider_credentials_missing")

        previous_key = None
        if api_key is not None:
            previous_key = self._write_credential(name, api_key)
        try:
            provider = self.repository.update(current["provider_id"], changes)
        except BaseException:
            if api_key is not None:
                self._restore_credential_quietly(name, previous_key)
            raise
        if provider is None:
            if api_key is not None:
                self._restore_credential_quietly(name, previous_key)
            raise NotFoundError("provider_not_found")
        return provider

    def delete(self, name: str) -> None:
        current = self.get(name)
        # Remove the secret first. If the metadata delete is refused because
        # sessions still reference the provider, the key is restored.
        previous_key = self._write_credential(name, None)
        try:
            deleted = self.repository.delete(current["provider_id"])
        except BaseException:
            self._restore_credential_quietly(name, previous_key)
            raise
        if not deleted:
            self._restore_credential_quietly(name, previous_key)
            raise NotFoundError("provider_not_found")

    def _has_credential(self, name: str) -> bool:
        with self.credentials.locked():
            return name in self.credentials.read()["providers"]

    def _write_credential(self, name: str, api_key: str | None) -> str | None:
        """Set or remove the key for ``name`` and return its previous value."""
        with self.credentials.locked():
            data = self.credentials.read()
            providers = data["providers"]
            previous = providers.get(name)
            if api_key is None:
                if previous is None:
                    return None
                del providers[name]
            else:
                providers[name] = api_key
            self.credentials.write(data)
            return previous

    def _restore_credential_quietly(self, name: str, previous: str | None) -> None:
        try:
            self._write_credential(name, previous)
        except AppError:
            logger.exception(
                "[providers] failed to restore credential provider=%r", name
            )

    def _delete_metadata_quietly(self, provider_id: str) -> None:
        try:
            self.repository.delete(provider_id)
        except Exception:
            logger.exception(
                "[providers] failed to roll back provider provider_id=%s",
                provider_id,
            )


def _is_loopback(base_url: str) -> bool:
    return urlparse(base_url).hostname in LOOPBACK_HOSTS
