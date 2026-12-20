"""Ràng buộc DB của rental.rentals."""

import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from app.modules.identity.models import User
from app.modules.rental.models import Rental


def make_rental(renter, agent_version, **overrides) -> Rental:
    values = {
        "renter_user_id": renter.id,
        "agent_version_id": agent_version.id,
        "agent_version_digest": agent_version.digest,
        "price_amount_minor": 500,
        "currency": "USD",
        "fee_bps": 1500,
        "disclosure_snapshot": {"dataRetentionDaysOnHost": 0},
        "idempotency_key": "key-1",
    }
    return Rental(**(values | overrides))


def test_rental_keeps_snapshot_and_starts_active(session, renter, agent_version):
    rental = make_rental(renter, agent_version)
    session.add(rental)
    session.flush()
    session.refresh(rental)
    assert rental.status == "active"
    assert rental.price_amount_minor == 500
    assert rental.disclosure_snapshot == {"dataRetentionDaysOnHost": 0}
    assert rental.created_at is not None


def test_same_idempotency_key_from_same_renter_is_rejected(
    session, renter, agent_version
):
    session.add(make_rental(renter, agent_version))
    session.flush()
    session.add(make_rental(renter, agent_version))
    with pytest.raises(
        IntegrityError, match="uq_rentals_renter_user_id_idempotency_key"
    ):
        session.flush()


def test_same_idempotency_key_from_other_renter_is_allowed(
    session, renter, agent_version
):
    other = User(
        email="other@example.com",
        password_hash="not-a-real-hash",
        role="end_user",
        display_name="Other",
    )
    session.add_all([other, make_rental(renter, agent_version)])
    session.flush()
    session.add(make_rental(other, agent_version))
    session.flush()


def test_rental_needs_existing_agent_version(session, renter, agent_version):
    session.add(make_rental(renter, agent_version, agent_version_id=uuid.uuid4()))
    with pytest.raises(
        IntegrityError, match="fk_rentals_agent_version_id_agent_versions"
    ):
        session.flush()


@pytest.mark.parametrize(
    ("field", "value", "constraint"),
    [
        ("price_amount_minor", 0, "ck_rentals_price_positive"),
        ("price_amount_minor", -500, "ck_rentals_price_positive"),
        ("currency", "usd", "ck_rentals_currency_format"),
        ("currency", "US", "ck_rentals_currency_format"),
        ("fee_bps", -1, "ck_rentals_fee_bps_range"),
        ("fee_bps", 10001, "ck_rentals_fee_bps_range"),
        ("status", "paused", "ck_rentals_status_valid"),
        ("agent_version_digest", "sha256:abc", "ck_rentals_digest_format"),
    ],
)
def test_invalid_rental_fields_are_rejected(
    session, renter, agent_version, field, value, constraint
):
    session.add(make_rental(renter, agent_version, **{field: value}))
    with pytest.raises(IntegrityError, match=constraint):
        session.flush()
