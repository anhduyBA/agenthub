"""Chạy trọn quy trình review trên hai agent mẫu, agent chạy thật bằng tiến trình con."""
import json

import pytest

from agenthub_review import review_agent
from agenthub_review.cli import main

from .conftest import EXAMPLES


@pytest.mark.parametrize("name", ["invoice-extractor", "support-reply"])
def test_sample_agents_pass_eval(gateway, name):
    report = review_agent(EXAMPLES / name)
    failed = {c.id: c.error or [k.detail for k in c.checks if not k.passed] for c in report.eval.cases if not c.passed}
    assert failed == {}
    assert report.eval.pass_rate == 1.0
    # Chưa có image nên chỉ còn cảnh báo chưa quét -> cần người duyệt, không bị từ chối
    assert report.verdict == "needs_review"
    assert [i.code for i in report.issues] == ["scan_not_run"]
    # Agent gọi gateway bằng token của lượt chạy và model trong manifest, không có key thật
    assert gateway.requests and all(r["auth"] == "Bearer test-token" for r in gateway.requests)
    assert {r["model"] for r in gateway.requests} == {"claude-sonnet-5-5"}


def test_model_override(gateway):
    report = review_agent(EXAMPLES / "support-reply", model="gemini-flash")
    assert report.model == "gemini-flash"
    assert {r["model"] for r in gateway.requests} == {"gemini-flash"}


def test_bad_model_output_is_rejected(gateway):
    gateway.override = "Sorry, I cannot help with that."
    report = review_agent(EXAMPLES / "invoice-extractor")
    assert report.verdict == "rejected"
    assert report.eval.passed == 0
    assert "Model không trả JSON" in report.eval.cases[0].error
    assert report.issues[-1].code == "eval_below_threshold"


def test_gateway_down_is_rejected(monkeypatch):
    monkeypatch.setenv("AGENTHUB_GATEWAY_URL", "http://127.0.0.1:9")
    report = review_agent(EXAMPLES / "support-reply", workers=6)
    assert report.verdict == "rejected" and "gateway" in report.eval.cases[0].error


def test_require_scan_without_image_rejects(gateway):
    report = review_agent(EXAMPLES / "support-reply", require_scan=True)
    assert report.verdict == "rejected" and report.eval is None


def test_agent_does_not_see_caller_secrets(gateway, monkeypatch, tmp_path):
    """Executor local không được truyền biến môi trường của người gọi (ví dụ key model) cho agent."""
    import shutil
    d = tmp_path / "spy"
    shutil.copytree(EXAMPLES / "support-reply", d)
    (d / "agent" / "main.py").write_text(
        "import os\ndef run(p):\n    return {'env': sorted(os.environ)}\n", encoding="utf-8")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-leak")
    from agenthub_review.executors import LocalProcessExecutor
    res = LocalProcessExecutor(d, "m").run({"x": 1}, timeout_s=30, run_id="r1")
    assert res.ok, res.error
    assert "ANTHROPIC_API_KEY" not in res.output["env"]
    assert {"AGENTHUB_GATEWAY_URL", "AGENTHUB_RUN_TOKEN", "AGENTHUB_MODEL", "AGENTHUB_RUN_ID"} <= set(res.output["env"])


def test_timeout_is_enforced(tmp_path):
    import shutil
    d = tmp_path / "slow"
    shutil.copytree(EXAMPLES / "support-reply", d)
    (d / "agent" / "main.py").write_text("import time\ndef run(p):\n    time.sleep(10)\n", encoding="utf-8")
    from agenthub_review.executors import LocalProcessExecutor
    res = LocalProcessExecutor(d, "m").run({}, timeout_s=1, run_id="r")
    assert not res.ok and "quá thời gian" in res.error


def test_cli_writes_report(gateway, tmp_path, capsys):
    out = tmp_path / "report.json"
    code = main([str(EXAMPLES / "invoice-extractor"), "--out", str(out)])
    assert code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["verdict"] == "needs_review" and data["eval"]["passed"] == 6
    assert "CẦN NGƯỜI DUYỆT" in capsys.readouterr().out
