"""
Correlation id (datagems-eosc/query-recommender#9): read from x-tracking-correlation
(X-Correlation-ID as a fallback), returned in the errors, written in the logs and sent
on to the User Profiler. No network: the User Profiler and the LLM are replaced by fakes.
Run from the repo root:  uv run python -m pytest qr_api/tests/test_correlation.py
"""
import json
import logging
import uuid

import pytest
import requests
from fastapi.testclient import TestClient

from qr_api.main import app
from qr_api.resources import security, user_tools

URL = "/api/v1/recommend-next-queries"
BODY = {"current_query": "flights to Verona"}
NEW, OLD = "x-tracking-correlation", "X-Correlation-ID"


class FakeResponse:
    def __init__(self, status: int, body: dict):
        self.status_code, self._body, self.text = status, body, json.dumps(body)

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(str(self.status_code))


@pytest.fixture
def calls(monkeypatch):
    '''
    Fake User Profiler (profile with one keyword, 202 to notifications) and LLM.
    Returns (seen, state): seen lists the (method, url, correlation header) of the calls
    to the User Profiler; set state["llm_ok"] = False to make the LLM fail.
    '''
    seen = []
    state = {"llm_ok": True}

    def fake_get(url, headers=None, **kwargs):
        if url.startswith(user_tools.USER_PROFILER_API_URL):
            seen.append(("GET", url, (headers or {}).get(NEW)))
            return FakeResponse(200, {"keywords": ["Verona"]})
        raise requests.exceptions.ConnectionError("no LLM model list in tests")

    def fake_post(url=None, headers=None, **kwargs):
        if url and url.startswith(user_tools.USER_PROFILER_API_URL):
            seen.append(("POST", url, (headers or {}).get(NEW)))
            return FakeResponse(202, {"status": "accepted"})
        if not state["llm_ok"]:
            raise requests.exceptions.ConnectionError("LLM down")
        content = json.dumps({"queries": ["Verona opera", "Verona hotels"]})
        return FakeResponse(200, {"choices": [{"message": {"content": content}}]})

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(requests, "post", fake_post)
    return seen, state


@pytest.fixture
def client():
    app.dependency_overrides[security.oauth2_scheme] = lambda: "token"
    app.dependency_overrides[security.require_app_scope] = lambda: {"sub": "u1"}
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def cid_of(r) -> str:
    '''The id of an error response: the same in the body and in both headers'''
    cid = r.json()["correlationId"]
    assert r.headers[NEW] == cid and r.headers[OLD] == cid
    return cid


def test_new_header_in_error_body_and_headers(client):
    assert cid_of(client.get("/api/v1/nope", headers={NEW: "gw-123"})) == "gw-123"


def test_missing_or_empty_header_gets_new_id(client):
    ids = [cid_of(client.get("/api/v1/nope")), cid_of(client.get("/api/v1/nope", headers={NEW: " ", OLD: ""}))]
    for cid in ids:
        uuid.UUID(cid)
    assert ids[0] != ids[1]


def test_legacy_header_is_kept(client):
    assert cid_of(client.get("/api/v1/nope", headers={OLD: "legacy-1"})) == "legacy-1"


def test_new_header_wins_over_legacy(client):
    assert cid_of(client.get("/api/v1/nope", headers={NEW: "gw-1", OLD: "legacy-1"})) == "gw-1"


def test_id_sent_to_user_profiler_and_in_logs(client, calls, caplog):
    seen, _ = calls
    caplog.set_level(logging.INFO)
    r = client.post(URL, json=BODY, headers={NEW: "gw-reco"})
    assert r.status_code == 200, r.text
    assert r.headers[NEW] == "gw-reco"
    # both calls to the User Profiler (notification, then profile) carry the id
    assert [(m, h) for m, _, h in seen] == [("POST", "gw-reco"), ("GET", "gw-reco")]
    own = [rec for rec in caplog.records if rec.name.startswith("qr_api")]
    assert own and all(rec.cid == "gw-reco" for rec in own)
    assert any("Recommendation request" in rec.getMessage() for rec in own)


def test_without_header_the_same_new_id_everywhere(client, calls, caplog):
    '''No header: one new id, the same in the error, in the logs and in the calls to the User Profiler'''
    seen, state = calls
    state["llm_ok"] = False
    caplog.set_level(logging.INFO)
    r = client.post(URL, json=BODY)
    assert r.status_code == 502
    cid = cid_of(r)
    uuid.UUID(cid)
    assert {h for _, _, h in seen} == {cid}
    own = [rec for rec in caplog.records if rec.name.startswith("qr_api")]
    assert own and {rec.cid for rec in own} == {cid}


def test_id_in_unhandled_error(client, monkeypatch, caplog):
    from qr_api.resources import endpoints
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(endpoints, "generate_next_queries", boom)
    monkeypatch.setattr(endpoints, "notify_query", lambda *a, **k: None)
    r = client.post(URL, json=BODY, headers={NEW: "gw-500"})
    assert r.status_code == 500 and cid_of(r) == "gw-500"
    assert any(rec.cid == "gw-500" and rec.levelno == logging.ERROR for rec in caplog.records)


def test_no_id_outside_a_request():
    assert logging.getLogger("qr_api.test").makeRecord("x", logging.INFO, "f", 1, "m", (), None).cid == "-"
