from agenthub_review.checks import _MISSING, get_path, run_check

OUT = {
    "total": 1250.0,
    "currency": "HKD",
    "items": [{"amount": 450}],
    "reply": "Please use Forgot password",
    "warnings": [],
    "flag": False,
    "none": None,
}


def test_get_path():
    assert get_path(OUT, "items.0.amount") == 450
    assert get_path(OUT, "items.-1.amount") == 450
    assert get_path(OUT, "items.3.amount") is _MISSING
    assert get_path(OUT, "nope") is _MISSING


def ok(check):
    return run_check(OUT, check).passed


def test_check_types():
    assert ok({"type": "equals", "path": "currency", "value": "HKD"})
    assert ok(
        {"type": "equals", "path": "currency", "value": "hkd", "ignore_case": True}
    )
    assert not ok({"type": "equals", "path": "currency", "value": "hkd"})
    assert ok({"type": "equals", "path": "none", "value": None})
    assert ok({"type": "equals", "path": "flag", "value": False})
    assert not ok({"type": "equals", "path": "flag", "value": 0})
    assert ok({"type": "approx", "path": "total", "value": 1250.004})
    assert not ok({"type": "approx", "path": "total", "value": 1251})
    assert ok({"type": "contains", "path": "reply", "value": "forgot"})
    assert ok({"type": "regex", "path": "reply", "value": "(?i)forgot password"})
    assert ok({"type": "in", "path": "currency", "value": ["USD", "HKD"]})
    assert ok({"type": "exists", "path": "total"})
    assert not ok({"type": "exists", "path": "none"})
    assert ok({"type": "length_min", "path": "items", "value": 1})
    assert ok({"type": "length_max", "path": "warnings", "value": 0})


def test_failed_check_explains():
    r = run_check(OUT, {"type": "equals", "path": "missing", "value": 1})
    assert not r.passed and "không có" in r.detail
    assert not run_check(
        OUT, {"type": "regex", "path": "reply", "value": "("}
    ).passed  # regex lỗi = không đạt
