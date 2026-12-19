"""Chạy bộ eval của agent và chấm điểm."""
from concurrent.futures import ThreadPoolExecutor

from .checks import run_check
from .executors import Executor
from .models import CaseResult, EvalSummary


def run_case(executor: Executor, case: dict, timeout_s: float, run_prefix: str) -> CaseResult:
    res = executor.run(case["input"], timeout_s=timeout_s, run_id=f"{run_prefix}-{case['id']}")
    if not res.ok:
        return CaseResult(id=case["id"], passed=False, duration_ms=res.duration_ms, error=res.error)
    checks = [run_check(res.output, c) for c in case["checks"]]
    return CaseResult(id=case["id"], passed=all(c.passed for c in checks),
                      duration_ms=res.duration_ms, checks=checks, output=res.output)


def run_eval(executor: Executor, cases: list[dict], *, timeout_s: float, threshold: float,
             run_prefix: str = "eval", workers: int = 4) -> EvalSummary:
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(lambda c: run_case(executor, c, timeout_s, run_prefix), cases))
    passed = sum(r.passed for r in results)
    total = len(results)
    return EvalSummary(total=total, passed=passed, pass_rate=round(passed / total, 4) if total else 0.0,
                       threshold=threshold, cases=results)
