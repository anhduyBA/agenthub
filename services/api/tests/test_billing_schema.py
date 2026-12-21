"""Ràng buộc DB của sổ cái billing.ledger_transactions và billing.ledger_entries."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.modules.billing.models import LedgerEntry, LedgerTransaction

HOLD = [("held", 500), ("renter_payment", -500)]
CAPTURE = [("held", -500), ("developer_payable", 425), ("platform_revenue", 75)]


def post(session, run, kind, entries, currency="USD") -> LedgerTransaction:
    transaction = LedgerTransaction(run_id=run.id, kind=kind)
    session.add(transaction)
    session.flush()
    session.add_all(
        LedgerEntry(
            transaction_id=transaction.id,
            account=account,
            amount_minor=amount,
            currency=currency,
        )
        for account, amount in entries
    )
    session.flush()
    return transaction


def check_balance_now(session):
    # Kiểm tra cân bằng chạy lúc commit; test không commit nên ép chạy ngay.
    session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def test_hold_then_capture_balances(session, run):
    post(session, run, "hold", HOLD)
    post(session, run, "capture", CAPTURE)
    check_balance_now(session)


def test_unbalanced_transaction_is_rejected(session, run):
    post(session, run, "hold", [("held", 500), ("renter_payment", -400)])
    with pytest.raises(IntegrityError, match="does not balance"):
        check_balance_now(session)


def test_transaction_must_balance_per_currency(session, run):
    transaction = post(session, run, "hold", [("held", 500)], currency="USD")
    session.add(
        LedgerEntry(
            transaction_id=transaction.id,
            account="renter_payment",
            amount_minor=-500,
            currency="EUR",
        )
    )
    session.flush()
    with pytest.raises(IntegrityError, match="does not balance"):
        check_balance_now(session)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE billing.ledger_entries SET amount_minor = 1",
        "DELETE FROM billing.ledger_entries",
        "TRUNCATE billing.ledger_entries",
        "UPDATE billing.ledger_transactions SET kind = 'release'",
        "DELETE FROM billing.ledger_transactions",
    ],
)
def test_ledger_is_append_only(session, run, statement):
    post(session, run, "hold", HOLD)
    # Chạy xong kiểm tra cân bằng đang chờ, nếu không TRUNCATE bị Postgres chặn vì
    # "pending trigger events" trước khi tới trigger append-only.
    check_balance_now(session)
    with pytest.raises(DBAPIError, match="append-only"):
        session.execute(text(statement))


def test_same_kind_twice_for_run_is_rejected(session, run):
    post(session, run, "hold", HOLD)
    with pytest.raises(IntegrityError, match="uq_ledger_transactions_run_id_kind"):
        post(session, run, "hold", HOLD)


def test_transaction_needs_existing_run(session):
    session.add(LedgerTransaction(run_id=uuid.uuid4(), kind="hold"))
    with pytest.raises(IntegrityError, match="fk_ledger_transactions_run_id_runs"):
        session.flush()


def test_unknown_kind_is_rejected(session, run):
    session.add(LedgerTransaction(run_id=run.id, kind="refund"))
    with pytest.raises(IntegrityError, match="ck_ledger_transactions_kind_valid"):
        session.flush()


@pytest.mark.parametrize(
    ("field", "value", "constraint"),
    [
        ("account", "wallet", "ck_ledger_entries_account_valid"),
        ("amount_minor", 0, "ck_ledger_entries_amount_not_zero"),
        ("currency", "usd", "ck_ledger_entries_currency_format"),
    ],
)
def test_invalid_entry_fields_are_rejected(session, run, field, value, constraint):
    transaction = post(session, run, "hold", [])
    values = {"account": "held", "amount_minor": 500, "currency": "USD"}
    session.add(LedgerEntry(transaction_id=transaction.id, **(values | {field: value})))
    with pytest.raises(IntegrityError, match=constraint):
        session.flush()
