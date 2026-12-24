"""Controlled device verifies the hold, then disconnects before accepting the offer."""

import argparse
import json
import os
import ssl
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry
from referencing.jsonschema import DRAFT202012
from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "packages/contracts"
SPEC = ROOT / "openapi/agenthub.v1.yaml"
API = yaml.safe_load(SPEC.read_text(encoding="utf8"))
registry = Registry().with_resource(SPEC.as_uri(), DRAFT202012.create_resource(API))
for path in CONTRACTS.glob("*.schema.json"):
    registry = registry.with_resource(
        path.as_uri(),
        DRAFT202012.create_resource(json.loads(path.read_text(encoding="utf8"))),
    )


def validator(ref):
    return Draft202012Validator(
        {"$ref": ref}, registry=registry, format_checker=FormatChecker()
    )


FRAME = validator((CONTRACTS / "run-message.v1.schema.json").as_uri())
RUN = validator(SPEC.as_uri() + "#/components/schemas/Run")
RENTAL = validator(SPEC.as_uri() + "#/components/schemas/Rental")
ENTRY = validator(SPEC.as_uri() + "#/components/schemas/LedgerEntry")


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


def check_ledger(entries, run_id, rental, *, released=True):
    expected = ["hold", "release"] if released else ["hold"]
    require([e["kind"] for e in entries] == expected, "Unexpected journal sequence")
    net = Counter()
    amount = rental["price"]["amountMinor"]
    for entry in entries:
        require(
            entry["run_id"] == run_id and entry["rental_id"] == rental["rental_id"],
            "Foreign journal entry",
        )
        require(entry["currency"] == rental["price"]["currency"], "Wrong currency")
        require(ENTRY.is_valid(entry), "Invalid ledger entry")
        totals = Counter()
        accounts = {"debit": set(), "credit": set()}
        for posting in entry["postings"]:
            side, value = posting["side"], posting["amount_minor"]
            require(
                side in ("debit", "credit") and type(value) is int and value > 0,
                "Invalid posting",
            )
            accounts[side].add(posting["account"])
            totals[side] += value
            net[posting["account"]] += value if side == "debit" else -value
        require(
            accounts["debit"].isdisjoint(accounts["credit"]), "Self-cancelling entry"
        )
        require(
            totals == {"debit": amount, "credit": amount},
            "Unbalanced or wrong hold/release amount",
        )
    if released:
        require(
            len(net) >= 2 and all(value == 0 for value in net.values()),
            "Unreleased funds or revenue",
        )


def check_offer(offer, run_id, rental, payload):
    require(FRAME.is_valid(offer), "Invalid offer frame")
    require(
        offer["type"] == "run.offer"
        and offer["run_id"] == run_id
        and offer["rental_id"] == rental["rental_id"]
        and offer["agent_version_digest"] == rental["digest"]
        and offer["input"] == payload["input"],
        "Wrong offer",
    )
    sent, expiry, deadline = (
        datetime.fromisoformat(offer[k])
        for k in ("sent_at", "offer_expires_at", "deadline_at")
    )
    require(
        0 < (expiry - sent).total_seconds() <= 10 and expiry <= deadline,
        "Invalid offer or lease deadline",
    )


def check_pre_ack(run, run_id, rental_id):
    require(RUN.is_valid(run), "Invalid run snapshot")
    require(run["run_id"] == run_id and run["rental_id"] == rental_id, "Wrong run")
    require(
        run["started_at"] is None
        and run["state"] in ("created", "offered", "unavailable")
        and run["payment_status"] in ("pending", "held", "released"),
        "Run accepted, executed or charged without ACK",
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
        trust_env=False,
        verify=ssl.create_default_context(),  # Nhận SSL_CERT_FILE như websockets.
    ) as api:

        def get(path):
            return api.get(path).raise_for_status().json()

        rental = get("rentals/" + settings.rental_id)
        require(RENTAL.is_valid(rental), "Invalid rental snapshot")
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
            response = api.post("runs", headers=key, json=payload).raise_for_status()
            require(response.status_code == 202, "Expected HTTP 202")
            return response.json()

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
            check_pre_ack(run, run_id, settings.rental_id)
            message = device.recv(timeout=10)
            require(isinstance(message, str), "Expected a WSS text frame")
            check_offer(json.loads(message), run_id, rental, payload)
            check_ledger(get("ledger?run_id=" + run_id), run_id, rental, released=False)
            # Intentionally send no run.accept and never invoke an adapter.
            print(f"run_id={run_id} received offer, disconnecting before ACK")

        until = time.monotonic() + 15
        while True:
            current = get("runs/" + run_id)
            check_pre_ack(current, run_id, settings.rental_id)
            if (
                current["state"] == "unavailable"
                and current["payment_status"] == "released"
            ):
                break
            require(time.monotonic() < until, "No unavailable/released outcome")
            time.sleep(0.2)
        require(create() == run, "Retry changed the original POST outcome")
        changed = {**payload, "input": {"text": "Different synthetic invoice"}}
        conflict = api.post("runs", headers=key, json=changed)
        require(
            conflict.status_code == 409
            and conflict.json().get("code") == "idempotency_conflict",
            "Changed body must conflict",
        )
        require(get("runs/" + run_id) == current, "Terminal outcome changed on retry")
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
