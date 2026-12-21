"""Bảng sổ cái kép của module Billing, nằm trong schema Postgres `billing`.

Mỗi lần tiền di chuyển ghi một giao dịch gồm các bút toán có dấu, tổng bằng 0.
Ví dụ run giá 500 cent, phí sàn 15%:

    hold     held +500, renter_payment -500
    capture  held -500, developer_payable +425, platform_revenue +75
    release  held -500, renter_payment +500

Hai quy tắc do trigger trong migration giữ (Alembic autogenerate không thấy trigger):
- Chỉ ghi thêm: mọi UPDATE, DELETE, TRUNCATE trên hai bảng đều bị từ chối.
- Mỗi giao dịch cân bằng theo từng currency, kiểm tra khi commit.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

TRANSACTION_KINDS = ("hold", "capture", "release")
ACCOUNTS = ("renter_payment", "held", "developer_payable", "platform_revenue")


class LedgerTransaction(Base):
    __tablename__ = "ledger_transactions"
    __table_args__ = (
        # Mỗi run có tối đa một hold, một capture, một release: gọi lặp không
        # thể giữ hoặc thu tiền hai lần.
        UniqueConstraint("run_id", "kind"),
        CheckConstraint(f"kind IN {TRANSACTION_KINDS}", name="kind_valid"),
        {"schema": "billing"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    kind: Mapped[str] = mapped_column(String(16))
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("run.runs.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint(f"account IN {ACCOUNTS}", name="account_valid"),
        CheckConstraint("amount_minor <> 0", name="amount_not_zero"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        {"schema": "billing"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    transaction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("billing.ledger_transactions.id"), index=True
    )
    account: Mapped[str] = mapped_column(String(32))
    # Có dấu, đơn vị nhỏ nhất của currency (cent).
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
