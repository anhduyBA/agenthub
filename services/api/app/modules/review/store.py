from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import Lock
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=1, max_length=500, pattern=r"\S")


class Review(Decision):
    version_id: UUID
    reviewer_id: UUID
    reviewed_at: datetime


@dataclass(frozen=True)
class Version:
    """Stub row supplied by Listing after manifest validation and ownership checks."""

    agent_id: UUID
    version_id: UUID
    author: str
    digest: str
    manifest: dict
    online: bool = False

    def pending(self):
        return dict(
            agent_id=self.agent_id,
            version_id=self.version_id,
            version=self.manifest["metadata"]["version"],
            digest=self.digest,
            status="pending",
            manifest=deepcopy(self.manifest),
        )

    def listing(self):
        meta, spec = self.manifest["metadata"], self.manifest["spec"]
        return dict(
            agent_id=self.agent_id,
            version_id=self.version_id,
            author=self.author,
            slug=meta["slug"],
            display_name=meta["displayName"],
            version=meta["version"],
            digest=self.digest,
            price=deepcopy(spec["pricingPlans"][0]),
            disclosures=deepcopy(spec["disclosures"]),
            scopes=[s for connector in spec["connectors"] for s in connector["scopes"]],
            online=self.online,
            refund_policy=(
                "You pay for validated results, and part of the price if you cancel"
                " after the host accepts. Contact support to dispute a charge."
            ),
        )


class ReviewError(Exception):
    def __init__(self, status, code, message):
        self.status = status
        self.code = code
        self.message = message


class MemoryStore:
    """Single-worker seam. Supply versions oldest first. No cross-module DB imports."""

    def __init__(self, versions=()):
        # A frozen Version still contains mutable JSON supplied by Listing.
        self._versions = {v.version_id: deepcopy(v) for v in versions}
        self._audit: dict[UUID, Review] = {}
        self._keys: dict[tuple[UUID, UUID, UUID], Decision] = {}
        self._lock = Lock()

    def pending(self):
        with self._lock:
            return [
                v.pending() for k, v in self._versions.items() if k not in self._audit
            ]

    def decide(
        self, actor: UUID, version_id: UUID, key: UUID, body: Decision
    ) -> Review:
        with self._lock:
            if version_id not in self._versions:
                raise ReviewError(404, "not_found", "Unknown version")
            scope = (actor, version_id, key)
            if scope in self._keys:
                if self._keys[scope] != body:
                    raise ReviewError(
                        409, "idempotency_conflict", "Key reused with different body"
                    )
                return self._audit[version_id]
            if version_id in self._audit:
                raise ReviewError(409, "conflict", "Already reviewed")
            review = Review(
                **body.model_dump(),
                version_id=version_id,
                reviewer_id=actor,
                reviewed_at=datetime.now(timezone.utc),
            )
            self._audit[version_id] = review
            self._keys[scope] = body
            return review

    def catalog(self):
        with self._lock:
            latest = {}
            for key, row in self._versions.items():
                if key in self._audit and self._audit[key].decision == "approved":
                    latest[row.agent_id] = row.listing()
            return latest
