"""Bảng của module Run, nằm trong schema Postgres `run`.

Một run gắn với đúng một phiên WSS (`host_session_id`): mất phiên thì run kết thúc,
không chuyển sang phiên khác. Input của người thuê không lưu ở đây, chỉ lưu băm request.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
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
ACTIVE_STATUSES = ("offered", "accepted", "running")
PAYMENT_STATUSES = ("pending", "held", "captured", "released", "declined")


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        # POST /v1/runs: Idempotency-Key tính theo người gọi, không theo rental.
        UniqueConstraint("renter_user_id", "idempotency_key"),
        CheckConstraint(f"status IN {RUN_STATUSES}", name="status_valid"),
        CheckConstraint(
            f"payment_status IN {PAYMENT_STATUSES}", name="payment_status_valid"
        ),
        Index(
            "ix_runs_active_host",
            "host_id",
            postgresql_where=text(f"status IN {ACTIVE_STATUSES}"),
        ),
        {"schema": "run"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    rental_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rental.rentals.id"))
    renter_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("identity.users.id"))
    status: Mapped[str] = mapped_column(String(16), server_default="created")
    payment_status: Mapped[str] = mapped_column(String(16), server_default="pending")
    idempotency_key: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # sha256 của body đã chuẩn hoá và response 202 ban đầu, để trả lại khi gửi lặp.
    request_hash: Mapped[str | None] = mapped_column(String(64))
    response: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    agent_version_digest: Mapped[str | None] = mapped_column(String(71))
    host_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("host.hosts.id"))
    host_session_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    lease_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    offer_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Seq cuối đã nhận từ host và seq cuối relay đã cấp cho run này.
    host_seq: Mapped[int] = mapped_column(Integer, server_default="0")
    relay_seq: Mapped[int] = mapped_column(Integer, server_default="0")

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    progress: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(String(32))


class RunEvent(Base):
    """Snapshot đã công bố cho người thuê, phát lại qua SSE theo `seq`."""

    __tablename__ = "run_events"
    __table_args__ = {"schema": "run"}

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("run.runs.id"), primary_key=True
    )
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)


class HostEvent(Base):
    """Khung run.* của host đã commit, để gửi lặp thì trả lại đúng ACK cũ."""

    __tablename__ = "host_events"
    __table_args__ = {"schema": "run"}

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("run.runs.id"), primary_key=True
    )
    event_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    frame_hash: Mapped[str] = mapped_column(String(64))
    ack: Mapped[dict[str, Any]] = mapped_column(JSONB)
