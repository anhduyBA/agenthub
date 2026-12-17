import shutil

import pytest
import yaml

from agenthub_review.manifest import load_manifest, parse_duration_s, parse_memory_mi

from .conftest import EXAMPLES


@pytest.mark.parametrize("name", ["invoice-extractor", "support-reply"])
def test_sample_manifests_are_clean(name):
    mf, issues = load_manifest(EXAMPLES / name)
    assert [i for i in issues if i.severity == "error"] == []
    assert mf.name == name and mf.model == "claude-sonnet-5-5"
    assert len(mf.cases) >= 5 and mf.pass_threshold == 0.8 and mf.timeout_s == 60


def test_units():
    assert parse_memory_mi("2Gi") == 2048 and parse_memory_mi("512Mi") == 512 and parse_memory_mi("lots") is None
    assert parse_duration_s("10m") == 600 and parse_duration_s(30) == 30 and parse_duration_s("x") is None


@pytest.fixture
def agent(tmp_path):
    dst = tmp_path / "a"
    shutil.copytree(EXAMPLES / "invoice-extractor", dst)

    def edit(**changes):
        p = dst / "agenthub.yaml"
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        data.update(changes)
        p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
        _, issues = load_manifest(dst)
        return {i.code for i in issues if i.severity == "error"}, {i.code for i in issues if i.severity == "warning"}
    return edit


def test_policy_violations(agent):
    assert "name_invalid" in agent(name="Bad Name")[0]
    assert "version_invalid" in agent(version="v1")[0]
    assert "runtime_unsupported" in agent(runtime="node20")[0]
    assert {"cpu_limit", "memory_limit", "timeout_limit"} <= agent(
        resources={"cpu": 8, "memory": "64Gi", "timeout": "2h"})[0]
    assert "connector_unknown" in agent(connectors=["bank.transfer"])[0]
    assert "pricing_price" in agent(pricing=[{"plan": "per_run", "price_usd": 0}])[0]
    assert "eval_path" in agent(eval="../../../etc/passwd")[0]
    assert "eval_missing" in agent(eval=None)[0]


def test_write_scope_is_warning(agent):
    errors, warnings = agent(connectors=["gdrive.write"])
    assert not errors and "connector_write_scope" in warnings


def test_too_few_cases(agent, tmp_path):
    cases = tmp_path / "a" / "eval" / "cases.jsonl"
    cases.write_text("\n".join(cases.read_text(encoding="utf-8").splitlines()[:2]), encoding="utf-8")
    assert "eval_too_few" in agent()[0]


def test_missing_manifest(tmp_path):
    mf, issues = load_manifest(tmp_path)
    assert mf is None and issues[0].code == "manifest_missing"
