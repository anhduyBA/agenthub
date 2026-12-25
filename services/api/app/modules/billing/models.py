"""Bảng sổ cái kép của module Billing, nằm trong schema Postgres `billing`.

Khớp `services/api/app/modules/ledger` (logic của Duy) và schema `Posting`,
`LedgerEntry` trong `openapi/agenthub.v1.yaml`. Ví dụ run giá 500 cent, phí 15%:

    hold     payer debit 500, reserved credit 500
    capture  reserved debit 500, developer credit 425, platform credit 75
    release  reserved debit 500, payer credit 500

Người thuê và developer của từng bút toán lấy qua run -> rental -> agent.

Hai quy tắc do trigger trong migration giữ (Alembic autogenerate không thấy trigger):
- Chỉ ghi thêm: mọi UPDATE, DELETE, TRUNCATE trên hai bảng đều bị từ chối.
- Mỗi giao dịch cân bằng (tổng credit bằng tổng debit) theo từng currency, khi commit.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ...db import Base

TRANSACTION_KINDS = ("hold", "capture", "release")
ACCOUNTS = ("payer", "reserved", "developer", "platform")
SIDES = ("debit", "credit")


class LedgerTransaction(Base):
    __tablename__ = "ledger_transactions"
    __table_args__ = (
        # Mỗi run giữ tiền một lần và chốt một lần: capture HOẶC release, không cả hai.
        Index(
            "uq_ledger_transactions_one_hold_per_run",
            "run_id",
            unique=True,
            postgresql_where=text("kind = 'hold'"),
        ),
        Index(
            "uq_ledger_transactions_one_settlement_per_run",
            "run_id",
            unique=True,
            postgresql_where=text("kind IN ('capture', 'release')"),
        ),
        CheckConstraint(f"kind IN {TRANSACTION_KINDS}", name="kind_valid"),
        # Release ghi trạng thái cuối của run (failed, unavailable...); loại khác thì không.
        CheckConstraint(
            "(kind = 'release') = (reason IS NOT NULL)", name="reason_only_for_release"
        ),
        {"schema": "billing"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    kind: Mapped[str] = mapped_column(String(16))
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("run.runs.id"))
    reason: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint(f"account IN {ACCOUNTS}", name="account_valid"),
        CheckConstraint(f"side IN {SIDES}", name="side_valid"),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        CheckConstraint("line >= 1", name="line_positive"),
        UniqueConstraint("transaction_id", "line"),
        {"schema": "billing"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    transaction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("billing.ledger_transactions.id"), index=True
    )
    # Thứ tự dòng trong bút toán (1, 2, 3...): đọc lại đúng thứ tự đã ghi.
    line: Mapped[int] = mapped_column(SmallInteger)
    account: Mapped[str] = mapped_column(String(16))
    side: Mapped[str] = mapped_column(String(6))
    # Luôn dương, đơn vị nhỏ nhất của currency (cent); chiều tiền nằm ở `side`.
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
