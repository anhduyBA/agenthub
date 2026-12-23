"""Ràng buộc DB của sổ cái billing.ledger_transactions và billing.ledger_entries.

Bút toán dùng cùng tên tài khoản và quy tắc với `app.modules.ledger` của Duy.
"""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.modules.billing.models import LedgerEntry, LedgerTransaction

HOLD = [("payer", "debit", 500), ("reserved", "credit", 500)]
CAPTURE = [
    ("reserved", "debit", 500),
    ("developer", "credit", 425),
    ("platform", "credit", 75),
]
RELEASE = [("reserved", "debit", 500), ("payer", "credit", 500)]


def post(session, run, kind, postings, currency="USD", reason=None):
    transaction = LedgerTransaction(run_id=run.id, kind=kind, reason=reason)
    session.add(transaction)
    session.flush()
    session.add_all(
        LedgerEntry(
            transaction_id=transaction.id,
            line=line,
            account=account,
            side=side,
            amount_minor=amount,
            currency=currency,
        )
        for line, (account, side, amount) in enumerate(postings, start=1)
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


def test_hold_then_release_with_reason_balances(session, run):
    post(session, run, "hold", HOLD)
    post(session, run, "release", RELEASE, reason="unavailable")
    check_balance_now(session)


def test_unbalanced_transaction_is_rejected(session, run):
    post(session, run, "hold", [("payer", "debit", 500), ("reserved", "credit", 400)])
    with pytest.raises(IntegrityError, match="does not balance"):
        check_balance_now(session)


def test_transaction_must_balance_per_currency(session, run):
    transaction = post(session, run, "hold", [("payer", "debit", 500)])
    session.add(
        LedgerEntry(
            transaction_id=transaction.id,
            line=2,
            account="reserved",
            side="credit",
            amount_minor=500,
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


def test_second_hold_for_run_is_rejected(session, run):
    post(session, run, "hold", HOLD)
    with pytest.raises(IntegrityError, match="uq_ledger_transactions_one_hold_per_run"):
        post(session, run, "hold", HOLD)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (("capture", CAPTURE, None), ("release", RELEASE, "failed")),
        (("release", RELEASE, "failed"), ("capture", CAPTURE, None)),
        (("capture", CAPTURE, None), ("capture", CAPTURE, None)),
    ],
)
def test_run_is_settled_only_once(session, run, first, second):
    post(session, run, "hold", HOLD)
    kind, postings, reason = first
    post(session, run, kind, postings, reason=reason)
    kind, postings, reason = second
    with pytest.raises(
        IntegrityError, match="uq_ledger_transactions_one_settlement_per_run"
    ):
        post(session, run, kind, postings, reason=reason)


@pytest.mark.parametrize(("kind", "reason"), [("release", None), ("capture", "failed")])
def test_reason_only_on_release(session, run, kind, reason):
    session.add(LedgerTransaction(run_id=run.id, kind=kind, reason=reason))
    with pytest.raises(
        IntegrityError, match="ck_ledger_transactions_reason_only_for_release"
    ):
        session.flush()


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
        ("side", "plus", "ck_ledger_entries_side_valid"),
        ("amount_minor", 0, "ck_ledger_entries_amount_positive"),
        ("amount_minor", -500, "ck_ledger_entries_amount_positive"),
        ("currency", "usd", "ck_ledger_entries_currency_format"),
        ("line", 0, "ck_ledger_entries_line_positive"),
    ],
)
def test_invalid_entry_fields_are_rejected(session, run, field, value, constraint):
    transaction = post(session, run, "hold", [])
    values = {"line": 1, "account": "reserved", "side": "credit", "amount_minor": 500}
    values = values | {"currency": "USD", field: value}
    session.add(LedgerEntry(transaction_id=transaction.id, **values))
    with pytest.raises(IntegrityError, match=constraint):
        session.flush()


def test_line_numbers_are_unique_per_transaction(session, run):
    transaction = post(session, run, "hold", HOLD)
    session.add(
        LedgerEntry(
            transaction_id=transaction.id,
            line=1,
            account="payer",
            side="debit",
            amount_minor=1,
            currency="USD",
        )
    )
    with pytest.raises(IntegrityError, match="uq_ledger_entries_transaction_id_line"):
        session.flush()
