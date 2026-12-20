import hashlib
import json
import threading
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4

import pytest
import rfc8785
import yaml
from jsonschema import Draft202012Validator as Validator, FormatChecker
from referencing import Registry
from referencing.jsonschema import DRAFT202012

from scripts.mock_api import Mock, SPEC, ThreadingHTTPServer

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
API = yaml.safe_load(SPEC.read_text(encoding="utf8"))
MANIFEST = yaml.safe_load((ROOT / "docs/manifest.example.yaml").read_text(encoding="utf8"))
BASE = "https://contracts.test/openapi/agenthub.v1.yaml"
registry = Registry().with_resource(BASE, DRAFT202012.create_resource(API))
for path in HERE.glob("*.schema.json"):
    schema = json.loads(path.read_text(encoding="utf8"))
    Validator.check_schema(schema)
    uri = "https://contracts.test/packages/contracts/" + path.name
    registry = registry.with_resource(uri, DRAFT202012.create_resource(schema))


def validator(ref):
    return Validator({"$ref": ref}, registry=registry, format_checker=FormatChecker())


frame = validator("https://contracts.test/packages/contracts/run-message.v1.schema.json")


def test_http_examples():
    validator(BASE + "#/components/schemas/Manifest").validate(MANIFEST)
    for path, methods in API["paths"].items():
        for operation in methods.values():
            for item in [operation.get("requestBody", {}), *operation["responses"].values()]:
                for media in item.get("content", {}).values():
                    if "example" in media:
                        Validator({"$id": BASE, "components": API["components"], **media["schema"]}, registry=registry,
                                  format_checker=FormatChecker()).validate(media["example"])
    listing = API["paths"]["/v1/agents"]["get"]["responses"]["200"]["content"]["application/json"]["example"][0]
    assert listing["digest"] == "sha256:" + hashlib.sha256(rfc8785.dumps(MANIFEST)).hexdigest()
    assert listing["price"] == MANIFEST["spec"]["pricingPlans"][0]


def test_mock_http():
    with ThreadingHTTPServer(("127.0.0.1", 0), Mock) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}/v1"
        try:
            assert json.load(urlopen(base + "/agents"))[0]["slug"] == "invoice-reader"
            run = json.load(urlopen(base + "/runs", data=b"{}"))
            sse = urlopen(base + "/runs/" + run["run_id"] + "/events").read().decode()
            assert json.loads(sse.split("data: ")[1])["state"] == "succeeded"
        finally:
            server.shutdown()
            thread.join()


def uid():
    return str(uuid4())


@pytest.mark.parametrize("kind,extra", [
    ("host.hello", dict(host_id=uid(), agent_version_digests=[])),
    ("host.heartbeat", {}), ("error", dict(code="forbidden", message="denied")),
    ("run.accept", {}), ("run.ack", dict(ack_event_id=uid())),
    ("run.started", {}), ("run.reject", dict(code="offer_rejected")),
    ("run.progress", dict(percent=50)), ("run.result", dict(output={})),
    ("run.failed", dict(code="adapter_failed")), ("run.cancel", {}), ("run.cancelled", {}),
    ("run.offer", dict(rental_id=uid(), idempotency_key=uid(), input={},
                       offer_expires_at="2026-12-20T08:00:10Z", deadline_at="2026-12-20T08:01:00Z",
                       agent_version_digest="sha256:" + "a" * 64, connector_capabilities=[])),
])
def test_frame(kind, extra):
    msg = dict(v=1, type=kind, seq=1, run_id=None, sent_at="2026-12-20T08:00:00Z",
               event_id=uid(), **extra)
    if kind.startswith("run."):
        msg.update(run_id=uid(), lease_id=uid())
    frame.validate(msg)
    for invalid in (dict(seq=0), dict(extra=True), dict(event_id="bad"), dict(v=2)):
        assert not frame.is_valid({**msg, **invalid})
    if kind.startswith("run."):
        assert not frame.is_valid({**msg, "lease_id": None})
    if "code" in msg:
        assert not frame.is_valid({**msg, "code": "unknown"})
