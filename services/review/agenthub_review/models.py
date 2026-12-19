"""Kiểu dữ liệu của báo cáo review. Registry (Tân) lưu nguyên JSON này vào EvalReport."""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

Severity = Literal["error", "warning"]
Verdict = Literal["approved", "needs_review", "rejected"]


class Issue(BaseModel):
    stage: Literal["manifest", "scan", "eval"]
    severity: Severity
    code: str
    message: str
    field: str | None = None


class CheckResult(BaseModel):
    type: str
    path: str | None = None
    passed: bool
    detail: str | None = None


class CaseResult(BaseModel):
    id: str
    passed: bool
    duration_ms: int
    error: str | None = None
    checks: list[CheckResult] = Field(default_factory=list)
    output: dict[str, Any] | None = None


class EvalSummary(BaseModel):
    total: int
    passed: int
    pass_rate: float
    threshold: float
    cases: list[CaseResult]


class ScanSummary(BaseModel):
    status: Literal["passed", "failed", "skipped"]
    scanner: str | None = None
    image: str | None = None
    counts: dict[str, int] = Field(default_factory=dict)
    top: list[dict[str, Any]] = Field(default_factory=list)
    reason: str | None = None


class ReviewReport(BaseModel):
    agent: str | None
    version: str | None
    model: str | None = None  # model thật sự dùng khi chạy eval
    verdict: Verdict
    issues: list[Issue]
    scan: ScanSummary | None = None
    eval: EvalSummary | None = None
    started_at: datetime
    finished_at: datetime
