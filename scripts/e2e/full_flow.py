"""Trọn luồng vòng loại trên API đang chạy: đăng agent -> duyệt -> ghép máy -> thuê -> chạy.

Cần 3 tài khoản demo đã seed và biến AGENTHUB_SEED_PASSWORD. Agent chạy thật trên máy này
qua lệnh `agenthub host`. Đặt AGENTHUB_FAKE_MODEL=1 để không gọi model thật.

    python -m scripts.e2e.full_flow --base-url http://127.0.0.1:8000
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

import httpx

from agenthub_host.cli import server_url
from agenthub_host.store import DeviceStore
from agenthub_review import load_manifest

from .scenario1 import ROOT, RUN, Settings, exercise, require

EXAMPLES = ROOT / "agents/examples"
AGENT = "invoice-extractor"
CONFIG = "agents/examples/agenthub.host.toml"
REMOTE_HOST_SECONDS = 540  # Mã ghép sống 10 phút.
INVOICE = """Harbour Print Ltd
INVOICE No: INV-2041
Date: 2026-12-02
Business cards x 500   HK$450.00
A2 posters x 20   HK$800.00
TOTAL HK$1,250.00"""


class Client:
    def __init__(self, base_url: str, email: str, password: str):
        self.http = httpx.Client(base_url=base_url + "/v1/", timeout=20)
        session = self.post("auth/login", {"email": email, "password": password})
        self.token = session["access_token"]
        self.http.headers["Authorization"] = f"Bearer {self.token}"

    def post(self, path: str, body: dict, key: str | None = None, ok=True):
        response = self.http.post(
            path, json=body, headers={"Idempotency-Key": key or str(uuid4())}
        )
        if ok:
            require(response.is_success, f"{path}: {response.status_code}")
            return response.json()
        return response

    def get(self, path: str):
        response = self.http.get(path)
        require(response.is_success, f"{path}: {response.status_code}")
        return response.json()


def listing(client: Client, digest: str) -> dict | None:
    return next((a for a in client.get("agents") if a["digest"] == digest), None)


def publish(developer: Client, admin: Client, manifest: dict, digest: str) -> dict:
    found = listing(developer, digest)
    if found is not None:
        print("agent already approved, reusing it")
        return found
    slug = manifest["metadata"]["slug"]
    agent = developer.post("agents", {"slug": slug})
    version = developer.post(f"agents/{agent['agent_id']}/versions", manifest)
    require(version["digest"] == digest, "Server computed another digest")
    require(listing(developer, digest) is None, "Pending version is public")
    admin.post(
        f"admin/versions/{version['version_id']}/review",
        {"decision": "approved", "reason": "Checked schema and disclosure"},
    )
    found = listing(developer, digest)
    require(found is not None, "Approved version is missing from the catalog")
    print(f"published agent_id={agent['agent_id']} digest={digest}")
    return found


def wait_online(client: Client, digest: str, expected: bool, seconds=20) -> None:
    until = time.monotonic() + seconds
    while listing(client, digest)["online"] is not expected:
        require(time.monotonic() < until, f"Listing never became online={expected}")
        time.sleep(0.2)


def follow(renter: Client, run_id: str) -> list[dict]:
    seen = []
    with renter.http.stream("GET", f"runs/{run_id}/events", timeout=90) as response:
        for line in response.iter_lines():
            if line.startswith("data: "):
                seen.append(json.loads(line[6:]))
                RUN.validate(seen[-1])
                print(f"run_id={run_id} state={seen[-1]['state']}")
    return seen


def rent_and_run(renter: Client, developer: Client, agent: dict) -> dict:
    """Thuê, chạy một run và đối chiếu output, idempotency, sổ cái, tiền developer."""
    rental = renter.post(
        "rentals",
        {
            "version_id": agent["version_id"],
            "plan_id": agent["price"]["id"],
            "accept_disclosure": True,
        },
    )
    before = developer.get("earnings")
    key = str(uuid4())
    body = {"rental_id": rental["rental_id"], "input": {"text": INVOICE}}
    run = renter.post("runs", body, key)
    events = follow(renter, run["run_id"])
    final = events[-1]
    require(final["state"] == "succeeded", f"Run ended {final}")
    require(final["output"]["invoice_number"] == "INV-2041", "Wrong invoice")
    require(final["output"]["total"] == 1250, "Wrong total")
    require(renter.post("runs", body, key) == run, "Replay changed the outcome")
    kinds = [e["kind"] for e in renter.get(f"ledger?run_id={run['run_id']}")]
    require(kinds == ["hold", "capture"], f"Unexpected journal {kinds}")

    def share(rows):
        return sum(row["developer_share_minor"] for row in rows)

    gained = share(developer.get("earnings")) - share(before)
    require(gained == 425, f"Developer earned {gained}, expected 425")
    print(f"run_id={run['run_id']} PASS paid 500, developer 425, platform 75")
    return rental


def with_remote_host(base_url, renter, developer, agent) -> None:
    """Máy developer nằm ở nơi khác: script này chỉ thấy nó qua API công khai."""
    online = listing(renter, agent["digest"])["online"]
    require(not online, "Another device already serves this agent, stop it first")
    known = {host["host_id"] for host in developer.get("hosts")}
    code = developer.post("hosts/pairing-codes", {})["pairing_code"]
    print("Run on the developer machine, in this repository:")
    print(f"  agenthub host login --server {base_url} --code {code}")
    print(f"  agenthub host serve --config {CONFIG}", flush=True)
    wait_online(renter, agent["digest"], True, REMOTE_HOST_SECONDS)
    rent_and_run(renter, developer, agent)
    # Chỉ thu hồi máy vừa ghép trong lần chạy này.
    paired = [h for h in developer.get("hosts") if h["host_id"] not in known]
    require(len(paired) == 1, f"Expected one new device, found {len(paired)}")
    developer.post(f"hosts/{paired[0]['host_id']}/revoke", {})
    wait_online(renter, agent["digest"], False)
    print(f"host_id={paired[0]['host_id']} PASS remote device revoked and offline")


def with_local_host(base_url, renter, developer, agent) -> None:
    code = developer.post("hosts/pairing-codes", {})["pairing_code"]
    with tempfile.TemporaryDirectory() as folder:
        host = [sys.executable, "-m", "agenthub_host.cli", "host"]
        home = ["--home", folder]
        # File token: máy thử bị thu hồi ở cuối, không để rác trong kho khoá của máy.
        login = ["login", *home, "--server", base_url, "--code", code, "--token-file"]
        subprocess.run([*host, *login], cwd=ROOT, check=True)
        _, host_id, device_token = DeviceStore(Path(folder)).load()
        serve = [*host, "serve", *home, "--config", CONFIG]
        serving = subprocess.Popen(serve, cwd=ROOT)
        try:
            wait_online(renter, agent["digest"], True)
            rental = rent_and_run(renter, developer, agent)
        finally:
            serving.terminate()
            serving.wait(10)
        wait_online(renter, agent["digest"], False)

        # Kịch bản bắt buộc số 1 trên relay thật, dùng lại đúng máy vừa ghép.
        exercise(
            Settings(
                base_url,
                rental["rental_id"],
                host_id,
                renter.token,
                device_token,
            )
        )
        revoked = developer.post(f"hosts/{host_id}/revoke", {})
        require(revoked["online"] is False, "Host still online after revoke")
        rejected = subprocess.run(serve, cwd=ROOT, capture_output=True, timeout=30)
        require(rejected.returncode != 0, "Revoked device can still connect")
        require(b"403" in rejected.stderr, "Expected HTTP 403 for a revoked device")
        print(f"host_id={host_id} PASS revoked device rejected")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True, type=server_url)
    parser.add_argument(
        "--remote-host",
        action="store_true",
        help="in mã ghép rồi chờ máy developer ở mạng khác, không tự mở host",
    )
    args = parser.parse_args()
    base_url = args.base_url
    shared = os.getenv("AGENTHUB_SEED_PASSWORD", "")
    renter, developer, admin = (
        Client(
            base_url,
            f"{name}@agenthub.local",
            os.getenv(f"AGENTHUB_SEED_PASSWORD_{role}") or shared,
        )
        for name, role in (
            ("enduser", "END_USER"),
            ("developer", "DEVELOPER"),
            ("admin", "ADMIN"),
        )
    )
    manifest, digest = load_manifest(EXAMPLES / AGENT / "agenthub.yaml")
    agent = publish(developer, admin, manifest, digest)

    if args.remote_host:
        with_remote_host(base_url, renter, developer, agent)
    else:
        with_local_host(base_url, renter, developer, agent)
    return 0


if __name__ == "__main__":
    sys.exit(main())
