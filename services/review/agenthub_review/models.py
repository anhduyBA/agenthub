from dataclasses import dataclass


@dataclass(frozen=True)
class CheckResult:
    type: str
    path: str | None
    passed: bool
    detail: str | None = None
