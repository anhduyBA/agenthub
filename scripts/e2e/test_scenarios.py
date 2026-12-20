import copy
from dataclasses import replace
from uuid import uuid4

import httpx
import pytest

from .fake_relay import example, fake_relay
from .scenario1 import check_ledger, check_offer, check_pre_ack, exercise


def test_scenario_1_offline_before_ack():
    with fake_relay() as settings:
        exercise(settings)


@pytest.mark.parametrize(
    "fault",
    [
        "capture",
        "duplicate",
        "amount",
        "account",
        "foreign",
        "currency",
        "self_cancel",
        "wrong_run",
    ],
)
def test_reject_bad_settlement(fault):
    rental = example("rentals/{id}")
    hold = copy.deepcopy(example("ledger")[0])
    release = copy.deepcopy(hold)
    release["kind"] = "release"
    for posting in release["postings"]:
        posting["side"] = "credit" if posting["side"] == "debit" else "debit"
    entries = [hold, release]
    check_ledger(entries, hold["run_id"], rental)
    if fault == "capture":
        release["kind"] = "capture"
    elif fault == "duplicate":
        entries.append(hold)
    elif fault == "amount":
        release["postings"][0]["amount_minor"] -= 1
    elif fault == "account":
        release["postings"][0]["account"] = "developer"
    elif fault == "foreign":
        release["rental_id"] = str(uuid4())
    elif fault == "currency":
        release["currency"] = "HKD"
    elif fault == "wrong_run":
        release["run_id"] = str(uuid4())
    elif fault == "self_cancel":
        for entry in entries:
            entry["postings"][1]["account"] = entry["postings"][0]["account"]
        # Net zero across two distinct accounts, with no transfer between them.
        for posting in release["postings"]:
            posting["account"] = "reserved"
    with pytest.raises(AssertionError):
        check_ledger(entries, hold["run_id"], rental)


@pytest.mark.parametrize(
    "change",
    [
        {"deadline_at": "2026-12-20T08:00:09Z"},
        {"offer_expires_at": "2026-12-20T08:00:11Z"},
        {"offer_expires_at": "2026-12-20T08:00:00Z"},
        {"input": {"text": "other"}},
        {"agent_version_digest": "sha256:" + "0" * 64},
        {"run_id": str(uuid4())},
        {"rental_id": str(uuid4())},
    ],
)
def test_wrong_offer(change):
    rental = example("rentals/{id}")
    run_id = str(uuid4())
    payload = {"input": {"text": "invoice"}}
    offer = dict(
        v=1,
        type="run.offer",
        event_id=str(uuid4()),
        seq=1,
        run_id=run_id,
        lease_id=str(uuid4()),
        rental_id=rental["rental_id"],
        idempotency_key=str(uuid4()),
        sent_at="2026-12-20T08:00:00Z",
        offer_expires_at="2026-12-20T08:00:10Z",
        deadline_at="2026-12-20T08:00:10Z",
        agent_version_digest=rental["digest"],
        input=payload["input"],
        connector_capabilities=[],
    )
    check_offer(offer, run_id, rental, payload)
    with pytest.raises(AssertionError):
        check_offer({**offer, **change}, run_id, rental, payload)


@pytest.mark.parametrize(
    "change",
    [
        {"state": "accepted"},
        {"payment_status": "captured"},
        {"started_at": "2026-12-20T08:00:00Z"},
        {"rental_id": str(uuid4())},
    ],
)
def test_pre_ack_rejects_execution(change):
    row = dict(
        run_id=str(uuid4()),
        rental_id=str(uuid4()),
        started_at=None,
        state="offered",
        payment_status="held",
    )
    check_pre_ack(row, row["run_id"], row["rental_id"])
    with pytest.raises(AssertionError):
        check_pre_ack({**row, **change}, row["run_id"], row["rental_id"])


def test_scenario_1_wrong_session():
    with fake_relay() as settings:
        with httpx.Client(base_url=settings.base_url, trust_env=False) as api:
            assert api.get("/v1/agents").status_code == 200
            assert api.get("/v1/rentals/" + settings.rental_id).status_code == 401
        with pytest.raises(httpx.HTTPStatusError) as exc:
            exercise(replace(settings, renter_token=settings.device_token))
        assert exc.value.response.status_code == 401
        assert exc.value.response.json()["code"] == "unauthorized"


@pytest.mark.skip(reason="TODO Châu broker and Tâm MCP")
def test_scenario_2_drive_grants():
    """Revoke, expire, change folder and deny write with read-only consent."""


@pytest.mark.skip(reason="TODO Tân PSP webhook, reconciliation and payout")
def test_scenario_3_payment_replay():
    """Duplicate, forged and reordered callbacks plus retry of failed payout."""


@pytest.mark.skip(reason="TODO Châu relay/broker and Tâm adapter")
def test_scenario_4_host_abuse():
    """Foreign result, oversized payload, CLI failure, timeout and denied broker URL."""


@pytest.mark.skip(reason="TODO Châu, Tâm and Tân test-mode integration")
def test_scenario_5_full_journey():
    """Publish, rent, configure, run, receipt, commission, refund and dispute."""
