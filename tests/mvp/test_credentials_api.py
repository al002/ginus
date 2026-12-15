import json

from fastapi.testclient import TestClient

from ginus.api.app import create_app


def test_patch_integration_credentials_preserves_provider_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("GINUS_API_TOKEN", "test-token")
    credential_path = tmp_path / "credentials.json"
    credential_path.write_text(
        json.dumps(
            {"providers": {"openai": "provider-key"}, "web_search": {"tavily": "old"}}
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("GINUS_CREDENTIALS_FILE", str(credential_path))
    app = create_app(tmp_path, 18765)

    with TestClient(app, base_url="http://127.0.0.1:18765") as client:
        response = client.patch(
            "/v1/credentials",
            headers={
                "Authorization": "Bearer test-token",
                "Origin": "http://127.0.0.1:1420",
            },
            json={"web_search": {"tavily": "new-key"}},
        )

    assert response.status_code == 200
    assert response.json() == {"updated": ["web_search.tavily"]}
    assert json.loads(credential_path.read_text(encoding="utf-8")) == {
        "providers": {"openai": "provider-key"},
        "web_search": {"tavily": "new-key"},
    }


def test_patch_empty_tavily_key_resets_and_omitted_fields_are_unchanged(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("GINUS_API_TOKEN", "test-token")
    credential_path = tmp_path / "credentials.json"
    credential_path.write_text(
        json.dumps(
            {"providers": {"openai": "provider-key"}, "web_search": {"tavily": "old"}}
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("GINUS_CREDENTIALS_FILE", str(credential_path))
    app = create_app(tmp_path, 18765)

    with TestClient(app, base_url="http://127.0.0.1:18765") as client:
        response = client.patch(
            "/v1/credentials",
            headers={
                "Authorization": "Bearer test-token",
                "Origin": "http://127.0.0.1:1420",
            },
            json={"web_search": {"tavily": ""}},
        )

    assert response.status_code == 200
    assert json.loads(credential_path.read_text(encoding="utf-8"))["providers"] == {
        "openai": "provider-key"
    }
    assert json.loads(credential_path.read_text(encoding="utf-8"))["web_search"] == {
        "tavily": ""
    }


def test_patch_without_supported_fields_does_not_rewrite_credentials(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("GINUS_API_TOKEN", "test-token")
    credential_path = tmp_path / "credentials.json"
    credential_path.write_text(
        json.dumps({"providers": {"openai": "key"}}), encoding="utf-8"
    )
    monkeypatch.setenv("GINUS_CREDENTIALS_FILE", str(credential_path))
    app = create_app(tmp_path, 18765)

    with TestClient(app, base_url="http://127.0.0.1:18765") as client:
        response = client.patch(
            "/v1/credentials",
            headers={
                "Authorization": "Bearer test-token",
                "Origin": "http://127.0.0.1:1420",
            },
            json={},
        )

    assert response.status_code == 200
    assert response.json() == {"updated": []}
    assert json.loads(credential_path.read_text(encoding="utf-8")) == {
        "providers": {"openai": "key"}
    }
