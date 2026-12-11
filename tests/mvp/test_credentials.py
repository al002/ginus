import json
import os
import sqlite3
import stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Response

from ginus.api.routes.providers import (
    create_provider,
    delete_provider,
    get_provider,
    update_provider,
)
from ginus.api.schemas import ProviderCreate, ProviderUpdate
from ginus.persistence.app_db.providers import ProviderRepository
from ginus.providers.credentials import (
    CredentialStore,
    CredentialStoreError,
    credentials_path,
)


@pytest.fixture
def repository(tmp_path, monkeypatch):
    monkeypatch.setenv("GINUS_CREDENTIALS_FILE", str(tmp_path / "credentials.json"))
    database = tmp_path / "app.sqlite3"
    ddl = Path("ginus/persistence/app_db/001_initial.sql").read_text()
    with sqlite3.connect(database) as connection:
        connection.executescript(ddl)
    return ProviderRepository(database)


def test_create_update_rename_delete(repository, tmp_path):
    request = SimpleNamespace(url_for=lambda *args, **kwargs: "/provider")
    response = Response()
    payload = ProviderCreate(
        name="original",
        base_url="https://example.com",
        models=[{"name": "m"}],
        api_key="secret-one",
    )
    provider = create_provider(payload, response, request, repository)
    assert provider["enabled"] == 1
    assert (
        get_provider("original", repository)["provider_id"] == provider["provider_id"]
    )
    path = tmp_path / "credentials.json"
    assert json.loads(path.read_text())["providers"] == {"original": "secret-one"}
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.with_name(path.name + ".lock").stat().st_mode) == 0o600
    update_provider("original", ProviderUpdate(api_key="secret-two"), repository)
    assert json.loads(path.read_text())["providers"] == {"original": "secret-two"}
    update_provider(
        "original", ProviderUpdate(name="new", api_key="secret-three"), repository
    )
    assert json.loads(path.read_text())["providers"] == {"new": "secret-three"}
    assert b"secret-" not in repository.database_path.read_bytes()
    delete_provider("new", repository)
    assert json.loads(path.read_text())["providers"] == {}


def test_url_escaping_and_case_sensitive_names(repository):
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
    create_provider(payload, response, request, repository)
    assert response.headers["location"] == "/v1/providers/A%2FB%20%3F%23"
    assert get_provider("A/B ?#", repository)["name"] == "A/B ?#"
    with pytest.raises(HTTPException) as error:
        get_provider("a/b ?#", repository)
    assert error.value.status_code == 404
    with pytest.raises(NoMatchFound):
        app.url_path_for("get_provider", provider_id="old")


def test_duplicate_does_not_replace_credential(repository, tmp_path):
    request = SimpleNamespace(url_for=lambda *args, **kwargs: "/provider")
    values = {
        "name": "one",
        "base_url": "https://example.com",
        "models": [{"name": "m"}],
    }
    create_provider(
        ProviderCreate(**values, api_key="first"), Response(), request, repository
    )
    with pytest.raises(HTTPException) as error:
        create_provider(
            ProviderCreate(**values, api_key="second"), Response(), request, repository
        )
    assert error.value.status_code == 409
    assert json.loads((tmp_path / "credentials.json").read_text())["providers"] == {
        "one": "first"
    }


def test_concurrent_updates_preserve_entries(tmp_path):
    store = CredentialStore(tmp_path / "credentials.json")

    def save(index):
        with store.locked():
            data = store.read()
            data["providers"][str(index)] = str(index)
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
    path.write_text('{"providers": {" bad ": "secret"}}')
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
        data["providers"]["test"] = "key"
        store.write(data)
    assert stat.S_IMODE(tmp_path.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(lock.stat().st_mode) == 0o600
    assert json.loads(path.read_text())["providers"] == {"test": "key"}
    path.unlink()
    target = tmp_path / "target.json"
    target.write_text('{"providers": {}}')
    target.chmod(0o600)
    path.symlink_to(target)
    with pytest.raises(CredentialStoreError), store.locked():
        store.read()
