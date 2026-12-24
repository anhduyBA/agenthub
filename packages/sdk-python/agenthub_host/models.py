"""Internal adapter types; these are not the public Run protocol."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence


@dataclass(frozen=True)
class LocalRunRequest:
    run_id: str
    command: Sequence[str]
    agent_dir: Path
    input: dict[str, Any]
    timeout_seconds: float
    environment: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class LocalRunResult:
    run_id: str
    status: str  # succeeded, failed, timed_out, cancelled
    output: Optional[dict[str, Any]]
    error_code: Optional[str]
    exit_code: Optional[int]
    duration_ms: int
    stderr_tail: str
