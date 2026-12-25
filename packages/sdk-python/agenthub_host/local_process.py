"""Run one configured agent process with JSON stdin/stdout on a developer machine.

This is an internal Host component. It does not parse manifests, authenticate a
device, speak the relay protocol, or sandbox code supplied by the developer.
"""

from __future__ import annotations

import json
import logging
import math
import os
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

from .models import LocalRunRequest, LocalRunResult

if os.name == "nt":
    from . import windows_job

MAX_STDOUT_BYTES = 1024 * 1024
MAX_STDERR_BYTES = 1024 * 1024
MAX_STDERR_TAIL_BYTES = 64 * 1024
POLL_SECONDS = 0.02
KILL_GRACE_SECONDS = 5  # BR-45
PROGRESS_MIN_INTERVAL_SECONDS = 1.0  # BR-45
PROGRESS_MARK = b"AGENTHUB_PROGRESS "

logger = logging.getLogger(__name__)


def _prepare(request: LocalRunRequest) -> bytes:
    if not isinstance(request.run_id, str) or not request.run_id.strip():
        raise ValueError("run_id must be a non-empty string")
    if not isinstance(request.command, (list, tuple)) or not request.command:
        raise ValueError("command must be a non-empty argv list")
    if any(
        not isinstance(arg, str) or not arg or "\x00" in arg for arg in request.command
    ):
        raise ValueError("each command argument must be a non-empty string without NUL")
    if not Path(request.agent_dir).is_dir():
        raise ValueError("agent_dir must be an existing directory")
    if not isinstance(request.input, dict):
        raise ValueError("input must be a JSON object")
    if (
        not isinstance(request.timeout_seconds, (int, float))
        or not math.isfinite(request.timeout_seconds)
        or request.timeout_seconds <= 0
    ):
        raise ValueError("timeout_seconds must be positive and finite")
    for key, value in request.environment.items():
        if (
            not isinstance(key, str)
            or not key
            or "=" in key
            or "\x00" in key
            or not isinstance(value, str)
            or "\x00" in value
        ):
            raise ValueError("environment must contain valid string keys and values")
    try:
        return json.dumps(request.input, ensure_ascii=False, allow_nan=False).encode(
            "utf-8"
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("input must be JSON serializable") from exc


def _environment(request: LocalRunRequest, work_dir: Path) -> dict[str, str]:
    # The developer opts in to agent credentials through request.environment.
    # Do not silently give the agent every variable held by the Host process.
    env = {
        key: os.environ[key]
        for key in ("PATH", "SYSTEMROOT", "WINDIR")
        if key in os.environ
    }
    env.update(request.environment)
    env.update(
        {
            "AGENTHUB_RUN_ID": request.run_id,
            "AGENTHUB_WORK_DIR": str(work_dir),
            "TMPDIR": str(work_dir),
            "TMP": str(work_dir),
            "TEMP": str(work_dir),
        }
    )
    return env


def _stderr_tail(path: Path) -> str:
    with path.open("rb") as stream:
        stream.seek(0, os.SEEK_END)
        stream.seek(max(0, stream.tell() - MAX_STDERR_TAIL_BYTES))
        return stream.read().decode("utf-8", "replace")


def _reject_nonfinite(value: str) -> None:
    raise ValueError("non-finite JSON number: " + value)


def _progress(line: bytes) -> Optional[tuple[int, str]]:
    """Read one `AGENTHUB_PROGRESS {"percent": 40, "message": "..."}` stderr line."""
    if not line.startswith(PROGRESS_MARK):
        return None
    try:
        value = json.loads(line[len(PROGRESS_MARK) :])
        percent, message = value["percent"], value.get("message", "")
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None
    if type(percent) is not int or not 0 <= percent <= 100:
        return None
    if not isinstance(message, str):
        return None
    # isprintable drops control characters and lone surrogates the relay refuses.
    return percent, "".join(c for c in message if c.isprintable())[:500]


class LocalRunHandle:
    """Thread-safe handle for one already-started local run."""

    def __init__(
        self,
        request: LocalRunRequest,
        process: Optional[subprocess.Popen],
        temp_dir: Optional[tempfile.TemporaryDirectory],
        started: float,
        payload: bytes = b"",
        result: Optional[LocalRunResult] = None,
        job: "Optional[windows_job.Job]" = None,
    ):
        self._request = request
        self._process = process
        self._temp_dir = temp_dir
        self._job = job
        self._started = started
        self._payload = payload
        self._reason: Optional[str] = None
        self._result = result
        self._lock = threading.Lock()
        self._done = threading.Event()
        if result is not None:
            self._done.set()
        else:
            threading.Thread(
                target=self._run, name="agenthub-run-wait", daemon=True
            ).start()
            threading.Thread(
                target=self._watch_output, name="agenthub-run-output", daemon=True
            ).start()

    def wait(self, timeout: Optional[float] = None) -> LocalRunResult:
        """Wait for the final result; a caller timeout does not cancel the run."""
        if not self._done.wait(timeout):
            raise TimeoutError("local run has not finished")
        assert self._result is not None
        return self._result

    def cancel(self) -> None:
        """Request cancellation. Repeated calls and calls after completion are safe."""
        self._stop("cancelled")

    def _stop(self, reason: str) -> None:
        with self._lock:
            if (
                self._done.is_set()
                or self._reason is not None
                or self._process is None
                or self._process.poll() is not None
            ):
                return
            self._reason = reason
            process = self._process

        if self._job is not None:
            self._job.terminate()
            return
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except OSError:
            pass
        until = time.monotonic() + KILL_GRACE_SECONDS
        while process.poll() is None and time.monotonic() < until:
            time.sleep(POLL_SECONDS)
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass

    def _kill_descendants(self) -> None:
        """The leader may exit after spawning a background child. A run owns its
        whole process tree, so do not leave that child running."""
        assert self._process is not None
        if self._job is not None:
            self._job.terminate()
            return
        try:
            os.killpg(self._process.pid, signal.SIGKILL)
        except OSError:
            pass

    def _remove_workspace(self) -> None:
        assert self._temp_dir is not None
        # Windows frees the files of a terminated process a moment later.
        for wait in (0.05, 0.2, 1, None):
            try:
                self._temp_dir.cleanup()
                return
            except OSError:
                if wait is None:
                    logger.exception(
                        "Could not remove temporary files for run_id=%s",
                        self._request.run_id,
                    )
                else:
                    time.sleep(wait)

    def _watch_output(self) -> None:
        assert self._temp_dir is not None
        output_path = Path(self._temp_dir.name) / "stdout"
        stderr_path = Path(self._temp_dir.name) / "stderr"
        report = self._request.on_progress
        offset, partial = 0, b""
        latest, next_report = None, 0.0
        while not self._done.wait(POLL_SECONDS):
            try:
                if output_path.stat().st_size > MAX_STDOUT_BYTES:
                    self._stop("output_too_large")
                    return
                if stderr_path.stat().st_size > MAX_STDERR_BYTES:
                    self._stop("stderr_too_large")
                    return
                if report is None:
                    continue
                with stderr_path.open("rb") as stream:
                    stream.seek(offset)
                    data = stream.read()
            except OSError:
                return
            offset += len(data)
            *lines, partial = (partial + data).split(b"\n")
            for line in lines:
                latest = _progress(line) or latest
            if latest is not None and time.monotonic() >= next_report:
                report(*latest)
                latest = None
                next_report = time.monotonic() + PROGRESS_MIN_INTERVAL_SECONDS

    def _run(self) -> None:
        assert self._process is not None and self._temp_dir is not None
        process = self._process
        work_dir = Path(self._temp_dir.name)
        try:
            try:
                process.communicate(
                    input=self._payload, timeout=self._request.timeout_seconds
                )
            except subprocess.TimeoutExpired:
                self._stop("timed_out")
                process.communicate()

            self._kill_descendants()

            with self._lock:
                reason = self._reason
            stdout_path = work_dir / "stdout"
            stderr = _stderr_tail(work_dir / "stderr")
            exit_code = process.returncode
            output = None
            error_code = None
            status = "failed"
            if reason in ("cancelled", "timed_out"):
                status, error_code = reason, reason
            elif (
                reason == "output_too_large"
                or stdout_path.stat().st_size > MAX_STDOUT_BYTES
            ):
                error_code = "output_too_large"
            elif (
                reason == "stderr_too_large"
                or (work_dir / "stderr").stat().st_size > MAX_STDERR_BYTES
            ):
                error_code = "stderr_too_large"
            elif exit_code != 0:
                error_code = "nonzero_exit"
            else:
                try:
                    candidate = json.loads(
                        stdout_path.read_bytes().decode("utf-8"),
                        parse_constant=_reject_nonfinite,
                    )
                    if not isinstance(candidate, dict):
                        raise ValueError("output is not a JSON object")
                    output = candidate
                    status = "succeeded"
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                    error_code = "invalid_output"
            result = LocalRunResult(
                self._request.run_id,
                status,
                output,
                error_code,
                exit_code,
                int((time.monotonic() - self._started) * 1000),
                stderr,
            )
        except Exception:
            logger.exception(
                "Local agent execution failed for run_id=%s", self._request.run_id
            )
            result = LocalRunResult(
                self._request.run_id,
                "failed",
                None,
                "adapter_error",
                process.poll(),
                int((time.monotonic() - self._started) * 1000),
                "",
            )
        finally:
            self._remove_workspace()
        self._result = result
        self._done.set()
        logger.info(
            "Local run finished run_id=%s status=%s error_code=%s duration_ms=%d",
            result.run_id,
            result.status,
            result.error_code,
            result.duration_ms,
        )


class LocalProcessAdapter:
    """Start a local process using explicit developer-provided agent configuration."""

    def start(self, request: LocalRunRequest) -> LocalRunHandle:
        payload = _prepare(request)
        started = time.monotonic()
        temp_dir = tempfile.TemporaryDirectory(prefix="agenthub-run-")
        work_dir = Path(temp_dir.name)
        process = job = None
        try:
            with (
                (work_dir / "stdout").open("wb") as stdout,
                (work_dir / "stderr").open("wb") as stderr,
            ):
                process = subprocess.Popen(
                    list(request.command),
                    stdin=subprocess.PIPE,
                    stdout=stdout,
                    stderr=stderr,
                    cwd=request.agent_dir,
                    env=_environment(request, work_dir),
                    start_new_session=(os.name != "nt"),
                    creationflags=(
                        subprocess.CREATE_NEW_PROCESS_GROUP
                        | windows_job.CREATE_SUSPENDED
                        if os.name == "nt"
                        else 0
                    ),
                )
            if os.name == "nt":
                job = windows_job.Job(int(process._handle))
        except OSError:
            if process is not None:
                process.kill()
                process.communicate()
            temp_dir.cleanup()
            logger.warning("Could not start local agent run_id=%s", request.run_id)
            result = LocalRunResult(
                request.run_id,
                "failed",
                None,
                "spawn_failed",
                None,
                int((time.monotonic() - started) * 1000),
                "",
            )
            return LocalRunHandle(request, None, None, started, result=result)
        return LocalRunHandle(
            request, process, temp_dir, started, payload=payload, job=job
        )
