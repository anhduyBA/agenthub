"""Quét lỗ hổng image bằng Trivy.

Dùng binary `trivy` nếu có trên PATH, không thì chạy image aquasec/trivy qua Docker.
Không có cả hai thì bỏ qua quét (status=skipped): review sẽ ra needs_review, hoặc
rejected nếu gọi với require_scan=True như trên nền tảng thật.
"""
import json
import shutil
import subprocess
from dataclasses import dataclass

from .models import ScanSummary

SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")


@dataclass
class ScanPolicy:
    max_critical: int = 0
    max_high: int | None = 5  # None = không giới hạn


def _trivy_cmd(image: str) -> tuple[list[str], str] | None:
    args = ["image", "--quiet", "--format", "json", "--scanners", "vuln", image]
    if shutil.which("trivy"):
        return ["trivy", *args], "trivy"
    if shutil.which("docker"):
        return (["docker", "run", "--rm", "-v", "/var/run/docker.sock:/var/run/docker.sock",
                 "aquasec/trivy:latest", *args], "trivy (docker)")
    return None


def summarize(report: dict, policy: ScanPolicy, *, image: str, scanner: str) -> ScanSummary:
    counts = {s: 0 for s in SEVERITIES}
    vulns = []
    for result in report.get("Results") or []:
        for v in result.get("Vulnerabilities") or []:
            sev = v.get("Severity", "UNKNOWN")
            counts[sev if sev in counts else "UNKNOWN"] += 1
            vulns.append(v)
    order = {s: i for i, s in enumerate(SEVERITIES)}
    vulns.sort(key=lambda v: order.get(v.get("Severity"), 99))
    top = [{"id": v.get("VulnerabilityID"), "severity": v.get("Severity"),
            "package": v.get("PkgName"), "installed": v.get("InstalledVersion"),
            "fixed": v.get("FixedVersion")} for v in vulns[:10]]

    reasons = []
    if counts["CRITICAL"] > policy.max_critical:
        reasons.append(f"{counts['CRITICAL']} lỗ hổng CRITICAL (tối đa {policy.max_critical})")
    if policy.max_high is not None and counts["HIGH"] > policy.max_high:
        reasons.append(f"{counts['HIGH']} lỗ hổng HIGH (tối đa {policy.max_high})")
    return ScanSummary(status="failed" if reasons else "passed", scanner=scanner, image=image,
                       counts=counts, top=top, reason="; ".join(reasons) or None)


def scan_image(image: str, policy: ScanPolicy | None = None, timeout_s: float = 600) -> ScanSummary:
    policy = policy or ScanPolicy()
    found = _trivy_cmd(image)
    if not found:
        return ScanSummary(status="skipped", image=image, reason="không có trivy hoặc docker trên máy")
    cmd, scanner = found
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return ScanSummary(status="skipped", scanner=scanner, image=image, reason="trivy quá thời gian")
    except OSError as e:
        return ScanSummary(status="skipped", scanner=scanner, image=image, reason=f"không chạy được trivy: {e}")
    if proc.returncode != 0:
        msg = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        return ScanSummary(status="skipped", scanner=scanner, image=image,
                           reason=f"trivy lỗi: {msg[-1] if msg else proc.returncode}"[:300])
    try:
        report = json.loads(proc.stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ScanSummary(status="skipped", scanner=scanner, image=image, reason="trivy trả JSON lỗi")
    return summarize(report, policy, image=image, scanner=scanner)
