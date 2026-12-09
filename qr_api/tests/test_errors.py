"""
Common error format (dg-feature-tracking#9) for the Query Recommender
"""
import pytest
from fastapi.testclient import TestClient

from qr_api.main import app
from qr_api.resources import endpoints, security

FIELDS = {"source", "code", "visibility", "message", "context", "correlationId", "causes", "detail"}
BODY = {"current_query": "flights to Verona", "context": {"user_id": "u1"}}
URL = "/api/v1/recommend-next-queries"


@pytest.fixture
def client():
    """Client with the token check skipped: any request is authorized."""
    app.dependency_overrides[security.oauth2_scheme] = lambda: "token"
    app.dependency_overrides[security.require_app_scope] = lambda: {"sub": "u1"}
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def check(r, status: int, code: str, visibility: str = None) -> dict:
    """Checks status, common format, source, code and the correlation id header."""
    assert r.status_code == status, r.text
    body = r.json()
    assert FIELDS <= body.keys()
    assert body["source"] == "query-recommender" and body["code"] == code
    assert r.headers["X-Correlation-ID"] == body["correlationId"]
    if visibility:
        assert body["visibility"] == visibility
    return body


def test_validation_error(client):
    body = check(client.post(URL, json={}), 422, "VALIDATION_ERROR", "user")
    assert body["context"]["errors"][0]["field"] == "body.current_query"
    assert body["detail"][0]["loc"] == ["body", "current_query"]  # legacy FastAPI shape kept


def test_invalid_context(client):
    check(client.post(URL, json={**BODY, "context": "user1"}), 422, "INVALID_CONTEXT", "user")


def test_llm_failed(client, monkeypatch):
    monkeypatch.setattr(endpoints, "generate_next_queries", lambda *a, **k: None)
    check(client.post(URL, json=BODY), 502, "LLM_FAILED", "system")


def test_unexpected_exception(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("secret stack detail")
    monkeypatch.setattr(endpoints, "generate_next_queries", boom)
    body = check(client.post(URL, json=BODY), 500, "INTERNAL_ERROR", "system")
    assert "secret" not in body["message"]


def test_unknown_route(client):
    check(client.get("/api/v1/nope"), 404, "HTTP_404")


def test_correlation_id_echoed(client):
    r = client.get("/api/v1/nope", headers={"X-Correlation-ID": "abc-123"})
    assert check(r, 404, "HTTP_404")["correlationId"] == "abc-123"


def test_success_is_unchanged(client, monkeypatch):
    monkeypatch.setattr(endpoints, "generate_next_queries", lambda *a, **k: ["q1", "q2"])
    r = client.post(URL, json=BODY)
    assert r.status_code == 200 and r.json() == {"next_queries": ["q1", "q2"]}