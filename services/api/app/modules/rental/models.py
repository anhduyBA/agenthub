"""Bảng của module Rental, nằm trong schema Postgres `rental`.

Rental chép lại (snapshot) version, digest, giá, phí sàn, disclosure và scope đã đồng ý
tại lúc thuê, nên developer đổi giá ở version sau không làm đổi rental cũ (plan mục 3.4).
Cột và miền giá trị theo schema `Rental` trong `openapi/agenthub.v1.yaml`.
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

from ...db import Base

RENTAL_STATUSES = ("active", "expired", "revoked")
PAYMENT_STATUSES = ("simulated", "authorized", "declined")
# amountMinor tối đa của manifest: số nguyên lớn nhất JSON/JavaScript giữ đúng.
MAX_AMOUNT_MINOR = 2**53 - 1


class Rental(Base):
    __tablename__ = "rentals"
    __table_args__ = (
        # POST /v1/rentals: Idempotency-Key tính theo người gọi. Gửi lại cùng key
        # thì trả rental cũ; request_hash khác thì API trả 409 idempotency_conflict.
        UniqueConstraint("renter_user_id", "idempotency_key"),
        CheckConstraint(
            "agent_version_digest ~ '^sha256:[0-9a-f]{64}$'", name="digest_format"
        ),
        CheckConstraint("plan_id ~ '^[a-z][a-z0-9_]*$'", name="plan_id_format"),
        # Hợp đồng v1alpha1 chỉ có giá cố định theo run thành công.
        CheckConstraint("price_mode = 'per_successful_run'", name="price_mode_valid"),
        CheckConstraint(
            f"price_amount_minor BETWEEN 1 AND {MAX_AMOUNT_MINOR}",
            name="price_range",
        ),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        CheckConstraint("fee_bps BETWEEN 0 AND 10000", name="fee_bps_range"),
        CheckConstraint(
            "cancel_charge_percent BETWEEN 0 AND 100",
            name="cancel_charge_percent_range",
        ),
        CheckConstraint(
            "jsonb_typeof(disclosures) = 'object'", name="disclosures_object"
        ),
        CheckConstraint("jsonb_typeof(scopes) = 'array'", name="scopes_array"),
        CheckConstraint(f"status IN {RENTAL_STATUSES}", name="status_valid"),
        CheckConstraint(
            f"payment_status IN {PAYMENT_STATUSES}", name="payment_status_valid"
        ),
        CheckConstraint("request_hash ~ '^[0-9a-f]{64}$'", name="request_hash_format"),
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
    # Snapshot của pricingPlans[0] trong manifest: id, mode, currency, amountMinor.
    plan_id: Mapped[str] = mapped_column(String(64))
    price_mode: Mapped[str] = mapped_column(String(32))
    # Tiền luôn là số nguyên theo đơn vị nhỏ nhất (cent), không dùng float.
    price_amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    # Phí sàn theo basis point: 1500 = 15%. Lấy từ configured_fee_bps() lúc thuê.
    fee_bps: Mapped[int] = mapped_column(Integer)
    # BR-21: phần trăm giá thu khi huỷ sau lúc máy developer đã nhận task.
    cancel_charge_percent: Mapped[int] = mapped_column(Integer, server_default="50")
    disclosures: Mapped[dict[str, Any]] = mapped_column(JSONB)
    scopes: Mapped[list[str]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), server_default="active")
    payment_status: Mapped[str] = mapped_column(String(16), server_default="simulated")
    idempotency_key: Mapped[uuid.UUID] = mapped_column(Uuid)
    # sha256 hex của body request đã chuẩn hoá, để nhận ra gửi lại khác nội dung.
    request_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
