import json
import os
import stat
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi import Response
from pydantic import ValidationError

from ginus.api.routes.providers import (
    create_provider,
    delete_provider,
    get_provider,
    update_provider,
)
from ginus.api.schemas import ProviderCreate, ProviderUpdate
from ginus.credentials import CredentialStore, CredentialStoreError, credentials_path
from ginus.errors import ConflictError, NotFoundError
from ginus.persistence.app_db.providers import ProviderRepository
from ginus.services.providers import ProviderService
from ginus.storage import bootstrap_database


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("GINUS_CREDENTIALS_FILE", str(tmp_path / "credentials.json"))
    database = tmp_path / "app.sqlite3"
    bootstrap_database(database)
    return ProviderService(
        ProviderRepository(database),
        CredentialStore(tmp_path / "credentials.json"),
    )


def read_keys(path):
    return json.loads(path.read_text(encoding="utf-8"))["providers"]


def test_create_update_delete_keyed_by_name(service, tmp_path):
    request = SimpleNamespace(url_for=lambda *args, **kwargs: "/provider")
    response = Response()
    payload = ProviderCreate(
        name="original",
        base_url="https://example.com",
        models=[{"name": "m"}],
        api_key="secret-one",
    )
    provider = create_provider(payload, request, response, service)
    assert provider["enabled"] == 0
    assert get_provider("original", service)["provider_id"] == provider["provider_id"]
    path = tmp_path / "credentials.json"
    assert read_keys(path) == {"original": "secret-one"}
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.with_name(path.name + ".lock").stat().st_mode) == 0o600

    update_provider("original", ProviderUpdate(api_key="secret-two"), service)
    assert read_keys(path) == {"original": "secret-two"}
    update_provider("original", ProviderUpdate(enabled=True), service)
    assert read_keys(path) == {"original": "secret-two"}
    assert b"secret-" not in service.repository.database_path.read_bytes()

    delete_provider("original", service)
    assert read_keys(path) == {}


def test_update_rejects_name_change():
    with pytest.raises(ValidationError):
        ProviderUpdate(name="renamed")


def test_recreated_provider_does_not_inherit_stale_key(service, tmp_path):
    path = tmp_path / "credentials.json"
    with service.credentials.locked():
        service.credentials.write({"providers": {"reused": "stale-key"}})
    request = SimpleNamespace(url_for=lambda *args, **kwargs: "/provider")
    create_provider(
        ProviderCreate(name="reused", base_url="https://example.com"),
        request,
        Response(),
        service,
    )
    assert read_keys(path) == {}


def test_url_escaping_and_case_sensitive_names(service):
    from fastapi import FastAPI
    from starlette.routing import NoMatchFound

    from ginus.api.routes.providers import router

    app = FastAPI()
    app.include_router(router)
    request = SimpleNamespace(url_for=app.url_path_for)
    payload = ProviderCreate(
        name="A/B ?#", base_url="https://example.com", models=[{"name": "m"}]
    )
    response = Response()
    create_provider(payload, request, response, service)
    assert response.headers["location"] == "/v1/providers/A%2FB%20%3F%23"
    assert get_provider("A/B ?#", service)["name"] == "A/B ?#"
    with pytest.raises(NotFoundError):
        get_provider("a/b ?#", service)
    with pytest.raises(NoMatchFound):
        app.url_path_for("get_provider", provider_id="old")


def test_duplicate_does_not_replace_credential(service, tmp_path):
    request = SimpleNamespace(url_for=lambda *args, **kwargs: "/provider")
    values = {
        "name": "one",
        "base_url": "https://example.com",
        "models": [{"name": "m"}],
    }
    first = create_provider(
        ProviderCreate(**values, api_key="first"), request, Response(), service
    )
    with pytest.raises(ConflictError):
        create_provider(
            ProviderCreate(**values, api_key="second"), request, Response(), service
        )
    assert read_keys(tmp_path / "credentials.json") == {first["name"]: "first"}


def test_enabling_remote_provider_requires_a_credential(service):
    request = SimpleNamespace(url_for=lambda *args, **kwargs: "/provider")
    values = {"name": "remote", "base_url": "https://example.com", "enabled": True}
    with pytest.raises(ConflictError) as error:
        create_provider(ProviderCreate(**values), request, Response(), service)
    assert error.value.code == "provider_credentials_missing"
    assert service.list() == []

    local = create_provider(
        ProviderCreate(**{**values, "name": "local", "base_url": "http://127.0.0.1:11434"}),
        request,
        Response(),
        service,
    )
    assert local["enabled"] == 1


def test_concurrent_updates_preserve_entries(tmp_path):
    store = CredentialStore(tmp_path / "credentials.json")

    def save(index):
        with store.locked():
            data = store.read()
            data["providers"][f"provider-{index}"] = str(index)
            store.write(data)

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(save, range(30)))
    with store.locked():
        assert len(store.read()["providers"]) == 30


def test_invalid_store_and_path(tmp_path, monkeypatch):
    monkeypatch.setenv("GINUS_CREDENTIALS_FILE", "relative.json")
    with pytest.raises(CredentialStoreError, match="credential_store_unavailable"):
        credentials_path()
    path = tmp_path / "credentials.json"
    path.write_text('{"providers": {"": "secret"}}')
    path.chmod(0o600)
    with (
        CredentialStore(path).locked() as store,
        pytest.raises(CredentialStoreError, match="credential_store_corrupt"),
    ):
        store.read()


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions and symlink behavior")
def test_repairs_permissions_and_rejects_symlinks(tmp_path):
    tmp_path.chmod(0o755)
    path = tmp_path / "credentials.json"
    path.write_text('{"providers": {}}')
    path.chmod(0o644)
    lock = tmp_path / "credentials.json.lock"
    lock.touch(mode=0o644)
    store = CredentialStore(path)
    with store.locked():
        data = store.read()
        data["providers"]["provider-id"] = "key"
        store.write(data)
    assert stat.S_IMODE(tmp_path.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(lock.stat().st_mode) == 0o600
    assert read_keys(path) == {"provider-id": "key"}
    path.unlink()
    target = tmp_path / "target.json"
    target.write_text('{"providers": {}}')
    target.chmod(0o600)
    path.symlink_to(target)
    with pytest.raises(CredentialStoreError), store.locked():
        store.read()
