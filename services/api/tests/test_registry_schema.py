"""Ràng buộc DB của registry.agents và registry.agent_versions."""

import uuid

import pytest
from sqlalchemy import text, update
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.modules.registry.models import (
    VERSION_STATUSES,
    Agent,
    AgentVersion,
    VersionReview,
)

DIGEST_A = "sha256:" + "a" * 64
DIGEST_B = "sha256:" + "b" * 64
MANIFEST = {
    "apiVersion": "agenthub.io/v1alpha1",
    "kind": "Agent",
    "metadata": {"slug": "invoice-helper", "version": "1.0.0"},
}


def add_agent(session, developer, slug="invoice-helper") -> Agent:
    agent = Agent(
        developer_user_id=developer.id, slug=slug, idempotency_key=uuid.uuid4()
    )
    session.add(agent)
    session.flush()
    return agent


def make_version(agent, **overrides) -> AgentVersion:
    values = {"version": "1.0.0", "digest": DIGEST_A, "manifest": MANIFEST}
    values["idempotency_key"] = uuid.uuid4()
    return AgentVersion(agent_id=agent.id, **(values | overrides))


def test_version_is_saved_as_pending_with_manifest(session, developer):
    version = make_version(add_agent(session, developer))
    session.add(version)
    session.flush()
    session.refresh(version)
    assert version.status == "pending"
    assert version.manifest == MANIFEST


@pytest.mark.parametrize("status", VERSION_STATUSES)
def test_every_contract_status_is_accepted(session, developer, status):
    session.add(make_version(add_agent(session, developer), status=status))
    session.flush()


@pytest.mark.parametrize("slug", ["a", "invoice-helper-2", "x9"])
def test_contract_slug_is_accepted(session, developer, slug):
    add_agent(session, developer, slug=slug)


@pytest.mark.parametrize(
    "slug",
    ["Invoice", "1invoice", "invoice_helper", "invoice--helper", "invoice-", "-x"],
)
def test_invalid_slug_is_rejected(session, developer, slug):
    with pytest.raises(IntegrityError, match="ck_agents_slug_format"):
        add_agent(session, developer, slug=slug)


def test_duplicate_slug_is_rejected(session, developer):
    add_agent(session, developer)
    with pytest.raises(IntegrityError, match="uq_agents_slug"):
        add_agent(session, developer)


def test_agent_needs_existing_developer(session):
    session.add(
        Agent(
            developer_user_id=uuid.uuid4(),
            slug="invoice-helper",
            idempotency_key=uuid.uuid4(),
        )
    )
    with pytest.raises(IntegrityError, match="fk_agents_developer_user_id_users"):
        session.flush()


def test_same_version_twice_is_rejected(session, developer):
    agent = add_agent(session, developer)
    session.add(make_version(agent))
    session.flush()
    session.add(make_version(agent, digest=DIGEST_B))
    with pytest.raises(IntegrityError, match="uq_agent_versions_agent_id_version"):
        session.flush()


def test_same_digest_twice_is_rejected(session, developer):
    agent = add_agent(session, developer)
    session.add(make_version(agent))
    session.flush()
    session.add(make_version(agent, version="1.0.1"))
    with pytest.raises(IntegrityError, match="uq_agent_versions_digest"):
        session.flush()


@pytest.mark.parametrize(
    ("field", "value", "constraint"),
    [
        ("version", "1.0", "ck_agent_versions_version_semver"),
        ("version", "v1.0.0", "ck_agent_versions_version_semver"),
        ("version", "01.0.0", "ck_agent_versions_version_semver"),
        ("version", "1.0.0-beta", "ck_agent_versions_version_semver"),
        ("digest", "sha256:abc", "ck_agent_versions_digest_format"),
        ("digest", "md5:" + "a" * 64, "ck_agent_versions_digest_format"),
        ("status", "published", "ck_agent_versions_status_valid"),
    ],
)
def test_invalid_version_fields_are_rejected(
    session, developer, field, value, constraint
):
    session.add(make_version(add_agent(session, developer), **{field: value}))
    with pytest.raises(IntegrityError, match=constraint):
        session.flush()


# --- Listing bất biến và audit duyệt (migration 7d1c0e5b9a34) ---


@pytest.fixture
def pending(session, developer) -> AgentVersion:
    version = make_version(add_agent(session, developer))
    session.add(version)
    session.flush()
    return version


def review(session, version, reviewer, decision="approved", reason="Checked terms"):
    row = VersionReview(
        version_id=version.id,
        decision=decision,
        reason=reason,
        reviewer_user_id=reviewer.id,
        idempotency_key=uuid.uuid4(),
    )
    session.add(row)
    session.flush()
    return row


def set_status(session, version, status):
    session.execute(
        update(AgentVersion).where(AgentVersion.id == version.id).values(status=status)
    )


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_review_moves_pending_version_once(session, developer, pending, decision):
    review(session, pending, developer, decision)
    set_status(session, pending, decision)
    session.refresh(pending)
    assert pending.status == decision


def test_status_change_needs_a_review_row(session, pending):
    with pytest.raises(IntegrityError, match="needs a review row"):
        set_status(session, pending, "approved")


def test_status_must_match_the_review(session, developer, pending):
    review(session, pending, developer, "rejected")
    with pytest.raises(IntegrityError, match="needs a review row"):
        set_status(session, pending, "approved")


def test_review_decision_is_final(session, developer, pending):
    review(session, pending, developer, "approved")
    set_status(session, pending, "approved")
    for status in ("rejected", "pending"):
        # Savepoint để thử tiếp sau lỗi: lỗi đầu đã làm hỏng transaction hiện tại.
        with pytest.raises(IntegrityError, match="is final"), session.begin_nested():
            set_status(session, pending, status)


@pytest.mark.parametrize(
    "values",
    [
        {"manifest": {"changed": True}},
        {"digest": DIGEST_B},
        {"version": "2.0.0"},
        {"idempotency_key": uuid.uuid4()},
    ],
    ids=["manifest", "digest", "version", "key"],
)
def test_version_content_is_immutable(session, pending, values):
    with pytest.raises(IntegrityError, match="content is immutable"):
        session.execute(
            update(AgentVersion).where(AgentVersion.id == pending.id).values(**values)
        )


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM registry.agent_versions",
        "TRUNCATE registry.agent_versions CASCADE",
        "UPDATE registry.agents SET slug = 'renamed'",
        "DELETE FROM registry.agents",
        "UPDATE registry.version_reviews SET reason = 'edited'",
        "DELETE FROM registry.version_reviews",
    ],
)
def test_listing_rows_cannot_be_rewritten(session, developer, pending, statement):
    review(session, pending, developer)
    with pytest.raises(DBAPIError, match="is immutable"):
        session.execute(text(statement))


def test_one_review_per_version(session, developer, pending):
    review(session, pending, developer, "approved")
    with pytest.raises(IntegrityError, match="uq_version_reviews_version_id"):
        review(session, pending, developer, "rejected")


@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        ({"reason": ""}, "ck_version_reviews_reason_not_blank"),
        ({"reason": "   "}, "ck_version_reviews_reason_not_blank"),
        ({"decision": "pending"}, "ck_version_reviews_decision_valid"),
    ],
)
def test_invalid_review_is_rejected(session, developer, pending, values, constraint):
    with pytest.raises(IntegrityError, match=constraint):
        review(session, pending, developer, **values)


def test_review_reason_is_at_most_500_characters(session, developer, pending):
    with pytest.raises(DBAPIError, match="value too long"):
        review(session, pending, developer, reason="x" * 501)


def test_idempotency_keys_are_unique_per_owner(session, developer):
    agent = add_agent(session, developer)
    session.add(
        Agent(
            developer_user_id=developer.id,
            slug="another",
            idempotency_key=agent.idempotency_key,
        )
    )
    with pytest.raises(IntegrityError, match="uq_agents_developer_user_id_idempotency"):
        session.flush()
