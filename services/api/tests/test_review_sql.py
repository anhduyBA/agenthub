"""Duyệt và catalog trên Postgres (SqlReviewStore), đi qua API với token thật.

Version tạo bằng API listing như developer thật; test_review_api.py của Duy giữ
MemoryStore qua dependency_overrides[get_store].
"""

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
from app.modules.registry import store as review_store
from app.modules.registry.models import Agent, AgentVersion, VersionReview
from app.modules.registry.versions import approved_version
from scripts.e2e.scenario1 import SPEC, validator

VERSION = validator(SPEC.as_uri() + "#/components/schemas/Version")
REVIEW = validator(SPEC.as_uri() + "#/components/schemas/Review")
LISTING = validator(SPEC.as_uri() + "#/components/schemas/Listing")
EXAMPLE = Path(__file__).resolve().parents[3] / "docs/manifest.example.yaml"
MANIFEST, DIGEST = load_manifest(EXAMPLE)
QUEUE = "/v1/admin/versions"
BODY = {"decision": "approved", "reason": "Checked price and disclosure"}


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
            ("admin", "admin"),
            ("other", "admin"),
            ("alice", "end_user"),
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
def auth(session, users):
    def auth(name: str) -> dict[str, str]:
        token = issue_token(session, users[name])
        session.flush()
        return {"Authorization": f"Bearer {token}"}

    return auth


@pytest.fixture
def agent_id(client, auth) -> str:
    response = client.post(
        "/v1/agents",
        headers={**auth("dev"), "Idempotency-Key": str(uuid4())},
        json={"slug": MANIFEST["metadata"]["slug"]},
    )
    return response.json()["agent_id"]


@pytest.fixture
def submit(client, auth, agent_id):
    """Developer nộp một version; trả version_id."""

    def submit(version: str = "0.1.0", amount: int = 500) -> str:
        manifest = deepcopy(MANIFEST)
        manifest["metadata"]["version"] = version
        manifest["spec"]["pricingPlans"][0]["amountMinor"] = amount
        response = client.post(
            f"/v1/agents/{agent_id}/versions",
            headers={**auth("dev"), "Idempotency-Key": str(uuid4())},
            json=manifest,
        )
        assert response.status_code == 201
        return response.json()["version_id"]

    return submit


def decide(client, headers, version_id, body=BODY, key=None):
    return client.post(
        f"{QUEUE}/{version_id}/review",
        headers={**headers, "Idempotency-Key": key or str(uuid4())},
        json=body,
    )


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


# --- Hàng đợi và quyết định ---


def test_queue_lists_pending_versions(client, auth, submit):
    version_id = submit()
    queue = client.get(QUEUE, headers=auth("admin"))

    assert queue.status_code == 200
    [row] = queue.json()
    VERSION.validate(row)
    assert (row["version_id"], row["status"], row["digest"]) == (
        version_id,
        "pending",
        DIGEST,
    )


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_decision_writes_audit_and_status_together(
    client, session, users, auth, submit, decision
):
    version_id = submit()
    response = decide(client, auth("admin"), version_id, {**BODY, "decision": decision})

    assert response.status_code == 200
    REVIEW.validate(response.json())
    assert response.json()["reviewer_id"] == str(users["admin"].id)
    session.expire_all()
    assert session.get(AgentVersion, version_id).status == decision
    audit = session.scalar(select(VersionReview))
    assert (audit.decision, audit.reason, audit.reviewer_user_id) == (
        decision,
        BODY["reason"],
        users["admin"].id,
    )
    assert client.get(QUEUE, headers=auth("admin")).json() == []
    # Chỉ bản được duyệt mới thuê được.
    assert (approved_version(session, version_id) is not None) == (
        decision == "approved"
    )


def test_decision_replays_and_is_final(client, session, auth, submit):
    version_id = submit()
    key = str(uuid4())
    admin = auth("admin")
    first = decide(client, admin, version_id, key=key)

    replay = decide(client, admin, version_id, key=key)
    changed = decide(client, admin, version_id, {**BODY, "reason": "Other"}, key=key)
    new_key = decide(client, admin, version_id, {**BODY, "decision": "rejected"})
    other = decide(client, auth("other"), version_id, key=key)

    assert replay.status_code == 200
    assert replay.json() == first.json()
    assert changed.json()["code"] == "idempotency_conflict"
    assert (new_key.status_code, new_key.json()["code"]) == (409, "conflict")
    assert (other.status_code, other.json()["code"]) == (409, "conflict")
    assert count(session, VersionReview) == 1


def test_racing_reviewers_leave_one_decision(
    client, session, auth, submit, monkeypatch
):
    version_id = submit()
    first = decide(client, auth("admin"), version_id)

    # Giả lập worker khác: lần đọc đầu chưa thấy dòng duyệt đã ghi.
    lookup = review_store._review_of
    calls = []

    def racing_lookup(*args):
        calls.append(args)
        return None if len(calls) == 1 else lookup(*args)

    monkeypatch.setattr(review_store, "_review_of", racing_lookup)
    late = decide(client, auth("other"), version_id, {**BODY, "decision": "rejected"})

    assert len(calls) == 2
    assert (late.status_code, late.json()["code"]) == (409, "conflict")
    session.expire_all()
    assert session.get(AgentVersion, version_id).status == "approved"
    assert count(session, VersionReview) == 1
    assert first.status_code == 200


def test_status_without_pending_rolls_back_the_audit(client, session, users, auth):
    # Version ghi thẳng ở trạng thái approved (chỉ fixture làm được): không có gì để duyệt.
    agent = Agent(
        developer_user_id=users["dev"].id, slug="seeded", idempotency_key=uuid4()
    )
    session.add(agent)
    session.flush()
    version = AgentVersion(
        agent_id=agent.id,
        version="1.0.0",
        digest="sha256:" + "e" * 64,
        manifest=MANIFEST,
        status="approved",
        idempotency_key=uuid4(),
    )
    session.add(version)
    session.flush()

    response = decide(client, auth("admin"), version.id)

    assert (response.status_code, response.json()["code"]) == (409, "conflict")
    assert count(session, VersionReview) == 0


def test_review_access_and_input(client, auth, submit):
    version_id = submit()
    for name in ("dev", "alice"):
        response = decide(client, auth(name), version_id)
        assert (response.status_code, response.json()["code"]) == (403, "forbidden")
    assert decide(client, {}, version_id).status_code == 401
    missing = decide(client, auth("admin"), uuid4())
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    blank = decide(client, auth("admin"), version_id, {**BODY, "reason": "  "})
    assert (blank.status_code, blank.json()["code"]) == (422, "invalid_request")


# --- Catalog ---


def test_catalog_shows_approved_versions_publicly(client, auth, submit, agent_id):
    pending = submit()
    assert client.get("/v1/agents").json() == []
    assert client.get(f"/v1/agents/{agent_id}").status_code == 404

    decide(client, auth("admin"), pending)
    listing = client.get("/v1/agents")
    detail = client.get(f"/v1/agents/{agent_id}")

    assert listing.status_code == detail.status_code == 200
    assert listing.json() == [detail.json()]
    LISTING.validate(detail.json())
    assert detail.json()["version_id"] == pending
    assert detail.json()["author"] == "Dev"
    assert detail.json()["online"] is False


def test_newer_pending_or_rejected_never_hides_approved(client, auth, submit, agent_id):
    admin = auth("admin")
    first = submit("0.1.0", 500)
    decide(client, admin, first)
    later = submit("0.2.0", 700)
    assert client.get(f"/v1/agents/{agent_id}").json()["version_id"] == first

    decide(client, admin, later, {**BODY, "decision": "rejected"})
    assert client.get(f"/v1/agents/{agent_id}").json()["version_id"] == first

    newest = submit("0.3.0", 900)
    decide(client, admin, newest)
    detail = client.get(f"/v1/agents/{agent_id}").json()
    assert (detail["version_id"], detail["price"]["amountMinor"]) == (newest, 900)
    assert client.get("/v1/agents").json() == [detail]


def test_approved_version_can_be_rented(client, auth, submit):
    version_id = submit()
    decide(client, auth("admin"), version_id)

    rental = client.post(
        "/v1/rentals",
        headers={**auth("alice"), "Idempotency-Key": str(uuid4())},
        json={
            "version_id": version_id,
            "plan_id": "per_run_v1",
            "accept_disclosure": True,
        },
    )

    assert rental.status_code == 201
    assert rental.json()["digest"] == DIGEST


def test_catalog_rejects_bad_ids_and_hides_missing_agents(client):
    bad = client.get("/v1/agents/not-a-uuid")
    missing = client.get(f"/v1/agents/{uuid4()}")

    assert (bad.status_code, bad.json()["code"]) == (422, "invalid_request")
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
