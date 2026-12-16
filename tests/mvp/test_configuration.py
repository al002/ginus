import json
import os
import stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ginus import configuration, paths
from ginus.api.app import create_app
from ginus.configuration import (
    ConfigStore,
    ConfigStoreError,
    config_path,
    default_workspace_root,
)
from ginus.credentials import credentials_path


@pytest.mark.parametrize("platform", ["linux", "darwin", "win32"])
def test_default_config_path_and_workspace_root(monkeypatch, tmp_path, platform):
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(paths, "sys", SimpleNamespace(platform=platform))
    monkeypatch.delenv("GINUS_CONFIG_FILE", raising=False)
    monkeypatch.delenv("GINUS_CREDENTIALS_FILE", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    parent = {
        "linux": tmp_path / "config",
        "darwin": home / ".config",
        "win32": tmp_path / "roaming",
    }[platform]
    assert config_path() == parent / "ginus" / "config.json"
    assert credentials_path() == parent / "ginus" / "credentials.json"
    store = ConfigStore(config_path())
    assert store.get_workspace_root() == home / "Ginus"
    assert not store.path.exists()
    store.path.write_text("{}", encoding="utf-8")
    assert store.get_workspace_root() == home / "Ginus"


@pytest.mark.parametrize("xdg", ["", "relative/config"])
def test_invalid_xdg_uses_home(monkeypatch, tmp_path, xdg):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(paths, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.delenv("GINUS_CONFIG_FILE", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", xdg)
    assert config_path() == tmp_path / ".config" / "ginus" / "config.json"


def test_config_path_override(monkeypatch, tmp_path):
    monkeypatch.setenv("GINUS_CONFIG_FILE", str(tmp_path / "isolated.json"))
    assert config_path() == tmp_path / "isolated.json"
    monkeypatch.setenv("GINUS_CONFIG_FILE", "relative.json")
    with pytest.raises(ConfigStoreError, match="config_store_unavailable"):
        config_path()


def test_config_store_writes_workspace_root_atomically(tmp_path):
    path = tmp_path / "ginus" / "config.json"
    store = ConfigStore(path)
    selected = tmp_path / "workspaces"
    assert store.set_workspace_root(str(selected)) == selected.resolve()
    assert json.loads(path.read_text()) == {"workspace_root": str(selected.resolve())}
    assert selected.is_dir()


def test_config_store_rejects_relative_and_corrupt_values(tmp_path):
    store = ConfigStore(tmp_path / "config.json")
    with pytest.raises(ConfigStoreError):
        store.set_workspace_root("relative/workspace")
    store.path.write_text('{"workspace_root": "relative"}')
    with pytest.raises(ConfigStoreError, match="config_store_corrupt"):
        store.get_workspace_root()


@pytest.fixture
def config_environment(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    original_expanduser = os.path.expanduser

    def expanduser(path):
        path = os.fspath(path)
        separators = ("~/", "~\\") if os.name == "nt" else ("~/",)
        if path == "~" or path.startswith(separators):
            return str(home) + path[1:]
        return original_expanduser(path)

    # Path.expanduser() reads the OS home independently of Path.home().
    monkeypatch.setattr(os.path, "expanduser", expanduser)
    monkeypatch.setenv("GINUS_API_TOKEN", "test-sidecar-token")
    config = tmp_path / "config.json"
    monkeypatch.setenv("GINUS_CONFIG_FILE", str(config))


def make_client(tmp_path):
    app = create_app(tmp_path / "app-data", 18766)
    return TestClient(
        app,
        base_url="http://127.0.0.1:18766",
        headers={
            "Origin": "http://127.0.0.1:1420",
            "Authorization": "Bearer test-sidecar-token",
        },
    )


@pytest.fixture
def config_client(config_environment, tmp_path):
    with make_client(tmp_path) as client:
        yield client


def test_config_api(config_environment, tmp_path):
    with make_client(tmp_path) as client:
        response = client.get("/v1/config")
        assert response.status_code == 200
        assert response.json() == {"workspace_root": str(default_workspace_root())}

        workspace = tmp_path / "configured"
        response = client.patch("/v1/config", json={"workspace_root": str(workspace)})
        assert response.status_code == 200
        assert response.json() == {"workspace_root": str(workspace.resolve())}
        assert client.get("/v1/config").json() == response.json()
        config = tmp_path / "config.json"
        assert json.loads(config.read_text()) == response.json()
        assert not (tmp_path / "app-data" / "config.json").exists()
    with make_client(tmp_path) as restarted:
        assert restarted.get("/v1/config").json() == response.json()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"workspace_root": None},
        {"workspace_root": ""},
        {"workspace_root": "relative"},
        {"workspace_root": "/bad\0path"},
        {"workspace_root": 1},
        {"workspace_root": "/tmp", "unknown": True},
    ],
)
def test_config_api_invalid_input(config_client, tmp_path, payload):
    assert config_client.patch("/v1/config", json=payload).status_code == 422
    assert not (tmp_path / "config.json").exists()


def test_workspace_file_rejected(config_client, tmp_path):
    file = tmp_path / "file"
    file.touch()
    for path in (file, file / "child"):
        response = config_client.patch("/v1/config", json={"workspace_root": str(path)})
        assert response.status_code == 422
        assert response.json() == {"detail": "workspace_root_not_directory"}
    assert not (tmp_path / "config.json").exists()


def test_expands_home_and_reloads_manual_config(config_client, tmp_path):
    response = config_client.patch("/v1/config", json={"workspace_root": "~/任务 空间"})
    assert response.json() == {"workspace_root": str(tmp_path / "home" / "任务 空间")}
    path = tmp_path / "config.json"
    other = tmp_path / "other"
    path.write_text(json.dumps({"workspace_root": str(other), "future_setting": True}))
    assert config_client.get("/v1/config").json() == {"workspace_root": str(other)}
    config_client.patch("/v1/config", json={"workspace_root": str(other)})
    assert json.loads(path.read_text())["future_setting"] is True


def test_config_authentication(config_client):
    for method in ("get", "patch"):
        response = getattr(config_client, method)(
            "/v1/config", headers={"Authorization": "Bearer wrong"}
        )
        assert response.status_code == 401
        response = getattr(config_client, method)(
            "/v1/config", headers={"Origin": "https://untrusted.example"}
        )
        assert response.status_code == 403
        response = getattr(config_client, method)(
            "/v1/config", headers={"Host": "untrusted.example"}
        )
        assert response.status_code == 403


def test_corrupt_file_is_reported_without_overwrite(config_client, tmp_path):
    path = tmp_path / "config.json"
    path.write_text("broken json")
    response = config_client.get("/v1/config")
    assert response.status_code == 503
    assert response.json() == {"detail": "config_store_corrupt"}
    response = config_client.patch(
        "/v1/config", json={"workspace_root": str(tmp_path / "new")}
    )
    assert response.status_code == 503
    assert path.read_text() == "broken json"
    assert not (tmp_path / "new").exists()


def test_failed_replace_keeps_previous_config(tmp_path, monkeypatch):
    store = ConfigStore(tmp_path / "config.json")
    store.set_workspace_root(str(tmp_path / "first"))
    previous = store.path.read_bytes()

    def fail_replace(*args):
        raise OSError("disk failure")

    monkeypatch.setattr(configuration.os, "replace", fail_replace)
    with pytest.raises(ConfigStoreError, match="config_store_unavailable"):
        store.set_workspace_root(str(tmp_path / "second"))
    assert store.path.read_bytes() == previous
    assert not list(tmp_path.glob(".config-*"))


def test_concurrent_config_updates(tmp_path):
    store = ConfigStore(tmp_path / "config.json")
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(
            pool.map(
                lambda i: store.set_workspace_root(str(tmp_path / f"root-{i}")),
                range(12),
            )
        )
    assert store.get_workspace_root().is_dir()
    assert len(list(tmp_path.glob("root-*"))) == 12


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_existing_workspace_permissions_preserved(tmp_path):
    directory = tmp_path / "shared"
    directory.mkdir(mode=0o755)
    ConfigStore(tmp_path / "config.json").set_workspace_root(str(directory))
    assert stat.S_IMODE(directory.stat().st_mode) == 0o755
    config_dir = tmp_path / "config-dir"
    config_dir.mkdir(mode=0o755)
    config = config_dir / "config.json"
    config.write_text("{}", encoding="utf-8")
    config.chmod(0o644)
    ConfigStore(config).get_workspace_root()
    assert stat.S_IMODE(config.stat().st_mode) == 0o644
    assert stat.S_IMODE(config_dir.stat().st_mode) == 0o755
