"""Local adapter rehearsal for Duy's own examples. No relay or seller code loading."""

import json
import os
import signal
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event
from time import monotonic
from uuid import UUID, uuid4

PROGRAM = Path(__file__).with_name("local_process.py").resolve()
MAX_OUTPUT = 256 * 1024


@contextmanager
def worker(name, cwd, env):
    argv = [str(PROGRAM), name]
    if os.name == "nt":
        if __package__:
            from . import windows_job
        else:
            import windows_job
        job = str(uuid4())
        handle = windows_job.open_job(job)
        argv = [windows_job.__file__, job, *argv]
    child = None
    try:
        child = subprocess.Popen(
            [sys.executable, *argv],
            cwd=cwd,
            env=env,
            start_new_session=os.name != "nt",
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        yield child
    finally:
        if os.name == "nt":
            windows_job.terminate(handle)
        elif child is not None:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if child is not None:
            if child.poll() is None:
                child.kill()
            child.wait()


def read_output(stream):
    with stream:
        return stream.read(MAX_OUTPUT + 1)


def send(stream, data):
    try:
        with stream:
            stream.write(data)
    except BrokenPipeError:
        pass


def invoke(name: str, payload: dict, run_id: UUID, *, timeout=60, cancel=None):
    cancel = cancel or Event()
    timeout = min(timeout, 60)
    deadline = datetime.now(timezone.utc) + timedelta(seconds=timeout)
    end = monotonic() + timeout
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith("AGENTHUB_")
        or k in {"AGENTHUB_MODEL", "AGENTHUB_MODEL_KEY", "AGENTHUB_FAKE_MODEL"}
    }
    env.update(AGENTHUB_RUN_ID=str(run_id), AGENTHUB_DEADLINE_AT=deadline.isoformat())
    data = json.dumps(payload, allow_nan=False).encode()

    def check_deadline():
        if cancel.is_set() or monotonic() >= end:
            code = "cancelled" if cancel.is_set() else "timed_out"
            raise RuntimeError(f"run_id={run_id} code={code}")

    check_deadline()
    with tempfile.TemporaryDirectory(prefix="agenthub-run-") as cwd:
        env.update(TMP=cwd, TEMP=cwd, TMPDIR=cwd)
        # Drain both pipes concurrently. Terminate the tree before joining blocked I/O.
        with ThreadPoolExecutor(2) as io:
            with worker(name, cwd, env) as child:
                writer = io.submit(send, child.stdin, data)
                reader = io.submit(read_output, child.stdout)
                while True:
                    check_deadline()
                    if reader.done() and len(reader.result()) > MAX_OUTPUT:
                        raise RuntimeError(f"run_id={run_id} code=invalid_output")
                    if child.poll() is not None:
                        break
                    cancel.wait(min(0.02, max(0, end - monotonic())))
        writer.result()
        check_deadline()
        output = reader.result()
        if child.returncode and len(output) <= MAX_OUTPUT:
            raise RuntimeError(f"run_id={run_id} code=adapter_failed")
        try:
            if len(output) > MAX_OUTPUT:
                raise ValueError
            result = json.loads(output.decode("utf8"))
            if not isinstance(result, dict):
                raise ValueError
            json.dumps(result, allow_nan=False, ensure_ascii=False).encode("utf8")
        except (ValueError, RecursionError):
            raise RuntimeError(f"run_id={run_id} code=invalid_output") from None
        return result


if __name__ == "__main__":
    result = invoke(sys.argv[1], json.load(sys.stdin), uuid4())
    print(json.dumps(result))
