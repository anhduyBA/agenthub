"""Quy trình review một phiên bản agent: manifest -> quét image -> eval -> kết luận.

Kết luận:
- rejected:     manifest lỗi, image có lỗ hổng vượt ngưỡng, eval dưới ngưỡng,
                hoặc không quét được khi require_scan=True.
- needs_review: đạt hết nhưng có cảnh báo (scope ghi dữ liệu, model lạ, chưa quét image).
                Admin xem rồi duyệt tay.
- approved:     đạt hết, không cảnh báo. Registry được phép publish.
"""
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .evaluate import run_eval
from .executors import DockerExecutor, Executor, LocalProcessExecutor
from .manifest import load_manifest, parse_memory_mi
from .models import Issue, ReviewReport
from .scan import ScanPolicy, scan_image


def review_agent(agent_dir: str | Path, *, image: str | None = None, executor: Executor | str = "local",
                 require_scan: bool = False, scan_policy: ScanPolicy | None = None,
                 skip_scan: bool = False, workers: int = 4, model: str | None = None) -> ReviewReport:
    """`model` thay model trong manifest khi chạy eval, ví dụ dùng model miễn phí lúc dev."""
    started = datetime.now(timezone.utc)
    agent_dir = Path(agent_dir)
    mf, issues = load_manifest(agent_dir)
    scan = evals = None

    def done(verdict):
        return ReviewReport(agent=mf.name if mf else None, version=mf.version if mf else None,
                            model=(model or mf.model) if mf else None,
                            verdict=verdict, issues=issues, scan=scan, eval=evals,
                            started_at=started, finished_at=datetime.now(timezone.utc))

    if mf is None or any(i.severity == "error" for i in issues):
        return done("rejected")

    # Quét image
    if image and not skip_scan:
        scan = scan_image(image, scan_policy)
        if scan.status == "failed":
            issues.append(Issue(stage="scan", severity="error", code="scan_failed", message=scan.reason or ""))
        elif scan.status == "skipped":
            issues.append(Issue(stage="scan", severity="error" if require_scan else "warning",
                                code="scan_skipped", message=scan.reason or "chưa quét image"))
    elif require_scan:
        issues.append(Issue(stage="scan", severity="error", code="scan_required",
                            message="nền tảng bắt buộc quét image nhưng không có image"))
    else:
        issues.append(Issue(stage="scan", severity="warning", code="scan_not_run",
                            message="chưa quét image (chạy lại với --image sau khi build)"))
    if any(i.severity == "error" for i in issues):
        return done("rejected")

    # Eval
    if isinstance(executor, str):
        if executor == "local":
            executor = LocalProcessExecutor(agent_dir, model or mf.model)
        elif executor == "docker":
            if not image:
                raise ValueError("executor docker cần --image")
            res = mf.raw.get("resources") or {}
            executor = DockerExecutor(image, model or mf.model, cpu=float(res.get("cpu", 1)),
                                      memory_mi=parse_memory_mi(res.get("memory", "512Mi")) or 512)
        else:
            raise ValueError(f"executor không hỗ trợ: {executor}")
    evals = run_eval(executor, mf.cases, timeout_s=mf.timeout_s, threshold=mf.pass_threshold,
                     run_prefix=f"eval-{uuid.uuid4().hex[:8]}", workers=workers)
    if evals.pass_rate < evals.threshold:
        issues.append(Issue(stage="eval", severity="error", code="eval_below_threshold",
                            message=f"đạt {evals.passed}/{evals.total} case "
                                    f"({evals.pass_rate:.0%}), cần {evals.threshold:.0%}"))
        return done("rejected")
    return done("needs_review" if issues else "approved")
