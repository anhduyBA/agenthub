"""Các loại check dùng trong eval/cases.jsonl."""

import re
from typing import Any

from .models import CheckResult

_MISSING = object()


def get_path(obj: Any, path: str | None) -> Any:
    """'line_items.0.amount' -> obj['line_items'][0]['amount']; thiếu thì trả _MISSING."""
    if not path:
        return obj
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif (
            isinstance(cur, list)
            and part.lstrip("-").isdigit()
            and -len(cur) <= int(part) < len(cur)
        ):
            cur = cur[int(part)]
        else:
            return _MISSING
    return cur


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _equals(actual, c):
    exp = c.get("value")
    if isinstance(actual, bool) or isinstance(exp, bool):
        # Python coi False == 0; ở đây escalate=0 không được tính là False
        return isinstance(actual, bool) and isinstance(exp, bool) and actual is exp
    if isinstance(actual, str) and isinstance(exp, str) and c.get("ignore_case"):
        return actual.casefold() == exp.casefold()
    if _is_num(actual) and _is_num(exp):
        return float(actual) == float(exp)
    return actual == exp


def _approx(actual, c):
    return (
        _is_num(actual)
        and _is_num(c.get("value"))
        and abs(actual - c["value"]) <= c.get("tol", 0.01)
    )


def _contains(actual, c):
    needle = c.get("value")
    if isinstance(actual, str):
        return isinstance(needle, str) and needle.casefold() in actual.casefold()
    if isinstance(actual, list):
        return needle in actual
    return False


def _regex(actual, c):
    return (
        isinstance(actual, str) and re.search(str(c.get("value")), actual) is not None
    )


def _in(actual, c):
    return isinstance(c.get("value"), list) and actual in c["value"]


def _length_min(actual, c):
    return hasattr(actual, "__len__") and len(actual) >= int(c.get("value", 1))


def _length_max(actual, c):
    return hasattr(actual, "__len__") and len(actual) <= int(c.get("value", 0))


CHECK_TYPES = {
    "equals": _equals,
    "approx": _approx,
    "contains": _contains,
    "regex": _regex,
    "in": _in,
    "exists": None,
    "length_min": _length_min,
    "length_max": _length_max,
}


def run_check(output: dict, check: dict) -> CheckResult:
    ctype, path = check.get("type"), check.get("path")
    actual = get_path(output, path)
    if ctype == "exists":
        ok = actual is not _MISSING and actual is not None
    elif actual is _MISSING:
        ok = False
    else:
        try:
            ok = bool(CHECK_TYPES[ctype](actual, check))
        except (KeyError, TypeError, ValueError, re.error):
            ok = False
    detail = None
    if not ok:
        shown = "<không có>" if actual is _MISSING else repr(actual)
        detail = f"nhận {shown[:200]}, cần {ctype} {check.get('value')!r}"
    return CheckResult(type=ctype, path=path, passed=ok, detail=detail)
