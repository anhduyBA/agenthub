"""Ràng buộc DB của registry.agents và registry.agent_versions."""

import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from app.modules.registry.models import VERSION_STATUSES, Agent, AgentVersion

DIGEST_A = "sha256:" + "a" * 64
DIGEST_B = "sha256:" + "b" * 64
MANIFEST = {
    "apiVersion": "agenthub.io/v1alpha1",
    "kind": "Agent",
    "metadata": {"slug": "invoice-helper", "version": "1.0.0"},
}


def add_agent(session, developer, slug="invoice-helper") -> Agent:
    agent = Agent(developer_user_id=developer.id, slug=slug)
    session.add(agent)
    session.flush()
    return agent


def make_version(agent, **overrides) -> AgentVersion:
    values = {"version": "1.0.0", "digest": DIGEST_A, "manifest": MANIFEST}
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
    session.add(Agent(developer_user_id=uuid.uuid4(), slug="invoice-helper"))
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
