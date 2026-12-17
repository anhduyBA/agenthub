"""Đọc và kiểm tra manifest agent (agenthub.yaml) theo chính sách nền tảng.

Registry (Tân) dùng chung hàm `load_manifest` để không ai tự viết parser riêng.
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .checks import CHECK_TYPES
from .models import Issue

MANIFEST_FILE = "agenthub.yaml"

# Chính sách nền tảng. Đổi ở đây thì cập nhật ADR 0002.
ALLOWED_RUNTIMES = {"python3.11", "python3.12"}
KNOWN_MODELS = {"claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5", "claude-fable-5-2"}
KNOWN_CONNECTOR_SCOPES = {
    "gmail.read", "gmail.send", "gdrive.read", "gdrive.write",
    "calendar.read", "calendar.write", "sheets.read", "sheets.write", "slack.post",
}
WRITE_SCOPE_SUFFIXES = (".write", ".send", ".post")
MAX_CPU = 2.0
MAX_MEMORY_MI = 4096
MAX_TIMEOUT_S = 900
MIN_EVAL_CASES = 5
DEFAULT_PASS_THRESHOLD = 0.8

NAME_RE = re.compile(r"^[a-z][a-z0-9-]{2,39}$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
ENTRYPOINT_RE = re.compile(r"^[A-Za-z_][\w.]*:[A-Za-z_]\w*$")


@dataclass
class Manifest:
    raw: dict[str, Any]
    name: str | None = None
    version: str | None = None
    timeout_s: float = 60.0
    model: str | None = None
    connectors: list[str] = field(default_factory=list)
    eval_cases_path: Path | None = None
    pass_threshold: float = DEFAULT_PASS_THRESHOLD
    cases: list[dict[str, Any]] = field(default_factory=list)


def parse_memory_mi(value) -> float | None:
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(Mi|Gi|M|G)\s*", str(value))
    if not m:
        return None
    n, unit = float(m.group(1)), m.group(2)
    return n * 1024 if unit in ("Gi", "G") else n


def parse_duration_s(value) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(s|m|h)?\s*", str(value))
    if not m:
        return None
    return float(m.group(1)) * {"s": 1, "m": 60, "h": 3600, None: 1}[m.group(2)]


def load_manifest(agent_dir: Path) -> tuple[Manifest | None, list[Issue]]:
    """Trả manifest đã kiểm tra và danh sách vấn đề. Manifest là None nếu không đọc được."""
    issues: list[Issue] = []

    def err(code, msg, fld=None):
        issues.append(Issue(stage="manifest", severity="error", code=code, message=msg, field=fld))

    def warn(code, msg, fld=None):
        issues.append(Issue(stage="manifest", severity="warning", code=code, message=msg, field=fld))

    path = agent_dir / MANIFEST_FILE
    if not path.is_file():
        err("manifest_missing", f"không thấy {MANIFEST_FILE} trong {agent_dir}")
        return None, issues
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        err("manifest_yaml", f"YAML lỗi: {e}")
        return None, issues
    if not isinstance(raw, dict):
        err("manifest_shape", "manifest phải là một mapping YAML")
        return None, issues

    mf = Manifest(raw=raw, name=raw.get("name"), version=str(raw.get("version") or "") or None)

    if not mf.name or not NAME_RE.match(str(mf.name)):
        err("name_invalid", "name chỉ gồm chữ thường, số, dấu gạch ngang, 3–40 ký tự", "name")
    if not mf.version or not SEMVER_RE.match(mf.version):
        err("version_invalid", "version phải theo semver, ví dụ 1.2.0", "version")
    if raw.get("runtime") not in ALLOWED_RUNTIMES:
        err("runtime_unsupported", f"runtime phải là một trong {sorted(ALLOWED_RUNTIMES)}", "runtime")
    if not ENTRYPOINT_RE.match(str(raw.get("entrypoint") or "")):
        err("entrypoint_invalid", "entrypoint có dạng module.path:function", "entrypoint")

    # models
    models = raw.get("models") or []
    if not isinstance(models, list) or not models:
        err("models_missing", "cần ít nhất một model", "models")
    else:
        for i, m in enumerate(models):
            mid = m.get("id") if isinstance(m, dict) else None
            if not mid:
                err("model_invalid", "mỗi model cần trường id", f"models.{i}")
            elif mid not in KNOWN_MODELS:
                warn("model_unknown", f"Model Gateway chưa có model {mid}", f"models.{i}.id")
        if isinstance(models[0], dict):
            mf.model = models[0].get("id")

    # connectors
    conns = raw.get("connectors") or []
    if not isinstance(conns, list):
        err("connectors_invalid", "connectors phải là danh sách scope", "connectors")
        conns = []
    for c in conns:
        if c not in KNOWN_CONNECTOR_SCOPES:
            err("connector_unknown", f"scope {c} không có trong Connector Hub", "connectors")
        elif str(c).endswith(WRITE_SCOPE_SUFFIXES):
            warn("connector_write_scope",
                 f"scope {c} ghi dữ liệu của khách, cần người duyệt và khách đồng ý khi thuê", "connectors")
    mf.connectors = [str(c) for c in conns]

    # resources
    res = raw.get("resources") or {}
    if not isinstance(res, dict):
        err("resources_invalid", "resources phải là mapping", "resources")
        res = {}
    cpu = res.get("cpu", 1)
    if not isinstance(cpu, (int, float)) or isinstance(cpu, bool) or not 0 < cpu <= MAX_CPU:
        err("cpu_limit", f"cpu phải trong khoảng (0, {MAX_CPU}]", "resources.cpu")
    mem = parse_memory_mi(res.get("memory", "512Mi"))
    if mem is None or not 0 < mem <= MAX_MEMORY_MI:
        err("memory_limit", f"memory dạng 512Mi hoặc 2Gi, tối đa {MAX_MEMORY_MI}Mi", "resources.memory")
    timeout = parse_duration_s(res.get("timeout", "60s"))
    if timeout is None or not 0 < timeout <= MAX_TIMEOUT_S:
        err("timeout_limit", f"timeout dạng 60s hoặc 10m, tối đa {MAX_TIMEOUT_S}s", "resources.timeout")
    else:
        mf.timeout_s = timeout

    # pricing
    pricing = raw.get("pricing") or []
    if not isinstance(pricing, list) or not pricing:
        err("pricing_missing", "cần ít nhất một gói giá", "pricing")
    else:
        for i, p in enumerate(pricing):
            if not isinstance(p, dict) or p.get("plan") not in ("per_run", "monthly"):
                err("pricing_plan", "plan phải là per_run hoặc monthly", f"pricing.{i}.plan")
            price = p.get("price_usd") if isinstance(p, dict) else None
            if not isinstance(price, (int, float)) or isinstance(price, bool) or price <= 0:
                err("pricing_price", "price_usd phải là số dương", f"pricing.{i}.price_usd")

    _load_eval(agent_dir, raw.get("eval"), mf, err, warn)
    return mf, issues


def _load_eval(agent_dir, spec, mf, err, warn):
    if isinstance(spec, str):
        spec = {"cases": spec}
    if not isinstance(spec, dict) or not spec.get("cases"):
        err("eval_missing", "manifest phải khai báo eval (file cases.jsonl)", "eval")
        return
    thr = spec.get("pass_threshold", DEFAULT_PASS_THRESHOLD)
    if not isinstance(thr, (int, float)) or isinstance(thr, bool) or not 0 < thr <= 1:
        err("eval_threshold", "pass_threshold phải trong khoảng (0, 1]", "eval.pass_threshold")
    else:
        mf.pass_threshold = float(thr)

    path = (agent_dir / spec["cases"]).resolve()
    if agent_dir.resolve() not in path.parents:
        err("eval_path", "file eval phải nằm trong thư mục agent", "eval.cases")
        return
    if not path.is_file():
        err("eval_file_missing", f"không thấy file eval {spec['cases']}", "eval.cases")
        return
    mf.eval_cases_path = path

    seen = set()
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            case = json.loads(line)
        except json.JSONDecodeError as e:
            err("eval_case_json", f"dòng {n}: JSON lỗi ({e.msg})", "eval.cases")
            continue
        cid = case.get("id") if isinstance(case, dict) else None
        if not cid or cid in seen:
            err("eval_case_id", f"dòng {n}: thiếu id hoặc id trùng", "eval.cases")
            continue
        seen.add(cid)
        if not isinstance(case.get("input"), dict):
            err("eval_case_input", f"case {cid}: input phải là object", "eval.cases")
            continue
        checks = case.get("checks")
        if not isinstance(checks, list) or not checks:
            err("eval_case_checks", f"case {cid}: cần ít nhất một check", "eval.cases")
            continue
        bad = [c.get("type") if isinstance(c, dict) else c for c in checks
               if not isinstance(c, dict) or c.get("type") not in CHECK_TYPES]
        if bad:
            err("eval_check_type", f"case {cid}: loại check không hỗ trợ {bad}", "eval.cases")
            continue
        mf.cases.append(case)

    if len(mf.cases) < MIN_EVAL_CASES:
        err("eval_too_few", f"cần ít nhất {MIN_EVAL_CASES} case hợp lệ, đang có {len(mf.cases)}", "eval.cases")
