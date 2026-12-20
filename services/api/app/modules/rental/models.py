"""Bảng của module Rental, nằm trong schema Postgres `rental`.

Rental chép lại (snapshot) giá, phí sàn, digest và disclosure tại lúc thuê,
nên developer đổi giá ở version sau không làm đổi giá của rental cũ (plan mục 3.4).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

RENTAL_STATUSES = ("active", "ended")


class Rental(Base):
    __tablename__ = "rentals"
    __table_args__ = (
        # Gửi lặp cùng key thì không tạo rental thứ hai. Key tính theo từng người
        # thuê, nên key của user này không đụng tới user khác.
        UniqueConstraint("renter_user_id", "idempotency_key"),
        CheckConstraint(
            "agent_version_digest ~ '^sha256:[0-9a-f]{64}$'", name="digest_format"
        ),
        CheckConstraint("price_amount_minor > 0", name="price_positive"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        CheckConstraint("fee_bps BETWEEN 0 AND 10000", name="fee_bps_range"),
        CheckConstraint(f"status IN {RENTAL_STATUSES}", name="status_valid"),
        {"schema": "rental"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    renter_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("identity.users.id"))
    agent_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("registry.agent_versions.id")
    )
    agent_version_digest: Mapped[str] = mapped_column(String(71))
    # Tiền luôn là số nguyên theo đơn vị nhỏ nhất (cent), không dùng float.
    price_amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    # Phí sàn theo basis point: 1500 = 15%.
    fee_bps: Mapped[int] = mapped_column(Integer)
    disclosure_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), server_default="active")
    idempotency_key: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
