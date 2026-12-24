"""Host behaviour against a scripted relay on a real local WebSocket."""

import json
import logging
import queue
import re
import socket
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

from agenthub_host import host as host_module
from agenthub_host import local_process
from agenthub_host.config import AgentConfig, HostConfig
from agenthub_host.host import Host, HostStopped
from agenthub_host.protocol import FRAME
from agenthub_host.store import RunJournal

FIXTURE = Path(__file__).parent / "fixtures" / "agent.py"
DIGEST = "sha256:" + "a" * 64
ACKED = {"run.accept", "run.started", "run.progress", "run.result", "run.failed"}


class Relay:
    def __init__(self):
        self.frames = queue.Queue()
        self.connections = queue.Queue()
        self.silent = set()  # Frame types that get no ACK.
        self.refuse = {}  # Frame type -> error code.
        self.reject = None  # HTTP status for the upgrade.
        self.server = serve(
            self.handle, "127.0.0.1", 0, process_request=self.process_request
        )
        self.url = "http://127.0.0.1:%d" % self.server.socket.getsockname()[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def process_request(self, connection, request):
        self.authorization = request.headers["Authorization"]
        if self.reject:
            return connection.respond(self.reject, "no")

    def handle(self, ws):
        self.ws = ws
        self.connections.put(ws)
        try:
            for raw in ws:
                frame = json.loads(raw)
                FRAME.validate(frame)
                self.frames.put(frame)
                kind = frame["type"]
                if kind in self.refuse:
                    self.send("error", frame, code=self.refuse[kind], message="refused")
                elif frame["run_id"] and kind not in self.silent:
                    self.send("run.ack", frame, ack_event_id=frame["event_id"])
        except ConnectionClosed:
            pass

    def send(self, kind, about, **fields):
        self.ws.send(
            json.dumps(
                {
                    "v": 1,
                    "type": kind,
                    "event_id": str(uuid4()),
                    "run_id": about["run_id"],
                    "lease_id": about["lease_id"],
                    "seq": 1,
                    "sent_at": datetime.now(UTC).isoformat(),
                    **fields,
                }
                if kind != "error"
                else {
                    "v": 1,
                    "type": kind,
                    "event_id": str(uuid4()),
                    "run_id": about["run_id"],
                    "seq": 1,
                    "sent_at": datetime.now(UTC).isoformat(),
                    **fields,
                }
            )
        )

    def offer(self, payload, *, about=None, digest=DIGEST, skew=0, expires=10):
        about = about or {"run_id": str(uuid4()), "lease_id": str(uuid4())}
        now = datetime.now(UTC) + timedelta(seconds=skew)
        self.send(
            "run.offer",
            about,
            sent_at=now.isoformat(),
            rental_id=str(uuid4()),
            idempotency_key=str(uuid4()),
            offer_expires_at=(now + timedelta(seconds=expires)).isoformat(),
            deadline_at=(now + timedelta(seconds=60)).isoformat(),
            agent_version_digest=digest,
            input=payload,
            connector_capabilities=[],
        )
        return about

    def next(self, *skip, timeout=8):
        while True:
            frame = self.frames.get(timeout=timeout)
            if frame["type"] not in ("host.hello", "host.heartbeat", *skip):
                return frame

    def types_until(self, last, timeout=8):
        seen = []
        while not seen or seen[-1]["type"] != last:
            seen.append(self.next(timeout=timeout))
        return seen


@pytest.fixture
def relay():
    relay = Relay()
    yield relay
    relay.server.shutdown()


@pytest.fixture
def start(relay, tmp_path):
    journal = RunJournal(tmp_path)

    def run(*, timeout=30, parallel=1, concurrent=1, command=None, **options):
        agent = AgentConfig(
            name="echo@1.0.0",
            digest=DIGEST,
            command=tuple(command or (sys.executable, str(FIXTURE))),
            folder=FIXTURE.parent,
            env=("DEV_TEST_SECRET",),
            timeout_seconds=timeout,
            max_concurrent_runs=concurrent,
        )
        host = Host(
            relay.url,
            str(uuid4()),
            "device-token-value",
            HostConfig({DIGEST: agent}, parallel),
            journal,
            environ={"DEV_TEST_SECRET": "mine", "OTHER_SECRET": "host-only"},
            **options,
        )
        host.outcome = queue.Queue()

        def target():
            try:
                host.serve()
            except BaseException as exc:
                host.outcome.put(exc)

        threading.Thread(target=target, daemon=True).start()
        return host

    yield run
    relay.reject = 403  # Ends the reconnect loop.
    relay.server.shutdown()


def connected(relay):
    relay.connections.get(timeout=8)
    hello = relay.frames.get(timeout=8)
    assert hello["type"] == "host.hello"
    return hello


def test_hello_heartbeat_and_successful_run(relay, start):
    host = start(heartbeat_seconds=0.1)
    hello = connected(relay)
    assert hello["agent_version_digests"] == [DIGEST]
    assert relay.authorization == "Bearer device-token-value"
    beats = [relay.frames.get(timeout=5) for _ in range(2)]
    assert [b["type"] for b in beats] == ["host.heartbeat"] * 2
    assert [b["seq"] for b in beats] == [2, 3]

    about = relay.offer({"mode": "echo", "value": "xin chào"})
    frames = relay.types_until("run.result")
    assert [f["type"] for f in frames] == ["run.accept", "run.started", "run.result"]
    assert [f["seq"] for f in frames] == [1, 2, 3]
    output = frames[-1]["output"]
    assert output["value"] == "xin chào" and output["secret_seen"] == "mine"
    assert not Path(output["work_dir"]).exists()
    wait_state(host, about, "succeeded")


def wait_state(host, about, state):
    until = time.monotonic() + 8
    while host.journal.state(about["run_id"]) != state:
        assert time.monotonic() < until, host.journal.state(about["run_id"])
        time.sleep(0.02)


@pytest.mark.parametrize("silent", [True, False])
def test_nothing_starts_without_a_confirmed_accept(relay, start, monkeypatch, silent):
    monkeypatch.setattr(host_module, "ACK_SECONDS", 0.3)
    monkeypatch.setattr(
        host_module.LocalProcessAdapter, "start", lambda *_: pytest.fail("started")
    )
    if silent:
        relay.silent.add("run.accept")
    else:
        relay.refuse["run.accept"] = "offer_expired"
    host = start()
    connected(relay)
    about = relay.offer({"mode": "echo"})
    assert relay.next()["type"] == "run.accept"
    if silent:  # The relay may have committed it, so tell it that nothing will come.
        assert relay.next()["code"] == "internal_error"
        wait_state(host, about, "not_confirmed")
    else:
        wait_state(host, about, "interrupted")


def test_same_run_id_never_starts_twice(relay, start):
    host = start()
    connected(relay)
    about = relay.offer({"mode": "echo"})
    relay.types_until("run.result")
    wait_state(host, about, "succeeded")
    relay.offer({"mode": "echo"}, about=about)
    relay.ws.close()  # Same run offered again on the next connection.
    connected(relay)
    relay.offer({"mode": "echo"}, about=about)
    other = relay.offer({"mode": "echo"})
    assert relay.next()["run_id"] == other["run_id"]


def test_rejects_unknown_agent_and_extra_work(relay, start, monkeypatch):
    monkeypatch.setattr(host_module, "SLOT_WAIT_SECONDS", 0.2)
    start()
    connected(relay)
    relay.offer({}, digest="sha256:" + "b" * 64)
    frame = relay.next()
    assert (frame["type"], frame["code"]) == ("run.reject", "offer_rejected")

    busy = relay.offer({"mode": "sleep"})
    assert [relay.next()["type"] for _ in range(2)] == ["run.accept", "run.started"]
    extra = relay.offer({"mode": "echo"})
    frame = relay.next()
    assert (frame["type"], frame["run_id"]) == ("run.reject", extra["run_id"])
    relay.send("run.cancel", busy)
    assert relay.next()["type"] == "run.cancelled"


def test_next_run_waits_for_the_slot_being_freed(relay, start):
    start()
    connected(relay)
    first = relay.offer({"mode": "sleep"})
    relay.types_until("run.started")
    second = relay.offer({"mode": "echo"})
    relay.send("run.cancel", first)
    frames = relay.types_until("run.result")
    assert {f["run_id"]: f["type"] for f in frames} == {
        first["run_id"]: "run.cancelled",
        second["run_id"]: "run.result",
    }


def test_two_runs_in_parallel_when_configured(relay, start):
    start(parallel=2, concurrent=2)
    connected(relay)
    runs = [relay.offer({"mode": "sleep"}) for _ in range(2)]
    frames = [relay.next() for _ in range(4)]
    assert sorted(f["type"] for f in frames) == ["run.accept"] * 2 + ["run.started"] * 2
    for about in runs:
        relay.send("run.cancel", about)
    assert {relay.next()["type"] for _ in runs} == {"run.cancelled"}


def test_cancel_stops_the_process_and_late_cancel_changes_nothing(relay, start):
    host = start()
    connected(relay)
    about = relay.offer({"mode": "child"})
    relay.types_until("run.started")
    relay.send("run.cancel", about)
    assert relay.next()["type"] == "run.cancelled"
    wait_state(host, about, "cancelled")
    relay.send("run.cancel", about)
    late = relay.next()
    assert (late["type"], late["code"], late["run_id"]) == ("error", "conflict", None)
    relay.send("run.cancel", {"run_id": str(uuid4()), "lease_id": str(uuid4())})
    assert relay.next()["code"] == "not_found"


def test_cancel_with_another_lease_is_ignored(relay, start):
    start()
    connected(relay)
    about = relay.offer({"mode": "sleep"})
    relay.types_until("run.started")
    relay.send("run.cancel", {**about, "lease_id": str(uuid4())})
    with pytest.raises(queue.Empty):
        relay.next(timeout=0.5)
    relay.send("run.cancel", about)
    assert relay.next()["type"] == "run.cancelled"


@pytest.mark.parametrize(
    "mode,code",
    [
        ("nonzero", "adapter_failed"),
        ("invalid", "invalid_output"),
        ("huge", "invalid_output"),
        ("big_frame", "invalid_output"),
        ("surrogate", "invalid_output"),
    ],
)
def test_agent_failures_send_one_terminal_frame(relay, start, mode, code):
    host = start()
    connected(relay)
    about = relay.offer({"mode": mode})
    frames = relay.types_until("run.failed")
    assert frames[-1]["code"] == code
    assert "run.result" not in [f["type"] for f in frames]
    wait_state(host, about, "failed")


def test_timeout(relay, start):
    start(timeout=1)
    connected(relay)
    relay.offer({"mode": "sleep"})
    assert relay.types_until("run.failed")[-1]["code"] == "timed_out"


def test_missing_program_fails_the_run_only(relay, start, tmp_path):
    start(command=(str(tmp_path / "nothing-here"),))
    connected(relay)
    relay.offer({})
    assert relay.types_until("run.failed")[-1]["code"] == "adapter_failed"


@pytest.mark.parametrize("skew", [-3600, 3600])
def test_wrong_local_clock_does_not_matter(relay, start, skew):
    start()
    connected(relay)
    relay.offer({"mode": "deadline"}, skew=skew)
    # The agent compares its deadline with the local clock, so it gets a local one.
    assert 0 < relay.types_until("run.result")[-1]["output"]["left"] <= 30


def test_progress_is_ordered_throttled_and_clean(relay, start, monkeypatch):
    monkeypatch.setattr(local_process, "PROGRESS_MIN_INTERVAL_SECONDS", 0.3)
    start()
    connected(relay)
    relay.offer({"mode": "progress"})
    began = time.monotonic()
    frames = relay.types_until("run.result")
    elapsed = time.monotonic() - began
    progress = [f for f in frames if f["type"] == "run.progress"]
    assert 2 <= len(progress) <= elapsed / 0.3 + 2 < 50  # 50 lines were written.
    assert re.fullmatch(r"step \d+", progress[0]["message"])  # NUL removed.
    percents = [f["percent"] for f in progress]
    assert percents == sorted(percents)
    assert [f["seq"] for f in frames] == list(range(1, len(frames) + 1))


def test_lost_connection_stops_the_agent_and_reconnects(relay, start, tmp_path):
    host = start()
    connected(relay)
    beat = tmp_path / "beat"
    about = relay.offer({"mode": "beat", "value": str(beat)})
    relay.types_until("run.started")
    until = time.monotonic() + 8
    while not beat.exists():
        assert time.monotonic() < until
        time.sleep(0.02)
    relay.ws.socket.shutdown(socket.SHUT_RDWR)  # No close frame.
    connected(relay)
    assert host.journal.state(about["run_id"]) == "interrupted"
    size = beat.stat().st_size
    time.sleep(0.2)
    assert beat.stat().st_size == size, "the agent outlived its session"
    relay.offer({"mode": "echo"})  # The slot is free again; nothing old is sent.
    assert [f["type"] for f in relay.types_until("run.result")] == [
        "run.accept",
        "run.started",
        "run.result",
    ]


@pytest.mark.parametrize("code,again", [(4403, 0), (4409, 0), (4408, 1), (1012, 1)])
def test_close_codes(relay, start, code, again):
    host = start()
    connected(relay)
    relay.ws.close(code)
    if again:
        connected(relay)
    else:
        assert isinstance(host.outcome.get(timeout=5), HostStopped)


@pytest.mark.parametrize("status", [401, 403])
def test_rejected_device_does_not_retry(relay, start, status):
    relay.reject = status
    outcome = start().outcome.get(timeout=5)
    assert isinstance(outcome, HostStopped)
    assert "device-token-value" not in str(outcome)


def test_backoff_doubles_to_the_limit(start, monkeypatch):
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 8:
            raise KeyboardInterrupt

    def refuse(self):
        raise ConnectionRefusedError

    clock = type("Clock", (), {"monotonic": time.monotonic, "sleep": sleep})
    monkeypatch.setattr(host_module, "time", clock)
    monkeypatch.setattr(Host, "_connect", refuse)
    assert isinstance(start().outcome.get(timeout=5), KeyboardInterrupt)
    assert waits == [1, 2, 4, 8, 16, 32, 60, 60]


def test_logs_have_no_token_or_task_data(relay, start, caplog):
    caplog.set_level(logging.DEBUG, logger="agenthub")
    caplog.set_level(logging.DEBUG, logger="agenthub_host")
    host = start()
    connected(relay)
    about = relay.offer({"mode": "echo", "value": "PRIVATE-INVOICE"})
    relay.types_until("run.result")
    wait_state(host, about, "succeeded")
    about = relay.offer({"mode": "PRIVATE-INVOICE"})  # Its traceback goes to stderr.
    relay.types_until("run.failed")
    wait_state(host, about, "failed")
    assert about["run_id"] in caplog.text
    assert "PRIVATE-INVOICE" not in caplog.text
    assert "device-token-value" not in caplog.text


def test_invalid_frames_are_ignored(relay, start):
    start()
    connected(relay)
    for raw in ("not json", "[]", '{"v": 2}', b"\xff"):
        relay.ws.send(raw)
    relay.offer({"mode": "echo"})
    assert relay.types_until("run.result")
