from agenthub_review import scan
from agenthub_review.scan import ScanPolicy, summarize

REPORT = {"Results": [{"Target": "python:3.12-slim", "Vulnerabilities": [
    {"VulnerabilityID": "CVE-1", "Severity": "HIGH", "PkgName": "openssl"},
    {"VulnerabilityID": "CVE-2", "Severity": "CRITICAL", "PkgName": "zlib", "FixedVersion": "1.3.1"},
    {"VulnerabilityID": "CVE-3", "Severity": "LOW", "PkgName": "bash"},
]}, {"Target": "requirements.txt", "Vulnerabilities": None}]}


def test_summarize_fails_on_critical():
    s = summarize(REPORT, ScanPolicy(), image="img", scanner="trivy")
    assert s.status == "failed" and s.counts["CRITICAL"] == 1 and s.counts["HIGH"] == 1
    assert s.top[0]["id"] == "CVE-2"  # nặng nhất lên đầu


def test_summarize_passes_with_relaxed_policy():
    assert summarize(REPORT, ScanPolicy(max_critical=1), image="i", scanner="t").status == "passed"
    assert summarize({"Results": []}, ScanPolicy(), image="i", scanner="t").status == "passed"


def test_skipped_without_scanner(monkeypatch):
    monkeypatch.setattr(scan.shutil, "which", lambda _: None)
    assert scan.scan_image("img").status == "skipped"
