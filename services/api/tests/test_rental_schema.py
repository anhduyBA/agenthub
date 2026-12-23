"""Ràng buộc DB của rental.rentals, theo schema Rental trong OpenAPI."""

import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from app.modules.identity.models import User
from app.modules.rental.models import (
    MAX_AMOUNT_MINOR,
    PAYMENT_STATUSES,
    RENTAL_STATUSES,
    Rental,
)

KEY = uuid.UUID("243b13d2-80bd-40ae-bd27-000000000009")


def make_rental(renter, agent_version, **overrides) -> Rental:
    values = {
        "renter_user_id": renter.id,
        "agent_version_id": agent_version.id,
        "agent_version_digest": agent_version.digest,
        "plan_id": "per_run_v1",
        "price_mode": "per_successful_run",
        "price_amount_minor": 500,
        "currency": "USD",
        "fee_bps": 1500,
        "disclosures": {"developerCanReadTaskData": True, "dataRetentionDaysOnHost": 0},
        "scopes": ["drive.readonly"],
        "idempotency_key": KEY,
        "request_hash": "a" * 64,
    }
    return Rental(**(values | overrides))


def test_rental_keeps_snapshot_and_starts_active(session, renter, agent_version):
    rental = make_rental(renter, agent_version)
    session.add(rental)
    session.flush()
    session.refresh(rental)
    assert rental.status == "active"
    assert rental.payment_status == "simulated"
    assert rental.price_amount_minor == 500
    assert rental.scopes == ["drive.readonly"]
    assert rental.disclosures["developerCanReadTaskData"] is True
    assert rental.created_at is not None


@pytest.mark.parametrize("status", RENTAL_STATUSES)
def test_every_contract_status_is_accepted(session, renter, agent_version, status):
    session.add(make_rental(renter, agent_version, status=status))
    session.flush()


@pytest.mark.parametrize("payment_status", PAYMENT_STATUSES)
def test_every_contract_payment_status_is_accepted(
    session, renter, agent_version, payment_status
):
    session.add(make_rental(renter, agent_version, payment_status=payment_status))
    session.flush()


def test_largest_contract_price_is_accepted(session, renter, agent_version):
    session.add(make_rental(renter, agent_version, price_amount_minor=MAX_AMOUNT_MINOR))
    session.flush()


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
        ("price_amount_minor", 0, "ck_rentals_price_range"),
        ("price_amount_minor", MAX_AMOUNT_MINOR + 1, "ck_rentals_price_range"),
        ("currency", "usd", "ck_rentals_currency_format"),
        ("currency", "US", "ck_rentals_currency_format"),
        ("fee_bps", -1, "ck_rentals_fee_bps_range"),
        ("fee_bps", 10001, "ck_rentals_fee_bps_range"),
        ("plan_id", "Per-Run", "ck_rentals_plan_id_format"),
        ("price_mode", "active_minute", "ck_rentals_price_mode_valid"),
        ("disclosures", ["developerCanReadTaskData"], "ck_rentals_disclosures_object"),
        ("scopes", {"drive": "readonly"}, "ck_rentals_scopes_array"),
        ("status", "ended", "ck_rentals_status_valid"),
        ("payment_status", "paid", "ck_rentals_payment_status_valid"),
        ("request_hash", "not-a-hash", "ck_rentals_request_hash_format"),
        ("agent_version_digest", "sha256:abc", "ck_rentals_digest_format"),
    ],
)
def test_invalid_rental_fields_are_rejected(
    session, renter, agent_version, field, value, constraint
):
    session.add(make_rental(renter, agent_version, **{field: value}))
    with pytest.raises(IntegrityError, match=constraint):
        session.flush()
