"""Listing: developer đăng ký slug và nộp manifest; version mới luôn chờ duyệt."""

from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from agenthub_review import load_manifest
from app.db import get_db
from app.main import app
from app.modules.identity.models import User
from app.modules.identity.tokens import issue_token
from app.modules.registry import routes as registry_routes
from app.modules.registry.models import Agent, AgentVersion
from app.modules.registry.versions import approved_version
from scripts.e2e.scenario1 import SPEC, validator

AGENT = validator(SPEC.as_uri() + "#/components/schemas/Agent")
VERSION = validator(SPEC.as_uri() + "#/components/schemas/Version")
EXAMPLE = Path(__file__).resolve().parents[3] / "docs/manifest.example.yaml"
MANIFEST, DIGEST = load_manifest(EXAMPLE)
SLUG = MANIFEST["metadata"]["slug"]


@pytest.fixture
def users(session) -> dict[str, User]:
    users = {
        name: User(
            email=f"{name}@test.local",
            password_hash="unused",
            role=role,
            display_name=name.title(),
        )
        for name, role in [
            ("dev", "developer"),
            ("rival", "developer"),
            ("alice", "end_user"),
            ("admin", "admin"),
        ]
    }
    session.add_all(users.values())
    session.flush()
    return users


@pytest.fixture
def client(session):
    app.dependency_overrides[get_db] = lambda: session
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def dev(session, users) -> dict[str, str]:
    return bearer(session, users["dev"])


@pytest.fixture
def agent_id(client, dev) -> str:
    return register(client, dev).json()["agent_id"]


def bearer(session, user) -> dict[str, str]:
    token = issue_token(session, user)
    session.flush()
    return {"Authorization": f"Bearer {token}"}


def register(client, headers, slug=SLUG, key=None):
    return client.post(
        "/v1/agents",
        headers={**headers, "Idempotency-Key": key or str(uuid4())},
        json={"slug": slug},
    )


def submit(client, headers, agent_id, manifest=MANIFEST, key=None):
    return client.post(
        f"/v1/agents/{agent_id}/versions",
        headers={**headers, "Idempotency-Key": key or str(uuid4())},
        json=manifest,
    )


def changed(**metadata) -> dict:
    manifest = deepcopy(MANIFEST)
    manifest["metadata"].update(metadata)
    return manifest


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


# --- POST /v1/agents ---


def test_developer_registers_a_slug(client, session, users, dev):
    response = register(client, dev)

    assert response.status_code == 201
    AGENT.validate(response.json())
    assert response.json()["slug"] == SLUG
    assert response.json()["author"] == "Dev"
    agent = session.get(Agent, response.json()["agent_id"])
    assert agent.developer_user_id == users["dev"].id


def test_register_replay_and_key_reuse(client, session, dev):
    key = str(uuid4())
    first = register(client, dev, key=key)
    replay = register(client, dev, key=key)
    reused = register(client, dev, slug="other-agent", key=key)

    assert first.status_code == replay.status_code == 201
    assert replay.json() == first.json()
    assert reused.status_code == 409
    assert reused.json()["code"] == "idempotency_conflict"
    assert count(session, Agent) == 1


def test_slug_belongs_to_the_first_developer(client, session, users, dev):
    register(client, dev)
    for headers in (dev, bearer(session, users["rival"])):
        response = register(client, headers)
        assert response.status_code == 409
        assert response.json()["code"] == "conflict"
    assert count(session, Agent) == 1


def test_racing_register_returns_the_winner(client, dev, monkeypatch):
    key = str(uuid4())
    first = register(client, dev, key=key).json()
    lookup = registry_routes._agent_by_key
    calls = []

    def racing_lookup(*args):
        calls.append(args)
        return None if len(calls) == 1 else lookup(*args)

    monkeypatch.setattr(registry_routes, "_agent_by_key", racing_lookup)
    response = register(client, dev, key=key)

    assert len(calls) == 2
    assert response.status_code == 201
    assert response.json() == first


@pytest.mark.parametrize("name", ["alice", "admin"])
def test_only_developers_register(client, session, users, name):
    response = register(client, bearer(session, users[name]))

    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


@pytest.mark.parametrize(
    "body",
    [{"slug": "Bad_Slug"}, {"slug": "a" * 41}, {"slug": SLUG, "owner": "x"}, {}],
    ids=["pattern", "too-long", "extra", "missing"],
)
def test_invalid_register_requests(client, session, dev, body):
    response = client.post(
        "/v1/agents", headers={**dev, "Idempotency-Key": str(uuid4())}, json=body
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"
    assert count(session, Agent) == 0


def test_listing_needs_a_session_and_a_key(client, dev):
    assert register(client, {}).status_code == 401
    response = client.post("/v1/agents", headers=dev, json={"slug": SLUG})
    assert response.status_code == 422


# --- POST /v1/agents/{id}/versions ---


def test_developer_submits_a_pending_version(client, session, dev, agent_id):
    response = submit(client, dev, agent_id)

    assert response.status_code == 201
    body = response.json()
    VERSION.validate(body)
    assert body["status"] == "pending"
    assert body["digest"] == DIGEST
    assert body["version"] == "0.1.0"
    assert body["manifest"] == MANIFEST
    # Chưa duyệt thì chưa thuê được.
    assert approved_version(session, body["version_id"]) is None


def test_submit_replay_returns_the_original_outcome(
    client, session, users, dev, agent_id
):
    key = str(uuid4())
    first = submit(client, dev, agent_id, key=key).json()
    reviewed = client.post(
        f"/v1/admin/versions/{first['version_id']}/review",
        headers={**bearer(session, users["admin"]), "Idempotency-Key": str(uuid4())},
        json={"decision": "approved", "reason": "ok"},
    )
    assert reviewed.is_success
    replay = submit(client, dev, agent_id, key=key)
    assert replay.status_code == 201 and replay.json() == first


@pytest.mark.parametrize("long", ["version", "plan"])
def test_values_longer_than_the_database_are_invalid(client, dev, agent_id, long):
    manifest = changed(version="1.0." + "1" * 61) if long == "version" else changed()
    if long == "plan":
        manifest["spec"]["pricingPlans"][0]["id"] = "p" * 65
    response = submit(client, dev, agent_id, manifest)
    assert (response.status_code, response.json()["code"]) == (422, "invalid_manifest")


def test_nul_character_is_the_callers_error(client, dev, agent_id):
    manifest = changed()
    manifest["metadata"]["displayName"] = "Bad\x00name"
    response = submit(client, dev, agent_id, manifest)
    assert (response.status_code, response.json()["code"]) == (422, "invalid_request")


def test_submit_replay_and_key_reuse(client, session, dev, agent_id):
    key = str(uuid4())
    first = submit(client, dev, agent_id, key=key)
    replay = submit(client, dev, agent_id, key=key)
    reused = submit(client, dev, agent_id, changed(version="0.2.0"), key=key)

    assert first.status_code == replay.status_code == 201
    assert replay.json() == first.json()
    assert reused.status_code == 409
    assert reused.json()["code"] == "idempotency_conflict"
    assert count(session, AgentVersion) == 1


def test_version_number_is_used_once(client, session, dev, agent_id):
    submit(client, dev, agent_id)
    # Cùng số version, khác nội dung: phải nộp số version mới.
    response = submit(client, dev, agent_id, changed(displayName="Renamed"))

    assert response.status_code == 409
    assert response.json()["code"] == "conflict"
    assert count(session, AgentVersion) == 1


def test_racing_submit_returns_the_winner(client, dev, agent_id, monkeypatch):
    key = str(uuid4())
    first = submit(client, dev, agent_id, key=key).json()
    lookup = registry_routes._version_by_key
    calls = []

    def racing_lookup(*args):
        calls.append(args)
        return None if len(calls) == 1 else lookup(*args)

    monkeypatch.setattr(registry_routes, "_version_by_key", racing_lookup)
    response = submit(client, dev, agent_id, key=key)

    assert len(calls) == 2
    assert response.status_code == 201
    assert response.json() == first


def without_spec() -> dict:
    manifest = deepcopy(MANIFEST)
    del manifest["spec"]
    return manifest


def with_drive() -> dict:
    manifest = deepcopy(MANIFEST)
    manifest["spec"]["connectors"] = [
        {
            "id": "google_drive_read",
            "protocol": "mcp",
            "authMode": "brokered_oauth",
            "scopes": ["drive.readonly"],
            "configSchema": {"type": "object", "properties": {}},
        }
    ]
    return manifest


@pytest.mark.parametrize(
    "manifest",
    [without_spec(), changed(slug="other-agent"), with_drive()],
    ids=["schema", "slug-mismatch", "connector"],
)
def test_invalid_manifests_are_refused(client, session, dev, agent_id, manifest):
    response = submit(client, dev, agent_id, manifest)

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_manifest"
    assert count(session, AgentVersion) == 0


def test_manifest_must_be_a_json_object(client, dev, agent_id):
    response = submit(client, dev, agent_id, [MANIFEST])

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"


def test_only_the_owner_submits(client, session, users, dev, agent_id):
    rival = submit(client, bearer(session, users["rival"]), agent_id)
    missing = submit(client, dev, str(uuid4()))
    alice = submit(client, bearer(session, users["alice"]), agent_id)

    assert rival.status_code == missing.status_code == 404
    assert rival.json() == missing.json()
    assert alice.status_code == 403
    assert count(session, AgentVersion) == 0


def test_owner_and_admin_read_every_version(client, session, users, dev, agent_id):
    first = submit(client, dev, agent_id).json()["version_id"]
    second = submit(client, dev, agent_id, changed(version="0.2.0")).json()
    admin = bearer(session, users["admin"])
    body = {"decision": "rejected", "reason": "Unclear disclosure"}
    key = {"Idempotency-Key": str(uuid4())}
    review = client.post(
        f"/v1/admin/versions/{first}/review", json=body, headers=admin | key
    )
    assert review.status_code == 200

    path = f"/v1/agents/{agent_id}/versions"
    listed = client.get(path, headers=dev)

    assert listed.status_code == 200
    for version in listed.json():
        VERSION.validate(version)
    states = {v["version_id"]: v["status"] for v in listed.json()}
    assert states == {first: "rejected", second["version_id"]: "pending"}
    assert client.get(path, headers=admin).json() == listed.json()


def test_versions_are_hidden_from_everyone_else(client, session, users, dev, agent_id):
    path = f"/v1/agents/{agent_id}/versions"
    missing = client.get(f"/v1/agents/{uuid4()}/versions", headers=dev)

    assert missing.status_code == 404
    for name in ("rival", "alice"):
        hidden = client.get(path, headers=bearer(session, users[name]))
        assert hidden.status_code == 404
        assert hidden.json() == missing.json()
    assert client.get(path).status_code == 401
