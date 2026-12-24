"""Server uvicorn thật và một host tối thiểu cho test_relay.py."""

import json
import os
import socket
import subprocess
import sys
import time
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.orm import Session
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from agenthub_review import load_manifest, validate_manifest
from app.modules.identity.models import User
from app.modules.identity.tokens import issue_token
from app.modules.registry.models import Agent, AgentVersion, VersionReview
from scripts.e2e.scenario1 import FRAME, SPEC, validator

API_DIR = Path(__file__).resolve().parents[1]
EXAMPLE = API_DIR.parents[1] / "docs/manifest.example.yaml"
RUN = validator(SPEC.as_uri() + "#/components/schemas/Run")
RENTAL = validator(SPEC.as_uri() + "#/components/schemas/Rental")
INPUT = {"text": "Synthetic invoice TOTAL HK$10.00"}
TERMINAL = {
    "succeeded",
    "failed",
    "unavailable",
    "cancelled",
    "timed_out",
    "interrupted",
}
# Nhịp ngắn để test chạy nhanh: offline sau 3 giây, offer hết hạn sau 2 giây.
TIMING = {
    "HEARTBEAT_SECONDS": "1",
    "MISSED_HEARTBEATS": "3",
    "TASK_ACCEPT_SECONDS": "2",
}


class Server:
    def __init__(self, database: str):
        self.database = database
        self.extra = {}
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"

    def start(self):
        self.process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(self.port)],
            cwd=API_DIR,
            env={**os.environ, **TIMING, **self.extra, "POSTGRES_DB": self.database},
        )
        until = time.monotonic() + 30
        while True:
            try:
                httpx.get(self.url + "/health", trust_env=False).raise_for_status()
                return
            except httpx.TransportError:
                assert self.process.poll() is None and time.monotonic() < until
                time.sleep(0.1)

    def kill(self):
        self.process.kill()
        self.process.wait()


class World:
    """Một developer có agent đã duyệt, một người thuê đã thuê, một máy đã ghép."""

    def __init__(self, engine, server, timeout_seconds=60):
        self.server = server
        tag = uuid4().hex[:12]
        manifest = self.manifest = deepcopy(load_manifest(EXAMPLE)[0])
        manifest["metadata"]["slug"] = f"agent-{tag}"
        manifest["spec"]["execution"]["timeoutSeconds"] = timeout_seconds
        with Session(engine) as db:
            users = {
                name: User(
                    email=f"{name}-{tag}@test.local",
                    password_hash="unused",
                    role=role,
                    display_name=name,
                )
                for name, role in [
                    ("alice", "end_user"),
                    ("bob", "end_user"),
                    ("dev", "developer"),
                    ("mallory", "developer"),
                    ("admin", "admin"),
                ]
            }
            db.add_all(users.values())
            db.flush()
            agent = Agent(
                developer_user_id=users["dev"].id,
                slug=manifest["metadata"]["slug"],
                idempotency_key=uuid4(),
            )
            db.add(agent)
            db.flush()
            version = AgentVersion(
                agent_id=agent.id,
                version=manifest["metadata"]["version"],
                digest=validate_manifest(manifest),
                manifest=manifest,
                idempotency_key=uuid4(),
            )
            db.add(version)
            db.flush()
            db.add(
                VersionReview(
                    version_id=version.id,
                    decision="approved",
                    reason="ok",
                    reviewer_user_id=users["admin"].id,
                    idempotency_key=uuid4(),
                )
            )
            db.flush()
            version.status = "approved"
            self.tokens = {name: issue_token(db, user) for name, user in users.items()}
            self.agent_id, self.version_id = agent.id, version.id
            self.digest = version.digest
            db.commit()
        self.rental_id = self.rent()
        self.host_id, self.device_token = self.pair("dev")

    def call(self, who, method, path, body=None, key=None):
        headers = {"Content-Type": "application/json"}
        if who:
            headers["Authorization"] = f"Bearer {self.tokens[who]}"
        if method == "POST":
            headers["Idempotency-Key"] = str(key or uuid4())
        return httpx.request(
            method,
            f"{self.server.url}/v1/{path}",
            headers=headers,
            # json.dumps để gửi được cả surrogate lẻ, thứ httpx không mã hoá nổi.
            content=None if body is None else json.dumps(body),
            timeout=15,
            trust_env=False,
        )

    def rent(self):
        body = {
            "version_id": str(self.version_id),
            "plan_id": "per_run_v1",
            "accept_disclosure": True,
        }
        response = self.call("alice", "POST", "rentals", body)
        assert response.status_code == 201, response.text
        RENTAL.validate(response.json())
        return response.json()["rental_id"]

    def pair(self, who):
        code = self.call(who, "POST", "hosts/pairing-codes", {}).json()["pairing_code"]
        body = {"pairing_code": code, "name": "Test laptop"}
        paired = self.call(None, "POST", "hosts/pair", body)
        assert paired.status_code == 201, paired.text
        return paired.json()["host_id"], paired.json()["device_token"]

    def start(self, key=None):
        body = {"rental_id": self.rental_id, "input": INPUT}
        response = self.call("alice", "POST", "runs", body, key)
        assert response.status_code == 202, response.text
        RUN.validate(response.json())
        return response.json()

    def run(self, run_id):
        response = self.call("alice", "GET", f"runs/{run_id}")
        assert response.status_code == 200
        RUN.validate(response.json())
        return response.json()

    def wait(self, run_id, state, seconds=8):
        until = time.monotonic() + seconds
        while (run := self.run(run_id))["state"] != state:
            assert run["state"] not in TERMINAL, run
            assert time.monotonic() < until, run
            time.sleep(0.05)
        return run

    def books(self, run_id):
        """Loại bút toán của run và số dư ròng khác 0 theo tài khoản."""
        entries = self.call("alice", "GET", f"ledger?run_id={run_id}").json()
        net = {}
        for entry in entries:
            total = 0
            for posting in entry["postings"]:
                sign = 1 if posting["side"] == "credit" else -1
                value = sign * posting["amount_minor"]
                total += value
                net[posting["account"]] = net.get(posting["account"], 0) + value
            assert total == 0
        return [e["kind"] for e in entries], {k: v for k, v in net.items() if v}

    def events(self, run_id, after=0):
        response = httpx.get(
            f"{self.server.url}/v1/runs/{run_id}/events",
            headers={
                "Authorization": f"Bearer {self.tokens['alice']}",
                "Last-Event-ID": str(after),
            },
            timeout=10,
            trust_env=False,
        )
        assert response.headers["content-type"].startswith("text/event-stream")
        found = []
        for block in filter(None, response.text.split("\n\n")):
            fields = dict(line.split(": ", 1) for line in block.split("\n"))
            assert fields["event"] == "run"
            found.append((int(fields["id"]), json.loads(fields["data"])))
        return found

    def online(self):
        url = f"{self.server.url}/v1/agents/{self.agent_id}"
        return httpx.get(url, trust_env=False).json()["online"]

    def wait_online(self, expected, seconds=6):
        until = time.monotonic() + seconds
        while self.online() != expected:
            assert time.monotonic() < until, f"online never became {expected}"
            time.sleep(0.05)

    def device(self, **kwargs):
        return Device(self, **kwargs)


class Device:
    """Host tối thiểu đúng giao thức; test tự quyết định gửi khung nào."""

    def __init__(self, world, token=None, host_id=None, digests=None, wait=True):
        self.session_seq = self.run_seq = 0
        self.ws = connect(
            world.server.url.replace("http", "ws", 1) + "/v1/hosts/session",
            additional_headers={
                "Authorization": f"Bearer {token or world.device_token}"
            },
            proxy=None,
        )
        self.send_session(
            "host.hello",
            host_id=host_id or world.host_id,
            agent_version_digests=[world.digest] if digests is None else digests,
        )
        if wait:
            world.wait_online(True)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.ws.close()

    def _frame(self, kind, run_id, seq, **fields):
        return {
            "v": 1,
            "type": kind,
            "event_id": str(uuid4()),
            "run_id": run_id,
            "seq": seq,
            "sent_at": datetime.now(UTC).isoformat(),
            **fields,
        }

    def send_session(self, kind, **fields):
        self.session_seq += 1
        self.ws.send(json.dumps(self._frame(kind, None, self.session_seq, **fields)))

    def recv(self, timeout=5):
        frame = json.loads(self.ws.recv(timeout=timeout))
        FRAME.validate(frame)
        return frame

    def offer(self):
        frame = self.recv()
        assert frame["type"] == "run.offer", frame
        self.run_seq = 0
        self.lease = {"run_id": frame["run_id"], "lease_id": frame["lease_id"]}
        return frame

    def build(self, kind, **fields):
        self.run_seq += 1
        lease_id = self.lease["lease_id"]
        return self._frame(
            kind, self.lease["run_id"], self.run_seq, lease_id=lease_id, **fields
        )

    def exchange(self, frame):
        self.ws.send(json.dumps(frame))
        return self.recv()

    def ok(self, kind, **fields):
        frame = self.build(kind, **fields)
        reply = self.exchange(frame)
        assert reply["type"] == "run.ack", reply
        assert reply["ack_event_id"] == frame["event_id"]
        return frame, reply

    def refused(self, kind, code, **fields):
        reply = self.exchange(self.build(kind, **fields))
        assert (reply["type"], reply.get("code")) == ("error", code), reply

    def closed_with(self, timeout=6):
        with pytest.raises(ConnectionClosed) as closed:
            while True:
                self.ws.recv(timeout=timeout)
        return closed.value.rcvd.code
