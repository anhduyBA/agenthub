"""Test logic chạy bằng code của hai agent mẫu (không gọi model)."""
import importlib.util
import sys

import pytest

from .conftest import EXAMPLES


def load(agent_name):
    pkg = agent_name.replace("-", "_")
    if pkg not in sys.modules:
        d = EXAMPLES / agent_name / "agent"
        spec = importlib.util.spec_from_file_location(pkg, d / "__init__.py", submodule_search_locations=[str(d)])
        sys.modules[pkg] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[pkg])
    return importlib.import_module(f"{pkg}.main")


inv = load("invoice-extractor")
sup = load("support-reply")


@pytest.mark.parametrize("raw,expected", [
    ("HK$1,250.50", 1250.5), ("(120.00)", -120.0), ("-5", -5.0), (80, 80.0),
    (None, None), ("n/a", None), ("1.2.3", None), (True, None),
])
def test_parse_amount(raw, expected):
    assert inv.parse_amount(raw) == expected


@pytest.mark.parametrize("value,text,expected", [
    ("HK$", "", "HKD"), ("港幣", "", "HKD"), (None, "Amount due US$10", "USD"),
    ("S$", "", "SGD"), ("rmb", "", "CNY"), (None, "nothing", None),
])
def test_currency(value, text, expected):
    assert inv.normalize_currency(value, text) == expected


@pytest.mark.parametrize("raw,expected", [
    ("2026-12-02", "2026-12-02"), ("12 Dec 2026", "2026-12-12"), ("Dec 1, 2026", "2026-12-01"),
    ("2026年11月28日", "2026-11-28"), ("someday", None), (None, None),
])
def test_dates(raw, expected):
    assert inv.normalize_date(raw) == expected


def test_language_and_escalation():
    assert sup.detect_language("你好，我想退款") == "zh-Hant"
    assert sup.detect_language("Hi, I want a refund for plan 年費") == "en"
    assert sup.must_escalate("I will call my LAWYER") == "lawyer"
    assert sup.must_escalate("我要去消委會投訴") == "消委會"
    assert sup.must_escalate("lawyers are expensive") is None  # khớp nguyên từ
    assert sup.must_escalate("Where is my invoice?") is None


def test_inputs_required():
    with pytest.raises(ValueError):
        inv.run({})
    with pytest.raises(ValueError):
        sup.run({"message": "  "})
