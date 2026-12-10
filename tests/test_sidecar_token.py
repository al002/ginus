import asyncio

import httpx
import pytest

from ginus.api.app import PUBLIC_PATHS, create_app


TOKEN = "test-sidecar-token"
ORIGIN = "http://127.0.0.1:1420"


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("GINUS_API_TOKEN", TOKEN)
    app = create_app(tmp_path, 8765)

    @app.get("/v1/private")
    async def private():
        return {"ok": True}

    return app


def request(app, method, path, headers=None):
    async def send():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8765",
            headers={"Origin": ORIGIN},
        ) as client:
            return await client.request(method, path, headers=headers)

    return asyncio.run(send())


@pytest.mark.parametrize("token", [None, ""])
def test_requires_environment_token(monkeypatch, tmp_path, token):
    if token is None:
        monkeypatch.delenv("GINUS_API_TOKEN", raising=False)
    else:
        monkeypatch.setenv("GINUS_API_TOKEN", token)
    with pytest.raises(RuntimeError, match="GINUS_API_TOKEN is required"):
        create_app(tmp_path, 8765)


def test_health_is_public(app):
    response = request(app, "GET", "/v1/health")
    assert response.status_code == 200
    assert response.json()["protocol_version"] == 1


@pytest.mark.parametrize(
    "authorization",
    [b"", b"Bearer wrong", b"Basic test-sidecar-token", "Bearer 非法".encode()],
)
def test_rejects_invalid_token(app, authorization):
    response = request(
        app, "GET", "/v1/private", headers={b"Authorization": authorization}
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "invalid_sidecar_token"}
    assert response.headers["access-control-allow-origin"] == ORIGIN


def test_accepts_bearer_token(app):
    response = request(
        app, "GET", "/v1/private", headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_public_paths_can_be_extended_and_match_exactly(app, monkeypatch):
    monkeypatch.setattr("ginus.api.app.PUBLIC_PATHS", [*PUBLIC_PATHS, "/v1/private"])
    assert request(app, "GET", "/v1/private").status_code == 200
    assert request(app, "GET", "/v1/private/child").status_code == 401
    assert request(app, "GET", "/v1/health/child").status_code == 401


def test_cors_preflight_without_token(app):
    response = request(
        app,
        "OPTIONS",
        "/v1/private",
        headers={
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )
    assert response.status_code == 200
    assert "authorization" in response.headers["access-control-allow-headers"].lower()


@pytest.mark.parametrize(
    "headers",
    [{"Host": "localhost:8765"}, {"Origin": "https://example.com"}],
)
def test_public_health_still_checks_host_and_origin(app, headers):
    assert request(app, "GET", "/v1/health", headers=headers).status_code == 403
