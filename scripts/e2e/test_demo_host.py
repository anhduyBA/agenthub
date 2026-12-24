"""Hai chỗ dễ sai của host tạm: quyền file chứa token và huỷ ngay trước khi mở tiến trình."""

import json
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from scripts.e2e import demo_host


@pytest.fixture
def host(tmp_path):
    state = tmp_path / "host.json"
    demo_host.save(
        state, {"host_id": str(uuid4()), "device_token": "x", "seen_runs": []}
    )
    return demo_host.DemoHost("http://localhost", state)


def test_state_file_stays_private_after_a_run(host):
    host.remember("run-1")
    assert json.loads(host.state_path.read_text())["seen_runs"] == ["run-1"]
    if os.name == "posix":
        assert host.state_path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "cancelled,seconds,last", [(True, 60, "run.cancelled"), (False, -1, "run.failed")]
)
def test_cancelled_or_overdue_work_never_starts(
    host, monkeypatch, cancelled, seconds, last
):
    def start(*_):
        pytest.fail("Agent process was started")

    sent = []
    monkeypatch.setattr(demo_host.LocalProcessAdapter, "start", start)
    monkeypatch.setattr(host, "send", lambda kind, *_, **__: sent.append(kind))
    monkeypatch.setattr(host, "confirmed", lambda *_: True)
    deadline = datetime.now(UTC) + timedelta(seconds=seconds)
    offer = {
        "run_id": str(uuid4()),
        "deadline_at": deadline.isoformat(),
        "input": {"text": "x"},
    }
    run = {"offer": offer, "seq": 0, "acks": {}, "cancelled": False}
    host.run = run
    if cancelled:
        host.on_cancel(offer["run_id"])
    host.execute(run)
    assert sent == ["run.accept", "run.started", last]
