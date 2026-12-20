import copy

import pytest

from .fake_relay import example, fake_relay
from .scenario1 import check_ledger, exercise


def test_scenario_1_offline_before_ack():
    with fake_relay() as settings:
        exercise(settings)


@pytest.mark.parametrize(
    "fault", ["capture", "duplicate", "amount", "account", "foreign"]
)
def test_reject_bad_settlement(fault):
    rental = example("rentals/{id}")
    hold = example("ledger")[0]
    release = copy.deepcopy(hold)
    release["kind"] = "release"
    for posting in release["postings"]:
        posting["side"] = "credit" if posting["side"] == "debit" else "debit"
    entries = [hold, release]
    if fault == "capture":
        release["kind"] = "capture"
    elif fault == "duplicate":
        entries.append(hold)
    elif fault == "amount":
        release["postings"][0]["amount_minor"] -= 1
    elif fault == "account":
        release["postings"][0]["account"] = "developer"
    elif fault == "foreign":
        release["rental_id"] = "other"
    with pytest.raises(AssertionError):
        check_ledger(entries, hold["run_id"], rental)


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
