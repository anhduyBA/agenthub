"""One local process per invocation. The host owns hard termination and cwd cleanup."""

import contextlib
import json
import os
import signal
import sys
from pathlib import Path
from uuid import UUID

import yaml
from jsonschema import Draft202012Validator, FormatChecker

from model import remaining_seconds

ROOT = Path(__file__).resolve().parent


class Cancelled(BaseException):
    pass


def cancel(*_):
    raise Cancelled


def progress(percent, message):
    """The host forwards this line to the renter. Never put task content in it."""
    line = json.dumps({"percent": percent, "message": message})
    print("AGENTHUB_PROGRESS " + line, file=sys.stderr, flush=True)


def main():
    run_id = UUID(os.environ["AGENTHUB_RUN_ID"])
    signal.signal(signal.SIGTERM, cancel)
    signal.signal(signal.SIGINT, cancel)
    try:
        remaining_seconds()
        name = sys.argv[1]
        if name not in {"invoice-extractor", "support-reply"}:
            raise ValueError
        directory = ROOT / name
        spec = yaml.safe_load((directory / "agenthub.yaml").read_text(encoding="utf8"))[
            "spec"
        ]
        payload = json.loads(sys.stdin.buffer.read().decode("utf8"))
        Draft202012Validator(spec["inputSchema"]).validate(payload)
        sys.path.insert(0, str(directory))
        from agent.main import run

        progress(20, "Input checked, waiting for the model")

        # Provider libraries can emit banners or diagnostics with request content.
        with (
            open(os.devnull, "w") as sink,
            contextlib.redirect_stdout(sink),
            contextlib.redirect_stderr(sink),
        ):
            result = run(payload)
        progress(90, "Checking the result")
        Draft202012Validator(
            spec["outputSchema"], format_checker=FormatChecker()
        ).validate(result)
        output = json.dumps(result, allow_nan=False, ensure_ascii=False).encode("utf8")
        remaining_seconds()
    except Cancelled:
        code = "cancelled"
    except TimeoutError:
        code = "timed_out"
    except Exception:
        code = "adapter_failed"
    else:
        print(f"run_id={run_id} completed", file=sys.stderr)
        sys.stdout.buffer.write(output)
        return 0
    print(f"run_id={run_id} code={code}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
