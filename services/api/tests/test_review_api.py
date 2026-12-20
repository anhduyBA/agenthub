from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from agenthub_review import load_manifest
from services.api.app.main import app
from services.api.app.modules.review.routes import Principal, current_principal
from services.api.app.modules.review.store import (
    Decision,
    MemoryStore,
    ReviewError,
    Version,
)

QUEUE = "/v1/admin/versions"
CATALOG = "/v1/agents"
BODY = {"decision": "approved", "reason": "Checked terms and price"}


@pytest.fixture
def setup():
    manifest, digest = load_manifest(
        Path(__file__).resolve().parents[3] / "docs/manifest.example.yaml"
    )
    version = Version(uuid4(), uuid4(), "Duy", digest, manifest)
    previous = app.state.review_store
    app.state.review_store = MemoryStore([version])
    with TestClient(app) as client:
        yield client, version, f"{QUEUE}/{version.version_id}/review"
    app.dependency_overrides.clear()
    app.state.review_store = previous


def login(role):
    actor = Principal(uuid4(), role)
    app.dependency_overrides[current_principal] = lambda: actor
    return actor


def headers():
    return {"Idempotency-Key": str(uuid4())}


@pytest.mark.parametrize(
    "role,status", [(None, 401), ("developer", 403), ("end_user", 403)]
)
def test_access(setup, role, status):
    client, row, url = setup
    if role:
        login(role)
    assert client.get(QUEUE).status_code == status
    response = client.post(url, headers={**headers(), "X-Role": "admin"}, json=BODY)
    assert response.status_code == status
    assert response.json()["code"] == ("unauthorized" if status == 401 else "forbidden")
    assert client.get(CATALOG).json() == []
    assert client.get(f"{CATALOG}/{row.agent_id}").status_code == 404


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_decision_and_visibility(setup, decision):
    client, row, url = setup
    actor = login("admin")
    assert client.get(QUEUE).json()[0]["digest"] == row.digest
    body = {**BODY, "decision": decision}
    key = headers()
    result = client.post(url, headers=key, json=body)
    assert result.status_code == 200
    assert result.json()["reviewer_id"] == str(actor.user_id)
    assert result.json()["reason"] == body["reason"]
    assert client.post(url, headers=key, json=body).json() == result.json()
    assert (
        client.post(url, headers=key, json={**body, "reason": "Changed"}).json()["code"]
        == "idempotency_conflict"
    )
    assert client.post(url, headers=headers(), json=body).status_code == 409
    assert client.get(QUEUE).json() == []
    detail = client.get(f"{CATALOG}/{row.agent_id}")
    if decision == "approved":
        assert detail.json()["price"]["amountMinor"] == 500
        assert detail.json()["version_id"] == str(row.version_id)
        assert client.get(CATALOG).json() == [detail.json()]
    else:
        assert client.get(CATALOG).json() == []
        assert detail.status_code == 404


def test_bad_input_and_missing_version(setup):
    client, _, url = setup
    login("admin")
    for reason in ["", "   ", "x" * 501, None]:
        result = client.post(url, headers=headers(), json={**BODY, "reason": reason})
        assert result.status_code == 422 and result.json()["code"] == "invalid_request"
    assert client.post(url, json=BODY).status_code == 422
    assert (
        client.post(
            f"{QUEUE}/{uuid4()}/review", headers=headers(), json=BODY
        ).status_code
        == 404
    )


def test_racing_reviewers(setup):
    _, row, _ = setup

    def decide(value):
        try:
            app.state.review_store.decide(
                uuid4(),
                row.version_id,
                uuid4(),
                Decision(decision=value, reason="checked"),
            )
            return 200
        except ReviewError as exc:
            return exc.status

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(decide, ["approved", "rejected"])) == [200, 409]
