"""The shared-password login used by internet-facing deployments."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

import auth
from main import app

PASSWORD = "correct horse battery staple"


@pytest.fixture()
def client(workspace, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", PASSWORD)
    auth._failures.clear()
    return TestClient(app)


def sign_in(client) -> str:
    return client.post("/api/auth/login", json={"password": PASSWORD}).json()["token"]


def test_open_without_a_password(workspace, monkeypatch):
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    client = TestClient(app)
    assert client.get("/api/auth/status").json() == {"required": False, "authenticated": True}
    assert client.get("/api/pipeline/analyses").status_code == 200


def test_every_route_but_the_public_ones_needs_a_token(client):
    for path in app.openapi()["paths"]:
        if path in auth.PUBLIC_PATHS:
            continue
        concrete = path.replace("{", "").replace("}", "")
        for method in app.openapi()["paths"][path]:
            assert client.request(method.upper(), concrete).status_code == 401, (method, path)
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 401
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/auth/status").json() == {"required": True, "authenticated": False}


def test_token_works_in_the_header_and_on_get_links(client):
    token = sign_in(client)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/pipeline/analyses", headers=headers).status_code == 200
    assert client.get(f"/api/pipeline/analyses?access_token={token}").status_code == 200
    assert client.get("/api/auth/status", headers=headers).json()["authenticated"] is True
    # A link may read, never change: the query token is ignored for other methods.
    assert client.delete(f"/api/pipeline/analyses/nope?access_token={token}").status_code == 401
    assert client.delete("/api/pipeline/analyses/nope", headers=headers).status_code != 401


def test_wrong_forged_expired_and_rotated_tokens_are_refused(client, monkeypatch):
    assert client.post("/api/auth/login", json={"password": "guess"}).status_code == 401
    token = sign_in(client)
    expires, signature = token.split(".")
    expired = auth.create_token(now=time.time() - auth.TOKEN_TTL_SECONDS - 5)
    for bad in ("", "x", f"{int(expires) + 999}.{signature}", f"{expires}.{'0' * 64}", expired, "².x"):
        assert not auth.valid_token(bad)
    monkeypatch.setenv("APP_PASSWORD", "a new password")
    assert not auth.valid_token(token)


def test_preflight_passes_and_refusals_carry_cors_headers(client):
    origin = {"Origin": "https://example.vercel.app"}
    preflight = client.options("/api/pipeline/analyses", headers={
        **origin, "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "authorization"})
    assert preflight.status_code == 200
    refused = client.get("/api/pipeline/analyses", headers=origin)
    assert refused.status_code == 401 and "access-control-allow-origin" in refused.headers


def test_repeated_wrong_passwords_are_throttled(client, monkeypatch):
    monkeypatch.setattr(auth.time, "sleep", lambda s: None)
    for _ in range(auth.MAX_FAILURES):
        assert client.post("/api/auth/login", json={"password": "guess"}).status_code == 401
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 429


def test_a_public_deployment_refuses_to_start_without_a_password(monkeypatch):
    monkeypatch.setenv("REQUIRE_AUTH", "1")
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    with pytest.raises(RuntimeError):
        auth.check_configuration()
    monkeypatch.setenv("APP_PASSWORD", PASSWORD)
    auth.check_configuration()
