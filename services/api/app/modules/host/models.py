"""Bảng của module Host, nằm trong schema Postgres `host`. Chỉ lưu băm của mã và token."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ...db import Base


class Host(Base):
    __tablename__ = "hosts"
    __table_args__ = (
        CheckConstraint(
            "device_token_hash ~ '^[0-9a-f]{64}$'", name="token_hash_format"
        ),
        CheckConstraint("name ~ '\\S'", name="name_not_blank"),
        {"schema": "host"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    developer_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("identity.users.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    device_token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    paired_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PairingCode(Base):
    __tablename__ = "pairing_codes"
    __table_args__ = {"schema": "host"}

    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    developer_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("identity.users.id"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
