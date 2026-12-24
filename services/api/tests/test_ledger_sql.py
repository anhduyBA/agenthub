"""Ledger của Duy chạy trên Postgres qua SqlRepository.

Phần đầu lặp lại các kịch bản của tests/test_ledger.py (vốn chạy trên MemoryRepository)
để chứng minh hai repository cư xử giống nhau. Phần sau là các quy tắc riêng của SQL.
"""

import json
import random
from dataclasses import replace
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text

from app.modules.billing.models import LedgerEntry, LedgerTransaction
from app.modules.billing.repository import SqlRepository
from app.modules.identity.models import User
from app.modules.ledger import (
    Earnings,
    Entry,
    Ledger,
    LedgerConflict,
    RentalSnapshot,
    on_run_state,
)
from app.modules.ledger.domain import Posting
from app.modules.registry.models import Agent, AgentVersion
from app.modules.rental.models import Rental
from app.modules.run.models import Run


@pytest.fixture(autouse=True)
def balanced(session):
    yield
    # Trigger cân bằng chỉ chạy lúc commit; test không commit nên ép chạy khi kết thúc.
    session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


@pytest.fixture
def book(session):
    """Dựng user, agent, version, rental và run khớp một RentalSnapshot; trả run_id."""

    def book(terms: RentalSnapshot, run_id: UUID | None = None) -> UUID:
        for user_id, role in [
            (terms.renter_user_id, "end_user"),
            (terms.developer_user_id, "developer"),
        ]:
            if session.get(User, user_id) is None:
                session.add(
                    User(
                        id=user_id,
                        email=f"{user_id}@test.local",
                        password_hash="unused",
                        role=role,
                        display_name="Test",
                    )
                )
        if session.get(Rental, terms.rental_id) is None:
            agent = Agent(
                developer_user_id=terms.developer_user_id,
                slug=f"a{uuid4().hex}",
                idempotency_key=uuid4(),
            )
            session.add(agent)
            session.flush()
            version = AgentVersion(
                agent_id=agent.id,
                version="1.0.0",
                digest=f"sha256:{uuid4().hex}{uuid4().hex}",
                manifest={},
                status="approved",
                idempotency_key=uuid4(),
            )
            session.add(version)
            session.flush()
            session.add(
                Rental(
                    id=terms.rental_id,
                    renter_user_id=terms.renter_user_id,
                    agent_version_id=version.id,
                    agent_version_digest=version.digest,
                    plan_id="per_run_v1",
                    price_mode="per_successful_run",
                    price_amount_minor=terms.amount_minor,
                    currency=terms.currency,
                    fee_bps=terms.fee_bps,
                    disclosures={},
                    scopes=[],
                    idempotency_key=uuid4(),
                    request_hash="0" * 64,
                )
            )
        run = Run(
            id=run_id or uuid4(),
            rental_id=terms.rental_id,
            renter_user_id=terms.renter_user_id,
            idempotency_key=str(uuid4()),
        )
        session.add(run)
        session.flush()
        return run.id

    return book


@pytest.fixture
def repo(session):
    return SqlRepository(session)


@pytest.fixture
def ledger(repo):
    return Ledger(repo)


@pytest.fixture
def terms():
    return RentalSnapshot(uuid4(), uuid4(), uuid4(), "USD", 500, 1500)


# --- Kịch bản giống tests/test_ledger.py ---


@pytest.mark.parametrize(
    "gross,bps,fee",
    [
        (1, 1500, 0),
        (1, 5000, 1),
        (3, 1500, 0),
        (5, 1500, 1),
        (501, 1500, 75),
        (503, 0, 0),
        (503, 10000, 503),
        (2**53 - 1, 5000, 2**52),
    ],
)
def test_capture(ledger, book, terms, gross, bps, fee):
    rental = replace(terms, amount_minor=gross, fee_bps=bps)
    run = book(rental)
    hold = ledger.hold(run, rental)
    assert ledger.balance("reserved", "USD") == gross
    capture = ledger.capture(run)
    assert ledger.hold(run, rental) == hold
    assert ledger.capture(run) == capture
    with pytest.raises(LedgerConflict):
        ledger.release(run, "cancelled")
    assert ledger.journal(run) == (hold, capture)
    assert ledger.balance("reserved", "USD") == 0
    assert ledger.balance("platform", "USD") == fee
    assert ledger.balance("developer", "USD", terms.developer_user_id) == gross - fee
    assert ledger.balance("payer", "USD", terms.renter_user_id) == -gross
    assert ledger.earnings(terms.developer_user_id) == [
        Earnings("USD", gross, fee, gross - fee)
    ]


def test_conflicts_and_release_retries(ledger, book, terms):
    run = book(terms)
    with pytest.raises(LedgerConflict):
        ledger.capture(run)
    with pytest.raises(LedgerConflict):
        ledger.release(run, "failed")
    assert ledger.journal(run) == ()
    hold = ledger.hold(run, terms)
    with pytest.raises(LedgerConflict):
        ledger.hold(run, replace(terms, developer_user_id=uuid4()))
    with pytest.raises(LedgerConflict):
        ledger.hold(run, replace(terms, fee_bps=0))
    release = ledger.release(run, "failed")
    assert ledger.release(run, "failed") == release
    with pytest.raises(LedgerConflict):
        ledger.release(run, "cancelled")
    with pytest.raises(LedgerConflict):
        ledger.capture(run)
    assert ledger.journal(run) == (hold, release)
    assert ledger.balance("payer", "USD", terms.renter_user_id) == 0
    assert ledger.earnings(terms.developer_user_id) == []


def test_run_graph(ledger, book, terms):
    path = (
        Path(__file__).resolve().parents[3]
        / "packages/contracts/run-state.v1.schema.json"
    )
    graph = json.loads(path.read_text(encoding="utf8"))

    def paths(state):
        if state not in graph["x-transitions"]:
            yield [state]
        else:
            for target in graph["x-transitions"][state]:
                for rest in paths(target):
                    yield [state, *rest]

    for start, *intermediates, state in paths("created"):
        run = book(terms)
        on_run_state(ledger, run, start, terms)
        for intermediate in intermediates:
            assert on_run_state(ledger, run, intermediate) is None
        assert len(ledger.journal(run)) == 1
        outcome = on_run_state(ledger, run, state)
        assert outcome.kind == ("capture" if state == "succeeded" else "release")
        assert outcome == on_run_state(ledger, run, state)
        assert len(ledger.journal(run)) == 2


def test_earnings_by_developer_and_currency(ledger, book, terms):
    other = replace(
        terms, rental_id=uuid4(), developer_user_id=uuid4(), amount_minor=100
    )
    hkd = replace(terms, rental_id=uuid4(), currency="HKD")
    for rental, state in [
        (other, "succeeded"),
        (terms, "succeeded"),
        (terms, "failed"),
        (terms, "succeeded"),
        (terms, "offered"),
        (hkd, "succeeded"),
    ]:
        run = book(rental)
        ledger.hold(run, rental)
        on_run_state(ledger, run, state)
    assert ledger.earnings(terms.developer_user_id) == [
        Earnings("HKD", 500, 75, 425),
        Earnings("USD", 1000, 150, 850),
    ]
    assert ledger.earnings(other.developer_user_id) == [Earnings("USD", 100, 15, 85)]
    assert ledger.earnings(uuid4()) == []


def test_random_sequences_conserve_money(ledger, book, terms):
    rng = random.Random(417)
    runs = {}
    for i in range(1, 31):
        rental = replace(
            terms,
            rental_id=UUID(int=i + 100),
            amount_minor=rng.randint(1, 2**53 - 1),
            fee_bps=rng.randint(0, 10000),
        )
        runs[book(rental, UUID(int=i))] = rental
    model = {run: [] for run in runs}
    for _ in range(500):
        run = rng.choice(list(runs))
        op = rng.choice(["hold", "capture", "release"])
        expected = model[run]
        try:
            if op == "hold":
                ledger.hold(run, runs[run])
            elif op == "release":
                ledger.release(run, "failed")
            else:
                ledger.capture(run)
        except LedgerConflict:
            assert op != "hold" and op not in expected and len(expected) != 1
        else:
            if op not in expected:
                assert (op == "hold" and not expected) or (
                    op != "hold" and expected == ["hold"]
                )
                expected.append(op)
        assert [e.kind for e in ledger.journal(run)] == expected
    held = sum(runs[run].amount_minor for run, ops in model.items() if ops == ["hold"])
    assert ledger.balance("reserved", "USD") == held


# --- Quy tắc riêng của SQL ---


def test_journal_reads_back_from_the_database(session, ledger, book, terms):
    run = book(terms)
    written = (ledger.hold(run, terms), ledger.capture(run))
    session.expire_all()

    # Repository mới, đọc lại từ DB: đúng bút toán, đúng thứ tự dòng.
    assert Ledger(SqlRepository(session)).journal(run) == written
    rows = session.execute(
        select(LedgerEntry.line, LedgerEntry.account, LedgerEntry.currency)
        .join(LedgerTransaction)
        .where(LedgerTransaction.kind == "capture")
        .order_by(LedgerEntry.line)
    ).all()
    assert rows == [
        (1, "reserved", "USD"),
        (2, "developer", "USD"),
        (3, "platform", "USD"),
    ]


@pytest.mark.parametrize(
    "change", [{"amount_minor": 499}, {"fee_bps": 0}, {"renter_user_id": uuid4()}]
)
def test_hold_terms_must_match_the_rental(ledger, book, terms, change):
    run = book(terms)

    with pytest.raises(ValueError, match="match the run's rental"):
        ledger.hold(run, replace(terms, **change))
    assert ledger.journal(run) == ()


def test_hold_needs_a_known_run(ledger, terms):
    with pytest.raises(ValueError, match="match the run's rental"):
        ledger.hold(uuid4(), terms)


def test_storage_refuses_settlement_without_hold(repo, book, terms):
    run = book(terms)
    capture = Entry(
        run,
        terms,
        "capture",
        (Posting("reserved", "debit", 500), Posting("platform", "credit", 500)),
    )

    with pytest.raises(ValueError, match="requires a matching hold"):
        repo.append_once(capture)


@pytest.mark.parametrize("late", ["capture", "release"])
def test_racing_settlement_returns_the_winner(
    session, repo, ledger, book, terms, monkeypatch, late
):
    run = book(terms)
    ledger.hold(run, terms)
    winner = ledger.capture(run)

    # Giả lập request song song: lần kiểm tra đầu chưa thấy bút toán chốt đã ghi.
    lookup = repo._slot
    calls = []

    def racing_slot(run_id, kind):
        calls.append(kind)
        return None if len(calls) == 1 else lookup(run_id, kind)

    monkeypatch.setattr(repo, "_slot", racing_slot)
    if late == "capture":
        assert ledger.capture(run) == winner
    else:
        with pytest.raises(LedgerConflict):
            ledger.release(run, "cancelled")
    monkeypatch.undo()

    # INSERT bị index unique chặn; savepoint chỉ huỷ phần đó, transaction vẫn dùng tiếp.
    assert [entry.kind for entry in ledger.journal(run)] == ["hold", "capture"]
    assert ledger.balance("reserved", "USD") == 0
