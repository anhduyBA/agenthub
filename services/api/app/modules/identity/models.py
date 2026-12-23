"""Bảng của module Identity, nằm trong schema Postgres `identity`."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

# Import tương đối: test của Duy nạp app qua `services.api.app`, còn Alembic qua `app`.
# Import tuyệt đối `app.db` sẽ khai báo bảng hai lần trên cùng một Base.
from ...db import Base

ROLES = ("end_user", "developer", "admin")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        # Email luôn lưu chữ thường, nên UNIQUE cũng chặn "A@x.com" trùng "a@x.com".
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint(f"role IN {ROLES}", name="role_valid"),
        {"schema": "identity"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))
    display_name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class LoginSession(Base):
    """Phiên đăng nhập. Chỉ lưu sha256 của access token, không lưu token gốc."""

    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="token_hash_format"),
        {"schema": "identity"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("identity.users.id"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Thu hồi thì ghi thời điểm; phiên đã thu hồi không bao giờ dùng lại được.
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
