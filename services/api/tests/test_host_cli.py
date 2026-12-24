"""Lệnh `agenthub host` thật nối vào relay thật: chạy, huỷ, API chết, mất host, thu hồi."""

# ruff: noqa: F811 (fixture dùng chung với test_relay)
import json
import os
import subprocess
import sys
import time

import pytest

from test_relay import OUTPUT, RELEASED, relay_engine, server, world  # noqa: F401

# Ghi một dòng cho mỗi lần được mở, để đếm số lần chạy thật.
AGENT = f"""
import json, os, sys, time
json.load(sys.stdin)
with open("starts.txt", "a") as file:
    print(os.environ["AGENTHUB_RUN_ID"], file=file)
progress = json.dumps(dict(percent=40, message="Reading"))
print("AGENTHUB_PROGRESS", progress, file=sys.stderr, flush=True)
while os.path.exists("hold"):
    time.sleep(0.02)
time.sleep(0.1)
open("done.txt", "w").close()
print({json.dumps(OUTPUT)!r})
"""


class HostCli:
    def __init__(self, world, folder):
        self.folder = folder
        self.command = [sys.executable, "-m", "agenthub_host.cli", "host"]
        (folder / "agent.py").write_text(AGENT, encoding="utf8")
        (folder / "manifest.json").write_text(json.dumps(world.manifest))
        (folder / "agenthub.host.toml").write_text(
            '[[agents]]\nmanifest = "manifest.json"\ncommand = ["python", "agent.py"]\n'
        )
        code = world.call("dev", "POST", "hosts/pairing-codes", {}).json()
        where = ["--server", world.server.url, "--code", code["pairing_code"]]
        done = self.call("login", *where, "--name", "CLI laptop", "--token-file")
        assert done.returncode == 0, done.stderr
        hosts = world.call("dev", "GET", "hosts").json()
        self.host_id = next(h["host_id"] for h in hosts if h["name"] == "CLI laptop")
        self.serve()
        world.wait_online(True, 20)

    def arguments(self, name, *args):
        return [*self.command, name, "--home", str(self.folder / "state"), *args]

    def call(self, name, *args):
        return subprocess.run(
            self.arguments(name, *args),
            cwd=self.folder,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def serve(self):
        self.process = subprocess.Popen(
            self.arguments("serve"),
            cwd=self.folder,
            env={**os.environ, "HEARTBEAT_SECONDS": "1"},
        )

    def hold(self, on=True):
        path = self.folder / "hold"
        path.touch() if on else path.unlink()

    def starts(self):
        path = self.folder / "starts.txt"
        return path.read_text().split() if path.exists() else []

    def running(self, world):
        """Một run đang chạy dở, đã báo tiến độ về cho người thuê."""
        self.hold()
        run_id = world.start()["run_id"]
        until = time.monotonic() + 10
        while "progress" not in world.run(run_id):
            assert time.monotonic() < until
            time.sleep(0.05)
        assert self.starts()[-1] == run_id
        return run_id

    def kill(self):
        self.process.kill()
        self.process.wait()


@pytest.fixture
def cli(world, tmp_path):
    cli = HostCli(world, tmp_path)
    yield cli
    cli.kill()


def test_back_to_back_runs_and_progress(world, cli):
    for _ in range(3):  # Máy phải nhận ngay run kế tiếp, không báo bận.
        run_id = world.start()["run_id"]
        run = world.wait(run_id, "succeeded", 15)
        assert run["output"] == OUTPUT
        assert run["progress"] == {"percent": 40, "message": "Reading"}
        assert world.books(run_id)[0] == ["hold", "capture"]
    assert len(cli.starts()) == 3


def test_cancel_frees_the_machine_at_once(world, cli):
    first = cli.running(world)
    world.call("alice", "POST", f"runs/{first}/cancel", {})
    cli.hold(False)
    second = world.start()["run_id"]
    world.wait(second, "succeeded", 15)
    assert world.run(first)["state"] == "cancelled"
    assert world.books(first) == RELEASED
    assert cli.starts() == [first, second]


def test_api_crash_interrupts_the_run_then_host_reconnects(world, cli):
    lost = cli.running(world)
    world.server.kill()
    world.server.start()
    world.wait_online(True, 20)
    cli.hold(False)
    assert world.run(lost)["state"] == "interrupted"
    assert world.books(lost) == RELEASED
    # Presence cũ còn trong Redis vài giây, nên chờ tới khi máy thật sự nhận việc.
    until = time.monotonic() + 20
    while (run := world.start())["state"] == "unavailable":
        assert time.monotonic() < until
        time.sleep(0.2)
    again = run["run_id"]
    world.wait(again, "succeeded", 15)
    assert cli.starts() == [lost, again]
    assert world.run(lost)["state"] == "interrupted"


def test_host_crash_and_restart_never_repeats_a_run(world, cli):
    lost = cli.running(world)
    cli.kill()
    world.wait(lost, "interrupted")
    assert world.books(lost) == RELEASED
    cli.hold(False)
    cli.serve()
    world.wait_online(True, 20)
    world.wait(world.start()["run_id"], "succeeded", 15)
    assert cli.starts().count(lost) == 1


def test_stopping_the_host_stops_the_agent(world, cli):
    lost = cli.running(world)
    cli.process.terminate()  # SIGTERM, còn trên Windows là buộc dừng ngay.
    cli.process.wait(15)
    world.wait(lost, "interrupted")
    cli.hold(False)
    time.sleep(1)
    assert not (cli.folder / "done.txt").exists(), "agent outlived the host"


def test_revoked_device_stops_for_good(world, cli):
    lost = cli.running(world)
    world.call("dev", "POST", f"hosts/{cli.host_id}/revoke", {})
    assert cli.process.wait(15) == 1
    assert world.run(lost)["state"] == "interrupted"
    refused = cli.call("serve")
    assert refused.returncode == 1 and "HTTP 403" in refused.stderr


def test_second_copy_replaces_the_first(world, cli):
    first = cli.process
    cli.serve()
    assert first.wait(15) == 1
    world.wait(world.start()["run_id"], "succeeded", 15)
