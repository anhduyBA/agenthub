"""Cửa công khai của Rental cho Run API: kiểm tra rental trước khi giữ tiền và tạo run."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from ..ledger import RentalSnapshot
from ..registry.versions import approved_version, version_owners, versions_of
from ..review.store import ReviewError
from .models import Rental


@dataclass(frozen=True)
class RunnableRental:
    # Truyền thẳng vào Ledger.hold(run_id, terms): giá và fee_bps đã chốt lúc thuê.
    terms: RentalSnapshot
    # Digest của version đã chốt, gửi kèm run.offer.
    digest: str
    # inputSchema của đúng version đã chốt, để kiểm tra input trước khi giữ tiền.
    input_schema: dict[str, Any]
    timeout_seconds: int
    max_concurrent_runs: int


def rental_for_run(
    db: Session, rental_id: UUID, renter_user_id: UUID
) -> RunnableRental:
    """Rental của người gọi, còn active và version vẫn được duyệt; ngược lại ReviewError."""
    rental = db.get(Rental, rental_id)
    if rental is None or rental.renter_user_id != renter_user_id:
        raise ReviewError(404, "not_found", "Rental not found")
    if rental.status != "active":
        raise ReviewError(409, "conflict", "Rental is not active")
    version = approved_version(db, rental.agent_version_id)
    if version is None:
        raise ReviewError(409, "conflict", "Agent version is no longer available")
    return RunnableRental(
        terms=RentalSnapshot(
            rental_id=rental.id,
            renter_user_id=rental.renter_user_id,
            developer_user_id=version.developer_user_id,
            currency=rental.currency,
            amount_minor=rental.price_amount_minor,
            fee_bps=rental.fee_bps,
        ),
        digest=rental.agent_version_digest,
        input_schema=version.input_schema,
        timeout_seconds=version.timeout_seconds,
        max_concurrent_runs=version.max_concurrent_runs,
    )


def rental_terms(db: Session, rental_ids: Iterable[UUID]) -> dict[UUID, RentalSnapshot]:
    """Điều khoản tiền đã chốt của từng rental, kể cả rental đã hết hạn hay bị thu hồi."""
    rentals = db.scalars(select(Rental).where(Rental.id.in_(set(rental_ids)))).all()
    owners = version_owners(db, {rental.agent_version_id for rental in rentals})
    return {
        rental.id: RentalSnapshot(
            rental_id=rental.id,
            renter_user_id=rental.renter_user_id,
            developer_user_id=owners[rental.agent_version_id],
            currency=rental.currency,
            amount_minor=rental.price_amount_minor,
            fee_bps=rental.fee_bps,
        )
        for rental in rentals
    }


def rentals_sold_by(developer_user_id: UUID) -> Select:
    """Subquery id mọi rental trên agent của một developer."""
    return select(Rental.id).where(
        Rental.agent_version_id.in_(versions_of(developer_user_id))
    )


def cancel_charge_percent(db: Session, rental_id: UUID) -> int:
    """Phần trăm giá thu khi huỷ sau lúc máy đã nhận task (BR-21), chốt lúc thuê."""
    return db.scalars(
        select(Rental.cancel_charge_percent).where(Rental.id == rental_id)
    ).one()
