"""Run protocol v1 frames, checked against the shared schema in both directions."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry
from referencing.jsonschema import DRAFT202012

MAX_FRAME_BYTES = 256 * 1024
_FRAME = "run-message.v1.schema.json"
_FOLDER = Path(__file__).resolve().parent
if not (_FOLDER / _FRAME).exists():  # editable checkout
    _FOLDER = _FOLDER.parents[1] / "contracts"


def _resource(name: str):
    path = _FOLDER / name
    schema = json.loads(path.read_text(encoding="utf8"))
    return path.as_uri(), DRAFT202012.create_resource(schema)


FRAME = Draft202012Validator(
    {"$ref": (_FOLDER / _FRAME).as_uri()},
    registry=Registry().with_resources(
        [_resource(_FRAME), _resource("error-code.v1.schema.json")]
    ),
    format_checker=FormatChecker(),
)


def parse(raw: str | bytes) -> dict[str, Any] | None:
    """A valid frame, or None. Never raise with frame content in the message."""
    try:
        frame = json.loads(raw)
        return frame if FRAME.is_valid(frame) else None
    except (ValueError, RecursionError):
        return None


def build(kind: str, run_id: str | None, seq: int, **fields: Any) -> tuple[str, str]:
    """Return (event_id, text). Raise ValueError if the relay would refuse the frame."""
    event_id = str(uuid4())
    frame = {
        "v": 1,
        "type": kind,
        "event_id": event_id,
        "run_id": run_id,
        "seq": seq,
        "sent_at": datetime.now(UTC).isoformat(),
        **fields,
    }
    if not FRAME.is_valid(frame):
        raise ValueError(f"invalid {kind} frame")
    text = json.dumps(frame, ensure_ascii=False, allow_nan=False)
    if len(text.encode()) > MAX_FRAME_BYTES:  # A lone surrogate also fails here.
        raise ValueError(f"{kind} frame is too large")
    return event_id, text
