"""
Authorization (dg-feature-tracking#8): token, audience and realm roles of the QR.
Run from the repo root:  uv run python -m pytest qr_api/tests/test_authorization.py
No network: Keycloak and the LLM are replaced by stubs.
"""
import httpx
import pytest
from fastapi.testclient import TestClient

from qr_api.main import app
from qr_api.resources import endpoints, security

URL = "/api/v1/recommend-next-queries"
BODY = {"current_query": "flights to Verona", "context": None}
AUTH = {"Authorization": "Bearer x.y.z"}


def claims(aud="query-recommender", roles=("dg_user",)) -> dict:
    """Decoded token, as returned by require_valid_token."""
    return {"sub": "u1", "aud": aud, "realm_access": {"roles": list(roles)}}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(endpoints, "generate_next_queries", lambda *a, **k: ["q1"])
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def as_token(c: dict):
    """Skips the signature check: the request carries these claims."""
    app.dependency_overrides[security.require_valid_token] = lambda: c


def check(r, status: int, code: str) -> dict:
    assert r.status_code == status, r.text
    body = r.json()
    assert body["source"] == "query-recommender" and body["code"] == code
    return body


# --- token ---------------------------------------------------------------

def test_missing_token(client):
    check(client.post(URL, json=BODY), 401, "TOKEN_MISSING")


def test_invalid_token(client, monkeypatch):
    async def keys():
        return {"keys": []}
    monkeypatch.setattr(security, "_get_jwks", keys)
    check(client.post(URL, json=BODY, headers=AUTH), 401, "TOKEN_INVALID")


def test_jwks_unavailable(client, monkeypatch):
    async def keys():
        raise httpx.ConnectError("keycloak down")
    monkeypatch.setattr(security, "_get_jwks", keys)
    check(client.post(URL, json=BODY, headers=AUTH), 503, "JWKS_UNAVAILABLE")


# --- audience ------------------------------------------------------------

def test_wrong_audience(client):
    as_token(claims(aud=["dmm"]))
    body = check(client.post(URL, json=BODY, headers=AUTH), 403, "TOKEN_AUDIENCE")
    assert body["context"]["tokenAudience"] == ["dmm"]


@pytest.mark.parametrize("aud", ["query-recommender", ["dg-app-api", "query-recommender"]])
def test_audience_string_or_list(client, aud):
    as_token(claims(aud=aud))
    assert client.post(URL, json=BODY, headers=AUTH).status_code == 200


def test_extra_allowed_audience(client, monkeypatch):
    monkeypatch.setattr(security, "OIDC_ALLOWED_AUDIENCES", ["query-recommender", "dg-app-api"])
    as_token(claims(aud="dg-app-api"))
    assert client.post(URL, json=BODY, headers=AUTH).status_code == 200


# --- roles ---------------------------------------------------------------

@pytest.mark.parametrize("roles", [(), ("offline_access",)])
def test_role_missing(client, roles):
    as_token(claims(roles=roles))
    body = check(client.post(URL, json=BODY, headers=AUTH), 403, "ROLE_MISSING")
    assert "dg_user" in body["context"]["allowedRoles"]


def test_no_realm_access(client):
    as_token({"sub": "u1", "aud": "query-recommender"})
    check(client.post(URL, json=BODY, headers=AUTH), 403, "ROLE_MISSING")


@pytest.mark.parametrize("role", ["dg_user", "dg_admin", "dg_system"])
def test_allowed_roles(client, role):
    as_token(claims(roles=(role, "offline_access")))
    r = client.post(URL, json=BODY, headers=AUTH)
    assert r.status_code == 200 and r.json() == {"next_queries": ["q1"]}


def test_authtest_checks_roles(client):
    as_token(claims(roles=()))
    check(client.post("/api/v1/authtest", json={"query": "x", "k": 1}, headers=AUTH), 403, "ROLE_MISSING")
