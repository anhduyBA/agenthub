"""Bản lưu DB của store mà route review của Duy dùng (thay MemoryStore).

Cùng giao diện pending() / decide() / catalog() như `review.store.MemoryStore`, nên
route review và catalog giữ nguyên. Quy tắc lấy từ services/api/REVIEW.md:
- một dòng audit cho mỗi version, ghi cùng transaction với lần đổi trạng thái;
- nhiều worker cùng duyệt: index unique trên version_id chọn đúng một người thắng;
- catalog hiện version được duyệt nộp sau cùng; bản chờ hoặc bị từ chối không che nó.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..host.presence import online_digests
from ..identity.directory import display_names
from ..review.store import Decision, Review, ReviewError
from .models import Agent, AgentVersion, VersionReview

# Cùng câu với review.store.Version.listing() của Duy.
REFUND_POLICY = (
    "You pay for validated results, and part of the price if you cancel after the"
    " host accepts. Contact support to dispute a charge."
)


class SqlReviewStore:
    def __init__(self, db: Session):
        self._db = db

    def pending(self) -> list[dict[str, Any]]:
        versions = self._db.scalars(
            select(AgentVersion)
            .where(AgentVersion.status == "pending")
            .order_by(AgentVersion.submission_no)
        )
        return [
            {
                "agent_id": v.agent_id,
                "version_id": v.id,
                "version": v.version,
                "digest": v.digest,
                "status": v.status,
                "manifest": v.manifest,
            }
            for v in versions
        ]

    def decide(
        self, actor: UUID, version_id: UUID, key: UUID, body: Decision
    ) -> Review:
        if self._db.get(AgentVersion, version_id) is None:
            raise ReviewError(404, "not_found", "Unknown version")
        existing = _review_of(self._db, version_id)
        if existing is not None:
            return _replay(existing, actor, key, body)

        row = VersionReview(
            version_id=version_id,
            decision=body.decision,
            reason=body.reason,
            reviewer_user_id=actor,
            idempotency_key=key,
        )
        try:
            # Savepoint: dòng audit và lần đổi trạng thái cùng thành công hoặc cùng huỷ.
            with self._db.begin_nested():
                self._db.add(row)
                self._db.flush()
                moved = self._db.execute(
                    update(AgentVersion)
                    .where(
                        AgentVersion.id == version_id,
                        AgentVersion.status == "pending",
                    )
                    .values(status=body.decision)
                )
                if moved.rowcount != 1:
                    raise ReviewError(409, "conflict", "Already reviewed")
        except IntegrityError:
            # Người duyệt khác ghi trước (unique version_id): trả lời theo dòng thắng.
            existing = _review_of(self._db, version_id)
            if existing is None:
                raise
            return _replay(existing, actor, key, body)
        self._db.commit()
        return _review(row)

    def catalog(self) -> dict[UUID, dict[str, Any]]:
        """Mỗi agent: version được duyệt nộp sau cùng (DISTINCT ON của Postgres)."""
        rows = self._db.execute(
            select(AgentVersion, Agent)
            .join(Agent, Agent.id == AgentVersion.agent_id)
            .where(AgentVersion.status == "approved")
            .order_by(
                AgentVersion.agent_id,
                AgentVersion.submission_no.desc(),
            )
            .ext(distinct_on(AgentVersion.agent_id))
        ).all()
        authors = display_names(
            self._db, {agent.developer_user_id for _, agent in rows}
        )
        online = online_digests(version.digest for version, _ in rows)
        return {
            agent.id: _listing(
                version,
                agent,
                authors[agent.developer_user_id],
                version.digest in online,
            )
            for version, agent in rows
        }


def _review_of(db: Session, version_id: UUID) -> VersionReview | None:
    return db.scalar(
        select(VersionReview).where(VersionReview.version_id == version_id)
    )


def _replay(row: VersionReview, actor: UUID, key: UUID, body: Decision) -> Review:
    """Cùng người, cùng key: trả lại quyết định cũ hoặc 409 nếu nội dung khác."""
    if (row.reviewer_user_id, row.idempotency_key) != (actor, key):
        raise ReviewError(409, "conflict", "Already reviewed")
    if (row.decision, row.reason) != (body.decision, body.reason):
        raise ReviewError(409, "idempotency_conflict", "Key reused with different body")
    return _review(row)


def _review(row: VersionReview) -> Review:
    return Review(
        decision=row.decision,
        reason=row.reason,
        version_id=row.version_id,
        reviewer_id=row.reviewer_user_id,
        reviewed_at=row.reviewed_at,
    )


def _listing(
    version: AgentVersion, agent: Agent, author: str, online: bool
) -> dict[str, Any]:
    meta, spec = version.manifest["metadata"], version.manifest["spec"]
    return {
        "agent_id": agent.id,
        "version_id": version.id,
        "author": author,
        "slug": agent.slug,
        "display_name": meta["displayName"],
        "version": version.version,
        "digest": version.digest,
        "price": spec["pricingPlans"][0],
        "disclosures": spec["disclosures"],
        "scopes": [scope for c in spec["connectors"] for scope in c["scopes"]],
        "online": online,
        "refund_policy": REFUND_POLICY,
    }
