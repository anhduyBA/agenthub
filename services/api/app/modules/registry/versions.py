"""Cửa công khai của Registry cho module khác: đọc version đã duyệt, không lộ model DB."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from .models import Agent, AgentVersion


@dataclass(frozen=True)
class ApprovedVersion:
    """Điều khoản công bố của một version đã duyệt, lấy từ manifest."""

    version_id: uuid.UUID
    developer_user_id: uuid.UUID
    digest: str
    pricing_plans: list[dict[str, Any]]
    disclosures: dict[str, Any]
    # Scope của mọi connector; người thuê đồng ý toàn bộ khi chấp nhận disclosure.
    scopes: list[str]
    input_schema: dict[str, Any]
    timeout_seconds: int
    max_concurrent_runs: int


def approved_version(db: Session, version_id: uuid.UUID) -> ApprovedVersion | None:
    """Version đã duyệt; version chưa duyệt, bị từ chối hoặc không có đều trả None."""
    row = db.execute(
        select(AgentVersion, Agent.developer_user_id)
        .join(Agent, Agent.id == AgentVersion.agent_id)
        .where(AgentVersion.id == version_id, AgentVersion.status == "approved")
    ).first()
    if row is None:
        return None
    version, developer_user_id = row
    spec = version.manifest["spec"]
    return ApprovedVersion(
        version_id=version.id,
        developer_user_id=developer_user_id,
        digest=version.digest,
        pricing_plans=spec["pricingPlans"],
        disclosures=spec["disclosures"],
        scopes=[scope for c in spec["connectors"] for scope in c["scopes"]],
        input_schema=spec["inputSchema"],
        timeout_seconds=spec["execution"]["timeoutSeconds"],
        max_concurrent_runs=spec["execution"]["maxConcurrentRuns"],
    )


def version_owners(
    db: Session, version_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, uuid.UUID]:
    """Developer sở hữu từng version, bất kể trạng thái duyệt (dùng cho sổ cái cũ)."""
    rows = db.execute(
        select(AgentVersion.id, Agent.developer_user_id)
        .join(Agent, Agent.id == AgentVersion.agent_id)
        .where(AgentVersion.id.in_(set(version_ids)))
    )
    return dict(rows.all())


def versions_of(developer_user_id: uuid.UUID) -> Select:
    """Subquery id mọi version của một developer."""
    return (
        select(AgentVersion.id)
        .join(Agent, Agent.id == AgentVersion.agent_id)
        .where(Agent.developer_user_id == developer_user_id)
    )


def output_schema(db: Session, digest: str) -> dict[str, Any]:
    """outputSchema của version đã ghim, kể cả khi version không còn được duyệt."""
    manifest = db.scalars(
        select(AgentVersion.manifest).where(AgentVersion.digest == digest).limit(1)
    ).one()
    return manifest["spec"]["outputSchema"]


def servable_digests(
    db: Session, developer_user_id: uuid.UUID, digests: Iterable[str]
) -> frozenset[str]:
    """Các digest host quảng bá mà đúng là version đã duyệt của chủ máy."""
    return frozenset(
        db.scalars(
            select(AgentVersion.digest)
            .join(Agent, Agent.id == AgentVersion.agent_id)
            .where(
                Agent.developer_user_id == developer_user_id,
                AgentVersion.status == "approved",
                AgentVersion.digest.in_(set(digests)),
            )
        )
    )
