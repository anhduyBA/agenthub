import json
import random
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from uuid import UUID, uuid4

import pytest

from services.api.app.modules.ledger import (
    Earnings,
    Ledger,
    LedgerConflict,
    MemoryRepository,
    RentalSnapshot,
    configured_fee_bps,
    on_run_state,
)


@pytest.fixture
def ledger():
    return Ledger(MemoryRepository())


@pytest.fixture
def terms():
    return RentalSnapshot(uuid4(), uuid4(), uuid4(), "USD", 500, 1500)


@pytest.mark.parametrize(
    "amount,percent,kind,gross,fee",
    [
        (500, 50, "capture", 250, 38),
        (1, 25, "release", 0, 0),
        (1, 50, "capture", 1, 0),
        (500, 0, "release", 0, 0),
    ],
)
def test_cancellation_charge_rounds_half_up_without_a_minimum(
    ledger, terms, amount, percent, kind, gross, fee
):
    run = uuid4()
    ledger.hold(run, replace(terms, amount_minor=amount))
    for _ in range(2):
        entry = on_run_state(ledger, run, "cancelled", cancel_charge_percent=percent)
        assert entry.kind == kind
    assert ledger.balance("payer", "USD", terms.renter_user_id) == -gross
    assert ledger.balance("platform", "USD") == fee
    assert ledger.balance("reserved", "USD") == 0


def test_config_frozen_at_rental(monkeypatch, ledger, terms):
    monkeypatch.delenv("AGENTHUB_FEE_BPS", raising=False)
    assert configured_fee_bps() == 1500
    monkeypatch.setenv("AGENTHUB_FEE_BPS", "250")
    rental = {
        "rental_id": str(terms.rental_id),
        "price": {"currency": "USD", "amountMinor": 500},
        "fee_bps": configured_fee_bps(),
    }
    snapshot = RentalSnapshot.from_rental(
        rental,
        renter_user_id=terms.renter_user_id,
        developer_user_id=terms.developer_user_id,
    )
    monkeypatch.setenv("AGENTHUB_FEE_BPS", "10001")
    with pytest.raises(ValueError):
        configured_fee_bps()
    rental["price"]["amountMinor"] = 900
    run = uuid4()
    ledger.hold(run, snapshot)
    ledger.capture(run)
    assert ledger.earnings(terms.developer_user_id) == [Earnings("USD", 500, 13, 487)]


@pytest.mark.parametrize(
    "field,value",
    [
        ("amount_minor", 0),
        ("amount_minor", -1),
        ("amount_minor", 1.0),
        ("amount_minor", True),
        ("amount_minor", 2**53),
        ("fee_bps", -1),
        ("fee_bps", 10001),
        ("fee_bps", 1500.0),
        ("fee_bps", False),
        ("currency", "usd"),
        ("currency", "US"),
        ("developer_user_id", "invalid"),
    ],
)
def test_invalid_terms(terms, field, value):
    with pytest.raises(ValueError):
        replace(terms, **{field: value})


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
def test_capture(ledger, terms, gross, bps, fee):
    run = uuid4()
    rental = replace(terms, amount_minor=gross, fee_bps=bps)
    hold = ledger.hold(run, rental)
    assert ledger.balance("reserved", "USD") == gross
    capture = ledger.capture(run)
    assert ledger.hold(run, rental) == hold
    assert ledger.capture(run) == capture
    with pytest.raises(LedgerConflict):
        ledger.release(run, "cancelled")
    assert ledger.journal(run) == (hold, capture)
    assert all(p.amount_minor > 0 for p in capture.postings)
    assert ledger.balance("reserved", "USD") == 0
    assert ledger.balance("platform", "USD") == fee
    assert ledger.balance("developer", "USD", terms.developer_user_id) == gross - fee
    assert ledger.balance("payer", "USD", terms.renter_user_id) == -gross
    assert ledger.earnings(terms.developer_user_id) == [
        Earnings("USD", gross, fee, gross - fee)
    ]


def test_conflicts_and_release_retries(ledger, terms):
    run = uuid4()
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


def test_run_graph(ledger, terms):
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
        run = uuid4()
        on_run_state(ledger, run, start, terms)
        for intermediate in intermediates:
            assert on_run_state(ledger, run, intermediate) is None
        assert len(ledger.journal(run)) == 1
        outcome = on_run_state(ledger, run, state)
        assert outcome.kind == ("capture" if state == "succeeded" else "release")
        assert outcome == on_run_state(ledger, run, state)
        assert len(ledger.journal(run)) == 2
    with pytest.raises(ValueError):
        on_run_state(ledger, uuid4(), "unknown")
    with pytest.raises(ValueError):
        on_run_state(ledger, uuid4(), "created")


@pytest.mark.parametrize("mixed", [False, True])
def test_settlement_race(terms, mixed):
    repo = MemoryRepository()
    run = uuid4()
    ledger = Ledger(repo)
    ledger.hold(run, terms)
    barrier = Barrier(12, timeout=10)

    def settle(i):
        worker = Ledger(repo)
        barrier.wait()
        try:
            if mixed and i % 2:
                return worker.release(run, "cancelled")
            return worker.capture(run)
        except LedgerConflict:
            return None

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(settle, range(12)))
    hold, winner = ledger.journal(run)
    assert hold.kind == "hold"
    assert results.count(winner) == (6 if mixed else 12)
    assert results.count(None) == (6 if mixed else 0)
    assert ledger.balance("reserved", "USD") == 0
    assert ledger.balance("platform", "USD") == (75 if winner.kind == "capture" else 0)


def test_earnings_by_developer_and_currency(ledger, terms):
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
        run = uuid4()
        ledger.hold(run, rental)
        on_run_state(ledger, run, state)
    assert ledger.earnings(terms.developer_user_id) == [
        Earnings("HKD", 500, 75, 425),
        Earnings("USD", 1000, 150, 850),
    ]
    assert ledger.earnings(other.developer_user_id) == [Earnings("USD", 100, 15, 85)]
    assert ledger.earnings(uuid4()) == []


def test_random_sequences_conserve_money(ledger, terms):
    rng = random.Random(417)
    runs = {
        UUID(int=i): replace(
            terms,
            rental_id=UUID(int=i + 100),
            amount_minor=rng.randint(1, 2**53 - 1),
            fee_bps=rng.randint(0, 10000),
        )
        for i in range(1, 81)
    }
    model = {run: [] for run in runs}
    for _ in range(2000):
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
        journal = ledger.journal(run)
        assert [e.kind for e in journal] == expected
        for entry in journal:
            debits = sum(p.amount_minor for p in entry.postings if p.side == "debit")
            credits = sum(p.amount_minor for p in entry.postings if p.side == "credit")
            assert debits == credits == runs[run].amount_minor
    assert ledger.balance("reserved", "USD") == sum(
        runs[run].amount_minor for run, ops in model.items() if ops == ["hold"]
    )
    assert (
        ledger.balance("payer", "USD", terms.renter_user_id)
        + ledger.balance("reserved", "USD")
        + ledger.balance("developer", "USD", terms.developer_user_id)
        + ledger.balance("platform", "USD")
    ) == 0
