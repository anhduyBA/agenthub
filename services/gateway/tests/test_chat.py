import importlib.util
import io
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth import RunContext
from app.main import app, create_app
from app.metering import UsageJournal

MODEL = "claude-sonnet-5-5"
PAYLOAD = {"model": MODEL, "messages": [{"role": "user", "content": "Hello"}]}
REPLY = {
    "choices": [{"message": {"role": "assistant", "content": "Hello"}}],
    "usage": {"prompt_tokens": 100, "completion_tokens": 50},
}


@pytest.fixture
def gateway(tmp_path):
    now = datetime.now(timezone.utc)
    contexts = {
        "rental-token": RunContext("run-1", "rental", frozenset({MODEL}), now + timedelta(minutes=1), "rental-1"),
        "eval-token": RunContext("eval-1", "eval", frozenset({MODEL}), now + timedelta(minutes=1)),
        "expired-token": RunContext("run-2", "rental", frozenset({MODEL}), now, "rental-2"),
    }
    tokens = {sha256(token.encode()).hexdigest(): context for token, context in contexts.items()}
    upstream_requests = []
    journal = UsageJournal(tmp_path / "usage.sqlite")

    def upstream_handler(request):
        assert request.url.path == "/v1/chat/completions"
        upstream_requests.append(request)
        messages = json.loads(request.content)["messages"]
        if messages[0]["content"] == "Missing usage":
            return httpx.Response(200, json={"choices": REPLY["choices"]})
        return httpx.Response(200, json=REPLY)

    upstream = httpx.AsyncClient(
        base_url="http://proxy.test",
        headers={"Authorization": "Bearer proxy-service-key"},
        transport=httpx.MockTransport(upstream_handler),
    )
    with TestClient(create_app(tokens=tokens, upstream=upstream, journal=journal)) as client:
        try:
            yield client, upstream_requests, journal.path
        finally:
            client.portal.call(upstream.aclose)


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_default_gateway_requires_configuration():
    with TestClient(app) as client:
        response = client.post("/v1/chat/completions", json=PAYLOAD, headers=auth("eval-local"))
    assert response.status_code == 503


@pytest.mark.parametrize(("token", "payload", "status", "code"), [
    ("expired-token", PAYLOAD, 401, "invalid_token"),
    ("eval-local", PAYLOAD, 401, "invalid_token"),
    ("rental-token", {**PAYLOAD, "model": "other-model"}, 403, "model_not_allowed"),
    ("rental-token", {**PAYLOAD, "stream": True}, 400, "stream_not_supported"),
])
def test_rejected_before_upstream(gateway, token, payload, status, code):
    client, requests, _ = gateway
    response = client.post("/v1/chat/completions", json=payload, headers=auth(token))
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert requests == []


@pytest.mark.parametrize(("sample", "token", "run_id", "run_type", "rental_id"), [
    ("invoice-extractor", "rental-token", "run-1", "rental", "rental-1"),
    ("support-reply", "eval-token", "eval-1", "eval", None),
])
def test_duy_clients_use_gateway_and_record_usage(gateway, monkeypatch, sample, token, run_id, run_type, rental_id):
    client, upstream_requests, db = gateway
    root = Path(__file__).resolve().parents[3]
    source = root / "agents" / "examples" / sample / "agent" / "llm.py"
    spec = importlib.util.spec_from_file_location("sample_llm", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("AGENTHUB_GATEWAY_URL", "http://testserver")
    monkeypatch.setenv("AGENTHUB_MODEL", MODEL)
    monkeypatch.setenv("AGENTHUB_RUN_TOKEN", token)
    monkeypatch.setenv("AGENTHUB_RUN_ID", "agent-supplied-log-id")

    def urlopen(request, **kwargs):
        response = client.request(
            request.get_method(), request.full_url, content=request.data, headers=dict(request.header_items())
        )
        assert response.status_code == 200
        assert response.json()["usage"]["total_tokens"] == 150
        assert response.headers["X-Request-ID"]
        return io.BytesIO(response.content)

    monkeypatch.setattr(module.urllib.request, "urlopen", urlopen)
    assert module.chat(PAYLOAD["messages"]) == "Hello"
    assert len(upstream_requests) == 1
    assert upstream_requests[0].headers["Authorization"] == "Bearer proxy-service-key"
    with closing(sqlite3.connect(db)) as connection:
        rows = connection.execute(
            "SELECT run_id, run_type, rental_id, prompt_tokens, completion_tokens FROM model_calls"
        ).fetchall()
    assert rows == [(run_id, run_type, rental_id, 100, 50)]


def test_missing_usage_remains_available_for_reconciliation(gateway):
    client, requests, db = gateway
    response = client.post("/v1/chat/completions", json={
        **PAYLOAD, "messages": [{"role": "user", "content": "Missing usage"}]
    }, headers=auth("rental-token"))
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "upstream_usage_missing"
    assert len(requests) == 1
    with closing(sqlite3.connect(db)) as connection:
        row = connection.execute(
            "SELECT prompt_tokens, completion_tokens FROM model_calls WHERE request_id = ?",
            (response.headers["X-Request-ID"],),
        ).fetchone()
    assert row == (None, None)
