"""agenthub-review <thư mục agent> [--image IMG] [--executor local|docker] [--out report.json]

Mã thoát: 0 = approved hoặc needs_review, 1 = rejected, 2 = gọi sai.
"""
import argparse
import sys
from pathlib import Path

from .review import review_agent
from .scan import ScanPolicy

ICON = {"approved": "ĐẠT", "needs_review": "CẦN NGƯỜI DUYỆT", "rejected": "TỪ CHỐI"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="agenthub-review", description="Review & Eval agent AgentHub")
    ap.add_argument("agent_dir", type=Path)
    ap.add_argument("--image", help="image đã build, để quét Trivy và chạy bằng Docker")
    ap.add_argument("--executor", choices=["local", "docker"], default="local")
    ap.add_argument("--require-scan", action="store_true", help="không quét được image thì từ chối")
    ap.add_argument("--skip-scan", action="store_true")
    ap.add_argument("--max-critical", type=int, default=0)
    ap.add_argument("--max-high", type=int, default=5)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--model", help="dùng model này thay model trong manifest, ví dụ gemini-flash")
    ap.add_argument("--out", type=Path, help="ghi báo cáo JSON ra file")
    args = ap.parse_args(argv)
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")

    try:
        report = review_agent(args.agent_dir, image=args.image, executor=args.executor,
                              require_scan=args.require_scan, skip_scan=args.skip_scan,
                              scan_policy=ScanPolicy(args.max_critical, args.max_high),
                              workers=args.workers, model=args.model)
    except ValueError as e:
        print(f"lỗi: {e}", file=sys.stderr)
        return 2

    print(f"{report.agent or '?'} {report.version or ''} ({report.model or '?'}): {ICON[report.verdict]}")
    for i in report.issues:
        print(f"  [{i.severity}] {i.stage}/{i.code}: {i.message}")
    if report.eval:
        e = report.eval
        print(f"  eval: {e.passed}/{e.total} case đạt ({e.pass_rate:.0%}, ngưỡng {e.threshold:.0%})")
        for c in e.cases:
            if not c.passed:
                why = c.error or "; ".join(f"{k.path}: {k.detail}" for k in c.checks if not k.passed)
                print(f"    - {c.id}: {why}")
    if args.out:
        args.out.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        print(f"  báo cáo: {args.out}")
    return 1 if report.verdict == "rejected" else 0
