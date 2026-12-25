"""Kiểm tra khung WSS theo packages/contracts và dựng khung relay gửi đi."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry
from referencing.jsonschema import DRAFT202012

# Repo: <gốc>/packages/contracts. Image API: /app/packages/contracts.
CONTRACTS = next(
    path
    for parent in Path(__file__).resolve().parents
    if (path := parent / "packages/contracts").is_dir()
)

if not {"date-time", "uri", "uuid"} <= FormatChecker.checkers.keys():
    # Thiếu bộ kiểm thì output sai schema vẫn bị thu tiền, nên không cho API khởi động.
    raise RuntimeError("Install jsonschema[format-nongpl]")


def _load(name: str) -> dict[str, Any]:
    return json.loads((CONTRACTS / name).read_text(encoding="utf8"))


def _resource(name: str):
    path = CONTRACTS / name
    return path.as_uri(), DRAFT202012.create_resource(_load(name))


FRAME = Draft202012Validator(
    {"$ref": (CONTRACTS / "run-message.v1.schema.json").as_uri()},
    registry=Registry().with_resources(
        [
            _resource("run-message.v1.schema.json"),
            _resource("error-code.v1.schema.json"),
        ]
    ),
    format_checker=FormatChecker(),
)
TRANSITIONS: dict[str, list[str]] = _load("run-state.v1.schema.json")["x-transitions"]
HOST_FRAMES = {
    "run.accept",
    "run.reject",
    "run.started",
    "run.progress",
    "run.result",
    "run.failed",
    "run.cancelled",
}


def reject_nonfinite(value: str):
    raise ValueError(f"Non-finite number {value}")


def parse_frame(raw: str) -> dict[str, Any] | None:
    """Khung hợp lệ theo schema, hoặc None."""
    try:
        frame = json.loads(raw, parse_constant=reject_nonfinite)
        return frame if FRAME.is_valid(frame) else None
    except (ValueError, RecursionError):
        return None


def storable(value: Any) -> bool:
    """Postgres JSONB không nhận NUL, surrogate lẻ, NaN và vô cực (kể cả 1e400)."""
    try:
        text = json.dumps(value, ensure_ascii=False, allow_nan=False)
        text.encode()
    except (ValueError, RecursionError):
        return False
    # Bỏ các cặp gạch chéo trước, để chữ "\\u0000" bình thường không bị nhầm là NUL.
    return r"\u0000" not in text.replace(r"\\", "")


def matches(schema: dict[str, Any], value: Any) -> bool:
    try:
        return storable(value) and Draft202012Validator(
            schema, format_checker=FormatChecker()
        ).is_valid(value)
    except RecursionError:
        return False


def fingerprint(value: Any) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def frame(kind: str, run_id: UUID | None, seq: int, **fields: Any) -> dict[str, Any]:
    return {
        "v": 1,
        "type": kind,
        "event_id": str(uuid4()),
        "run_id": str(run_id) if run_id else None,
        "seq": seq,
        "sent_at": datetime.now(UTC).isoformat(),
        **fields,
    }
