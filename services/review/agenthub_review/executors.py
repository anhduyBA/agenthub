"""Cách chạy một lượt agent theo ADR 0002 (JSON vào stdin, JSON ra stdout).

- LocalProcessExecutor: chạy `python -m agent` ngay trên máy. CHỈ dùng khi dev và trong CI,
  vì không cô lập: code của agent chạy với quyền của người gọi.
- DockerExecutor: chạy image đã build, không có mạng trừ network chỉ định.
- Sandbox của Châu (gVisor + proxy chỉ ra gateway) cài cùng interface `Executor` và
  thay DockerExecutor khi chạy trên nền tảng thật.
"""
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

MAX_OUTPUT_BYTES = 1_000_000


@dataclass
class ExecResult:
    ok: bool
    output: dict[str, Any] | None
    error: str | None
    duration_ms: int
    stderr: str = ""


class Executor(Protocol):
    def run(self, payload: dict, *, timeout_s: float, run_id: str) -> ExecResult: ...


def platform_env(model: str | None, run_id: str) -> dict[str, str]:
    """Biến môi trường nền tảng cấp cho agent. Không bao giờ chứa key model thật."""
    return {
        "AGENTHUB_GATEWAY_URL": os.environ.get("AGENTHUB_GATEWAY_URL", ""),
        "AGENTHUB_RUN_TOKEN": os.environ.get("AGENTHUB_EVAL_RUN_TOKEN", "eval-local"),
        "AGENTHUB_MODEL": model or "",
        "AGENTHUB_RUN_ID": run_id,
    }


def _finish(proc_stdout: bytes, proc_stderr: bytes, code: int, started: float) -> ExecResult:
    ms = int((time.monotonic() - started) * 1000)
    stderr = proc_stderr.decode("utf-8", "replace")[-4000:]
    if code != 0:
        last = stderr.strip().splitlines()[-1] if stderr.strip() else ""
        return ExecResult(False, None, f"agent thoát với mã {code}: {last}"[:500], ms, stderr)
    if len(proc_stdout) > MAX_OUTPUT_BYTES:
        return ExecResult(False, None, "output vượt 1 MB", ms, stderr)
    try:
        out = json.loads(proc_stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ExecResult(False, None, "stdout không phải JSON", ms, stderr)
    if not isinstance(out, dict):
        return ExecResult(False, None, "output phải là JSON object", ms, stderr)
    return ExecResult(True, out, None, ms, stderr)


def _run(cmd, payload, env, timeout_s, cwd=None) -> ExecResult:
    started = time.monotonic()
    try:
        proc = subprocess.run(cmd, input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                              capture_output=True, env=env, cwd=cwd, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return ExecResult(False, None, f"quá thời gian {timeout_s:g}s",
                          int((time.monotonic() - started) * 1000))
    except OSError as e:
        return ExecResult(False, None, f"không chạy được agent: {e}", 0)
    return _finish(proc.stdout, proc.stderr, proc.returncode, started)


class LocalProcessExecutor:
    def __init__(self, agent_dir: Path, model: str | None, python: str = sys.executable):
        self.agent_dir, self.model, self.python = Path(agent_dir), model, python

    def run(self, payload, *, timeout_s, run_id):
        env = platform_env(self.model, run_id)
        # Chỉ giữ biến hệ thống tối thiểu; không truyền key hay biến khác của người gọi
        for k in ("PATH", "SYSTEMROOT", "TEMP", "TMP"):
            if k in os.environ:
                env[k] = os.environ[k]
        # -E -s: bỏ biến PYTHON* và site-packages của người dùng; không dùng -I vì -I
        # bỏ thư mục hiện tại khỏi sys.path nên `-m agent` không tìm thấy package
        cmd = [self.python, "-X", "utf8", "-B", "-E", "-s", "-m", "agent"]
        return _run(cmd, payload, env, timeout_s, cwd=self.agent_dir)


class DockerExecutor:
    def __init__(self, image: str, model: str | None, network: str = "none",
                 cpu: float = 1.0, memory_mi: float = 512):
        self.image, self.model, self.network = image, model, network
        self.cpu, self.memory_mi = cpu, memory_mi

    def run(self, payload, *, timeout_s, run_id):
        env = platform_env(self.model, run_id)
        cmd = ["docker", "run", "--rm", "-i", "--network", self.network,
               "--cpus", str(self.cpu), "--memory", f"{int(self.memory_mi)}m",
               "--read-only", "--tmpfs", "/tmp:size=64m", "--cap-drop", "ALL",
               "--security-opt", "no-new-privileges", "--pids-limit", "128"]
        for k, v in env.items():
            cmd += ["-e", f"{k}={v}"]
        cmd.append(self.image)
        return _run(cmd, payload, os.environ.copy(), timeout_s + 10)
