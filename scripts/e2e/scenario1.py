"""Controlled device drops its session immediately after receiving the offer."""

import argparse
import json
import os
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry
from referencing.jsonschema import DRAFT202012
from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "packages/contracts"
FRAME_SCHEMA = json.loads((CONTRACTS / "run-message.v1.schema.json").read_text())
ERROR_SCHEMA = json.loads((CONTRACTS / "error-code.v1.schema.json").read_text())
FRAME = Draft202012Validator(
    FRAME_SCHEMA,
    registry=Registry().with_resource(
        "error-code.v1.schema.json", DRAFT202012.create_resource(ERROR_SCHEMA)
    ),
    format_checker=FormatChecker(),
)


@dataclass(frozen=True)
class Settings:
    base_url: str
    rental_id: str
    host_id: str
    renter_token: str
    device_token: str


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def check_ledger(entries, run_id, rental):
    require(
        Counter(e["kind"] for e in entries) == {"hold": 1, "release": 1},
        "Expected one hold and one release only",
    )
    net = Counter()
    amount = rental["price"]["amountMinor"]
    for entry in entries:
        require(
            entry["run_id"] == run_id and entry["rental_id"] == rental["rental_id"],
            "Foreign journal entry",
        )
        require(entry["currency"] == rental["price"]["currency"], "Wrong currency")
        totals = Counter()
        for posting in entry["postings"]:
            side, value = posting["side"], posting["amount_minor"]
            require(
                side in ("debit", "credit") and type(value) is int and value > 0,
                "Invalid posting",
            )
            totals[side] += value
            net[posting["account"]] += value if side == "debit" else -value
        require(
            totals == {"debit": amount, "credit": amount},
            "Unbalanced or wrong hold/release amount",
        )
    require(
        len(net) >= 2 and all(value == 0 for value in net.values()),
        "Unreleased funds or revenue",
    )


def exercise(settings):
    base = settings.base_url.rstrip("/")
    url = urlsplit(base)
    require(
        url.scheme == "https"
        or (url.scheme == "http" and url.hostname in ("127.0.0.1", "localhost", "::1")),
        "Remote tests require HTTPS/WSS",
    )
    ws_url = base.replace("http", "ws", 1) + "/v1/hosts/session"
    with httpx.Client(
        base_url=base + "/v1/",
        headers={"Authorization": "Bearer " + settings.renter_token},
        timeout=5,
    ) as api:

        def get(path):
            return api.get(path).raise_for_status().json()

        rental = get("rentals/" + settings.rental_id)
        require(
            rental["rental_id"] == settings.rental_id
            and rental["status"] == "active"
            and rental["payment_status"] == "simulated",
            "Use an active simulated rental only",
        )
        digest = rental["digest"]
        key = {"Idempotency-Key": str(uuid4())}
        payload = {
            "rental_id": settings.rental_id,
            "input": {"text": "Synthetic invoice TOTAL HK$10.00"},
        }

        def create():
            return api.post("runs", headers=key, json=payload).raise_for_status().json()

        with connect(
            ws_url,
            additional_headers={"Authorization": "Bearer " + settings.device_token},
            open_timeout=5,
            close_timeout=2,
            max_size=256 * 1024,
            proxy=None,
        ) as device:
            hello = dict(
                v=1,
                type="host.hello",
                event_id=str(uuid4()),
                run_id=None,
                seq=1,
                sent_at=datetime.now(timezone.utc).isoformat(),
                host_id=settings.host_id,
                agent_version_digests=[digest],
            )
            FRAME.validate(hello)
            device.send(json.dumps(hello))
            until = time.monotonic() + 8
            while not any(a["digest"] == digest and a["online"] for a in get("agents")):
                require(time.monotonic() < until, "Device not online")
                time.sleep(0.1)
            run = create()
            run_id = run["run_id"]
            offer = json.loads(device.recv(timeout=10))
            FRAME.validate(offer)
            require(
                offer["type"] == "run.offer"
                and offer["run_id"] == run_id
                and offer["rental_id"] == settings.rental_id
                and offer["agent_version_digest"] == digest,
                "Wrong offer",
            )
            # Intentionally send no run.accept and never invoke an adapter.
            print(f"run_id={run_id} received offer, disconnecting before ACK")

        until = time.monotonic() + 15
        while True:
            current = get("runs/" + run_id)
            require(
                current["run_id"] == run_id
                and current["rental_id"] == settings.rental_id,
                "Wrong run",
            )
            require(
                current["started_at"] is None
                and current["state"] in ("created", "offered", "unavailable"),
                "Run accepted or executed without ACK",
            )
            if (
                current["state"] == "unavailable"
                and current["payment_status"] == "released"
            ):
                break
            require(time.monotonic() < until, "No unavailable/released outcome")
            time.sleep(0.2)
        require(create()["run_id"] == run_id, "Retry created a second run")
        check_ledger(get("ledger?run_id=" + run_id), run_id, rental)
        print(f"run_id={run_id} PASS unavailable, never started, hold fully released")
        return run_id


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=os.getenv("AGENTHUB_BASE_URL"))
    args = parser.parse_args()
    if args.base_url:
        exercise(
            Settings(
                args.base_url,
                os.environ["AGENTHUB_RENTAL_ID"],
                os.environ["AGENTHUB_HOST_ID"],
                os.environ["AGENTHUB_RENTER_TOKEN"],
                os.environ["AGENTHUB_DEVICE_TOKEN"],
            )
        )
    else:
        from .fake_relay import fake_relay

        with fake_relay() as settings:
            exercise(settings)


if __name__ == "__main__":
    main()
