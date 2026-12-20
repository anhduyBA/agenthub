"""Bảng của module Run, nằm trong schema Postgres `run`.

Bản tối thiểu để rental và ledger tham chiếu được `run_id`. Lease, deadline,
host và sequence của sự kiện do module Run (Châu) bổ sung sau.
"""

import uuid
from datetime import datetime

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
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

# Trạng thái theo plan mục 3.5.
RUN_STATUSES = (
    "created",
    "offered",
    "accepted",
    "running",
    "succeeded",
    "failed",
    "cancelled",
    "timed_out",
    "unavailable",
    "interrupted",
)


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        UniqueConstraint("rental_id", "idempotency_key"),
        CheckConstraint(f"status IN {RUN_STATUSES}", name="status_valid"),
        {"schema": "run"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    rental_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rental.rentals.id"))
    status: Mapped[str] = mapped_column(String(16), server_default="created")
    idempotency_key: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
