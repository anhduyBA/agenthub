"""Điểm vào theo ADR 0002: JSON vào stdin, JSON ra stdout, log ra stderr."""
import json
import sys

from .main import run


def _main():
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError("input phải là JSON object")
        out = run(payload)
    except Exception as e:  # noqa: BLE001 - mọi lỗi đều thành run thất bại
        print(f"agent error: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1)
    json.dump(out, sys.stdout, ensure_ascii=False)


_main()
