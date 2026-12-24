import json
import os
import secrets
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from agenthub_review import load_manifest
from agenthub_review.checks import run_check

from agents.examples import sample_host

ROOT = Path(__file__).parent
INVOICE = "invoice-extractor"


def cases(name):
    return [
        json.loads(line)
        for line in (ROOT / name / "eval/cases.jsonl")
        .read_text(encoding="utf8")
        .splitlines()
    ]


@pytest.mark.parametrize("name", [INVOICE, "support-reply"])
def test_examples(name, monkeypatch):
    monkeypatch.setenv("AGENTHUB_FAKE_MODEL", "1")
    monkeypatch.delenv("AGENTHUB_MODEL_KEY", raising=False)
    _, digest = load_manifest(ROOT / name)
    if name == INVOICE:
        assert (
            digest == load_manifest(ROOT.parents[1] / "docs/manifest.example.yaml")[1]
        )
    for case in cases(name):
        result = sample_host.invoke(name, case["input"], uuid4())
        for check in case["checks"]:
            assert run_check(result, check).passed, (case["id"], check)


def process(tmp_path, data, seconds=60):
    run_id = str(uuid4())
    deadline = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    env = dict(
        os.environ,
        AGENTHUB_RUN_ID=run_id,
        AGENTHUB_DEADLINE_AT=deadline.isoformat(),
        AGENTHUB_FAKE_MODEL="1",
    )
    result = subprocess.run(
        [sys.executable, str(sample_host.PROGRAM), INVOICE],
        cwd=tmp_path,
        input=data,
        capture_output=True,
        env=env,
        timeout=20,
    )
    assert run_id.encode() in result.stderr
    assert not result.stdout and result.returncode != 0
    return result.stderr


def test_invalid_and_expired(tmp_path):
    assert b"private" not in process(tmp_path, b'{"text":"private"}')
    assert b"timed_out" in process(tmp_path, b"{}", -1)
    assert b"adapter_failed" in process(tmp_path, b"[]")


@pytest.mark.parametrize("cancelled", [False, True])
def test_stops_and_cleans_up(monkeypatch, tmp_path, cancelled):
    program = tmp_path / "slow.py"
    marker = tmp_path / "cwd"
    program.write_text(
        "import pathlib,time\npathlib.Path(__file__).with_name('cwd').write_text(str(pathlib.Path.cwd()))\ntime.sleep(30)\n"
    )
    monkeypatch.setattr(sample_host, "PROGRAM", program)
    cancel = Event()
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(
            sample_host.invoke,
            INVOICE,
            {},
            uuid4(),
            timeout=10 if cancelled else 2,
            cancel=cancel,
        )
        end = monotonic() + 5
        while not marker.exists() and monotonic() < end:
            sleep(0.02)
        assert marker.exists()
        if cancelled:
            cancel.set()
        with pytest.raises(
            RuntimeError, match="cancelled" if cancelled else "timed_out"
        ):
            future.result(timeout=5)
    assert not Path(marker.read_text()).exists()


def test_local_provider_call(monkeypatch, tmp_path):
    # Exercise the live branch with a local module, no SDK, key or external traffic.
    (tmp_path / "litellm.py").write_text("""
import os
from types import SimpleNamespace as Result
def completion(**kwargs):
    assert kwargs['model'] == os.environ['AGENTHUB_MODEL']
    assert kwargs['api_key'] == os.environ['AGENTHUB_MODEL_KEY']
    assert 0 < kwargs['timeout'] <= 60 and kwargs['num_retries'] == 0
    assert 'AGENTHUB_DEVICE_TOKEN' not in os.environ
    print('provider diagnostic')
    return Result(choices=[Result(message=Result(content='{"total":"HK$55.00","currency":"HKD"}'))])
""")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.delenv("AGENTHUB_FAKE_MODEL", raising=False)
    monkeypatch.setenv("AGENTHUB_MODEL", "test/provider")
    monkeypatch.setenv("AGENTHUB_MODEL_KEY", secrets.token_urlsafe())
    monkeypatch.setenv("AGENTHUB_DEVICE_TOKEN", secrets.token_urlsafe())
    assert (
        sample_host.invoke(INVOICE, {"text": "TOTAL HK$55.00"}, uuid4())["total"] == 55
    )


@pytest.mark.parametrize("data", [b'{"text":"private"', b"\xff", b"{}{}"])
def test_malformed_stdin(tmp_path, data):
    logs = process(tmp_path, data)
    assert b"adapter_failed" in logs and b"private" not in logs


@pytest.mark.parametrize(
    "output", [b"not json", b"[]", b"{}{}", b"\xff", b'{"n":NaN}', b'{"n":1e999}']
)
def test_invalid_stdout(tmp_path, monkeypatch, output):
    program = tmp_path / "bad.py"
    program.write_text(f"import sys; sys.stdout.buffer.write({output!r})")
    monkeypatch.setattr(sample_host, "PROGRAM", program)
    with pytest.raises(RuntimeError, match="code=invalid_output"):
        sample_host.invoke(INVOICE, {}, uuid4())


def test_oversized_output_stops_writer(tmp_path, monkeypatch):
    program = tmp_path / "flood.py"
    program.write_text(
        "import sys, time, pathlib\n"
        "pathlib.Path(__file__).with_name('cwd').write_text(str(pathlib.Path.cwd()))\n"
        "sys.stdout.buffer.write(b'{}' + b' ' * 300000)\n"
        "sys.stdout.flush()\ntime.sleep(15)\n"
    )
    monkeypatch.setattr(sample_host, "PROGRAM", program)
    with pytest.raises(RuntimeError, match="code=invalid_output"):
        sample_host.invoke(INVOICE, {}, uuid4(), timeout=4)
    assert not Path((tmp_path / "cwd").read_text()).exists()


def test_private_workspaces(tmp_path, monkeypatch):
    program = tmp_path / "workspace.py"
    program.write_text(
        "import json, pathlib, tempfile\n"
        "print(json.dumps(dict(cwd=str(pathlib.Path.cwd()), tmp=tempfile.gettempdir())))"
    )
    monkeypatch.setattr(sample_host, "PROGRAM", program)
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda _: sample_host.invoke(INVOICE, {}, uuid4()), range(2))
        )
    assert results[0]["cwd"] != results[1]["cwd"]
    for result in results:
        # macOS reaches its temp folder through a symlink.
        assert Path(result["cwd"]).resolve() == Path(result["tmp"]).resolve()
        assert not Path(result["cwd"]).exists()


def test_cancel_process_tree_with_blocked_stdin(tmp_path, monkeypatch):
    program = tmp_path / "parent.py"
    marker = tmp_path / "ready"
    descendant = (
        f"import pathlib,time; pathlib.Path({str(marker)!r}).touch(); "
        "time.sleep(1); pathlib.Path('orphan').touch(); time.sleep(10)"
    )
    program.write_text(
        f"import subprocess,sys,time; subprocess.Popen([sys.executable, '-c', {descendant!r}]); time.sleep(10)"
    )
    monkeypatch.setattr(sample_host, "PROGRAM", program)
    cancel = Event()
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(
            sample_host.invoke, INVOICE, {"text": "x" * 200000}, uuid4(), cancel=cancel
        )
        end = monotonic() + 5
        while not marker.exists() and monotonic() < end:
            sleep(0.02)
        cancel.set()
        assert marker.exists()
        with pytest.raises(RuntimeError, match="code=cancelled"):
            future.result(timeout=3)
