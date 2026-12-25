"""Ràng buộc DB của run.runs."""

import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from app.modules.run.models import RUN_STATUSES, Run


def test_run_starts_as_created(session, rental):
    run = Run(
        rental_id=rental.id,
        renter_user_id=rental.renter_user_id,
        idempotency_key="run-1",
    )
    session.add(run)
    session.flush()
    session.refresh(run)
    assert run.status == "created"
    assert run.created_at is not None


@pytest.mark.parametrize("status", RUN_STATUSES)
def test_every_planned_status_is_accepted(session, rental, status):
    session.add(
        Run(
            rental_id=rental.id,
            renter_user_id=rental.renter_user_id,
            idempotency_key="run-1",
            status=status,
        )
    )
    session.flush()


def test_unknown_status_is_rejected(session, rental):
    session.add(
        Run(
            rental_id=rental.id,
            renter_user_id=rental.renter_user_id,
            idempotency_key="run-1",
            status="done",
        )
    )
    with pytest.raises(IntegrityError, match="ck_runs_status_valid"):
        session.flush()


def test_same_idempotency_key_for_renter_is_rejected(session, rental):
    session.add(
        Run(
            rental_id=rental.id,
            renter_user_id=rental.renter_user_id,
            idempotency_key="run-1",
        )
    )
    session.flush()
    session.add(
        Run(
            rental_id=rental.id,
            renter_user_id=rental.renter_user_id,
            idempotency_key="run-1",
        )
    )
    with pytest.raises(IntegrityError, match="uq_runs_renter_user_id_idempotency_key"):
        session.flush()


def test_run_needs_existing_rental(session, renter):
    session.add(
        Run(rental_id=uuid.uuid4(), renter_user_id=renter.id, idempotency_key="run-1")
    )
    with pytest.raises(IntegrityError, match="fk_runs_rental_id_rentals"):
        session.flush()
