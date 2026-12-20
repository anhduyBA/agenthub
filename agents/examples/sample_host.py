"""Local adapter rehearsal for Duy's own examples. No relay or seller code loading."""

import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event
from time import monotonic
from uuid import UUID, uuid4

PROGRAM = Path(__file__).with_name("local_process.py").resolve()


def invoke(name: str, payload: dict, run_id: UUID, *, timeout=60, cancel=None):
    cancel = cancel or Event()
    timeout = min(timeout, 60)
    deadline = datetime.now(timezone.utc) + timedelta(seconds=timeout)
    end = monotonic() + timeout
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("AGENTHUB_")
        or k in {"AGENTHUB_MODEL", "AGENTHUB_MODEL_KEY", "AGENTHUB_FAKE_MODEL"}
    }
    env.update(AGENTHUB_RUN_ID=str(run_id), AGENTHUB_DEADLINE_AT=deadline.isoformat())
    data = json.dumps(payload).encode()
    if cancel.is_set() or monotonic() >= end:
        code = "cancelled" if cancel.is_set() else "timed_out"
        raise RuntimeError(f"run_id={run_id} code={code}")
    with tempfile.TemporaryDirectory(prefix="agenthub-run-") as cwd:
        with subprocess.Popen(
            [sys.executable, str(PROGRAM), name],
            cwd=cwd,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as child:
            try:
                while True:
                    if cancel.is_set() or monotonic() >= end:
                        code = "cancelled" if cancel.is_set() else "timed_out"
                        raise RuntimeError(f"run_id={run_id} code={code}")
                    try:
                        output, logs = child.communicate(data, timeout=0.1)
                        break
                    except subprocess.TimeoutExpired:
                        data = None  # communicate resumes the pending pipe operation
            finally:
                if child.poll() is None:
                    child.kill()
                    child.communicate()
            sys.stderr.buffer.write(logs)
            if child.returncode:
                raise RuntimeError(f"run_id={run_id} code=adapter_failed")
            return json.loads(output)


if __name__ == "__main__":
    result = invoke(sys.argv[1], json.load(sys.stdin), uuid4())
    print(json.dumps(result))
