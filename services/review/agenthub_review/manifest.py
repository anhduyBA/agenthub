"""Validate before publishing. The same canonical bytes are used for storage and identity."""

import hashlib
import json
from pathlib import Path

import rfc8785
import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError

SCHEMA = Path(__file__).with_name("manifest.v1alpha1.schema.json")
if not SCHEMA.exists():  # editable checkout
    SCHEMA = Path(__file__).resolve().parents[3] / "packages/contracts" / SCHEMA.name
VALIDATOR = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf8")))


class InvalidManifest(ValueError):
    code = "invalid_manifest"


class ManifestLoader(yaml.SafeLoader):
    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise InvalidManifest("Aliases are not supported")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep=deep)
        if len(mapping) != len(node.value):
            raise InvalidManifest("Duplicate mapping key")
        return mapping


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise InvalidManifest("Duplicate mapping key")
    return obj


def check_json(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise InvalidManifest("Object keys must be strings")
            if key in {"$ref", "$dynamicRef", "$recursiveRef"}:
                raise InvalidManifest("Inline embedded schemas in v1alpha1")
            if key == "$schema" and item != Draft202012Validator.META_SCHEMA["$id"]:
                raise InvalidManifest(
                    "Only Draft 2020-12 embedded schemas are supported"
                )
            check_json(item)
    elif isinstance(value, list):
        for item in value:
            check_json(item)
    elif value is not None and type(value) not in (str, int, float, bool):
        raise InvalidManifest("Only JSON values are supported")


def validate_manifest(raw: dict) -> str:
    """Return the canonical digest or raise InvalidManifest without echoing user data."""
    try:
        check_json(raw)
        VALIDATOR.validate(raw)
        spec = raw["spec"]
        for schema in [
            spec["inputSchema"],
            spec["outputSchema"],
            *(c["configSchema"] for c in spec["connectors"]),
        ]:
            Draft202012Validator.check_schema(schema)
        canonical = rfc8785.dumps(raw)
    except (SchemaError, ValidationError) as exc:
        raise InvalidManifest(f"Schema violation at {exc.json_path}") from None
    except (rfc8785.CanonicalizationError, RecursionError, UnicodeError):
        raise InvalidManifest("Cannot canonicalize manifest") from None
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


def load_manifest(path: Path) -> tuple[dict, str]:
    """Load YAML or JSON from an explicit file or the agent directory."""
    path = Path(path)
    if path.is_dir():
        path = path / "agenthub.yaml"
    try:
        text = path.read_text(encoding="utf8")
        if path.suffix.lower() == ".json":
            # YAML 1.1 can silently turn JSON numbers such as 5e2 into strings.
            raw = json.loads(text, object_pairs_hook=unique_object)
        else:
            raw = yaml.load(text, Loader=ManifestLoader)
    except (OSError, yaml.YAMLError, RecursionError, ValueError, OverflowError):
        raise InvalidManifest("Cannot read manifest as unambiguous YAML/JSON") from None
    return raw, validate_manifest(raw)
