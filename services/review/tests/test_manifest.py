import json
from pathlib import Path

import pytest

from agenthub_review import InvalidManifest, load_manifest, validate_manifest

EXAMPLE = Path(__file__).resolve().parents[3] / "docs/manifest.example.yaml"


def test_digest_is_canonical(tmp_path):
    raw, digest = load_manifest(EXAMPLE)
    assert digest == "sha256:8b48dc9f6a2018018a7ead895105dc6e17af7a30a8e8b294b9fa29be0ba64995"
    raw["spec"]["pricingPlans"][0]["amountMinor"] = 500.0
    (tmp_path / "agenthub.yaml").write_text(json.dumps(raw, sort_keys=True, indent=4))
    assert load_manifest(tmp_path)[1] == digest
    raw["spec"]["pricingPlans"][0]["amountMinor"] = 501
    assert validate_manifest(raw) != digest


@pytest.mark.parametrize("field,value", [
    ("apiVersion", "old"), ("spec.execution.command", "shell"),
    ("spec.pricingPlans.0.amountMinor", True), ("spec.pricingPlans.0.amountMinor", 1.5),
    ("spec.disclosures.developerCanReadTaskData", False),
    ("spec.execution.timeoutSeconds", 0), ("spec.connectors", [{"scopes": ["drive.write"]}]),
    ("spec.inputSchema.properties.text.type", "bad-type"),
    ("spec.inputSchema.properties.text.$ref", "https://example.org/schema"),
    ("spec.outputSchema.properties.vendor.default", float("nan")),
])
def test_invalid(field, value):
    raw, _ = load_manifest(EXAMPLE)
    obj = raw
    *keys, last = field.split(".")
    for key in keys:
        obj = obj[int(key) if key.isdecimal() else key]
    obj[last] = value
    with pytest.raises(InvalidManifest):
        validate_manifest(raw)


@pytest.mark.parametrize("text", ["a: 1\na: 2", "x: &a [*a]", "!!python/object:os 1", "[]", "1: 2"])
def test_bad_yaml(tmp_path, text):
    (tmp_path / "agenthub.yaml").write_text(text)
    with pytest.raises(InvalidManifest):
        load_manifest(tmp_path)
