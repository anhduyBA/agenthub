"""Bảng của module Agent Registry, nằm trong schema Postgres `registry`.

Version được nhận diện bằng `slug + version + digest` (plan mục 3.4). Mẫu slug, semver
và trạng thái lấy từ hợp đồng M0: `packages/contracts/manifest.v1alpha1.schema.json`
và schema `Version` trong `openapi/agenthub.v1.yaml`.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

SLUG_PATTERN = r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$"
SEMVER_PATTERN = r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$"
DIGEST_PATTERN = r"^sha256:[0-9a-f]{64}$"
VERSION_STATUSES = ("pending", "approved", "rejected")


class Agent(Base):
    __tablename__ = "agents"
    __table_args__ = (
        CheckConstraint(f"slug ~ '{SLUG_PATTERN}'", name="slug_format"),
        {"schema": "registry"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    # Khoá ngoại khai báo bằng chuỗi: không import model của module identity.
    developer_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("identity.users.id"), index=True
    )
    slug: Mapped[str] = mapped_column(String(40), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AgentVersion(Base):
    __tablename__ = "agent_versions"
    __table_args__ = (
        UniqueConstraint("agent_id", "version"),
        CheckConstraint(f"version ~ '{SEMVER_PATTERN}'", name="version_semver"),
        CheckConstraint(f"digest ~ '{DIGEST_PATTERN}'", name="digest_format"),
        CheckConstraint(f"status IN {VERSION_STATUSES}", name="status_valid"),
        {"schema": "registry"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("registry.agents.id"))
    version: Mapped[str] = mapped_column(String(64))
    # sha256 của manifest: rental và run.offer ghi lại digest này.
    digest: Mapped[str] = mapped_column(String(71), unique=True)
    manifest: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Chỉ version "approved" mới được hiển thị và thuê; kiểm tra ở API.
    status: Mapped[str] = mapped_column(String(16), server_default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
