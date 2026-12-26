"""Ticket 03 公开行为：可复跑 demo 证据、conformance 导出与 live-smoke。"""

from __future__ import annotations

import json
import socket
import threading
from contextlib import contextmanager
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import pytest

from acps_refactored.audit import AuditLedger
from acps_refactored.conformance import export_conformance_cases
from deerflow_acps import cli
from deerflow_acps.adapter import (
    OPERATOR_AIC,
    RESEARCH_SKILL_ID,
    SOURCE_SEARCH_TOOL_ID,
)

RAW_PHONE = "13800138000"
MASKED_PHONE = "138****8000"
CONSENT_ID = "consent-deerflow-001"
TRACE_IDS = [
    "demo-deerflow-research-allow",
    "demo-deerflow-research-deny",
    "demo-deerflow-search-allow",
    "demo-deerflow-research-revoked",
]
ARTIFACTS = (
    "report.json",
    "audit-ledger.jsonl",
    "trace.json",
    "conformance-cases.json",
    "summary.md",
)
DEMO_REPORT_SCHEMA = "acps-r-deerflow-demo-report/v0.1"
LIVE_SMOKE_SCHEMA = "acps-r-deerflow-live-smoke/v0.1"
FIXED_NOW_ISO = "2026-12-26T12:00:00Z"


def _run_demo(out: Path) -> dict:
    assert cli.main(["demo", "--out", str(out)]) == 0
    return json.loads((out / "report.json").read_text(encoding="utf-8"))


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_cases(out: Path) -> list[dict]:
    payload = json.loads((out / "conformance-cases.json").read_text(encoding="utf-8"))
    assert payload["schema"] == "acps-r-conformance/v0.1"
    return payload["cases"]


def test_demo_writes_five_artifacts_with_stable_counts(tmp_path: Path) -> None:
    out = tmp_path / "nested" / "demo"
    report = _run_demo(out)

    for name in ARTIFACTS:
        assert (out / name).is_file(), name

    assert report["schema"] == DEMO_REPORT_SCHEMA
    assert report["generated_at"] == FIXED_NOW_ISO
    assert report["engine"] == "stub"
    assert report["upstream"] == "StubDeerFlow"
    assert report["cases"] == 4
    assert report["allowed"] == 2
    assert report["denied"] == 2
    assert report["masked"] == 1
    assert report["reason_codes"] == {
        "CONSENT_MISSING": 1,
        "CONSENT_REVOKED": 1,
    }
    assert report["trace_ids"] == TRACE_IDS
    assert report["ledger_verify"] == [True, 4, None]

    summary = (out / "summary.md").read_text(encoding="utf-8")
    for needle in (
        "合成数据",
        "stub",
        "非生产",
        "非合规认证",
        "正文内嵌 PII",
        "未验证真实 LLM run",
        "绕过侧车适配层直连",
    ):
        assert needle in summary, needle
    assert "8080" not in summary
    assert report["boundaries"]
    assert all(isinstance(item, str) and item for item in report["boundaries"])
    for item in report["boundaries"]:
        assert item in summary
    assert any(
        "绕过侧车适配层直连" in item and "localhost:12026" in item
        for item in report["boundaries"]
    )
    assert MASKED_PHONE in summary


def test_demo_rerun_rebuilds_ledger_and_keeps_report_stable(tmp_path: Path) -> None:
    out = tmp_path / "demo"
    first = _run_demo(out)
    summary_first = (out / "summary.md").read_text(encoding="utf-8")

    second = _run_demo(out)

    # 固定时钟 + 固定路径 ⇒ 人读摘要与机器报告在复跑间保持稳定。
    assert second == first
    assert (out / "summary.md").read_text(encoding="utf-8") == summary_first
    # 覆盖重建（而非追加）5 个文件：账本仍只有 4 条且哈希链有效。
    assert AuditLedger(out / "audit-ledger.jsonl").verify() == (True, 4, None)
    assert second["ledger_verify"] == [True, 4, None]

    traces = _read_json(out / "trace.json")
    assert list(traces) == TRACE_IDS
    assert all(len(events) == 1 for events in traces.values())


def test_demo_ledger_verifies_and_raw_phone_only_lives_in_conformance_snapshot(
    tmp_path: Path,
) -> None:
    out = tmp_path / "demo"
    report = _run_demo(out)

    ledger = AuditLedger(out / "audit-ledger.jsonl")
    assert ledger.verify() == (True, 4, None)

    # ticket 11 之后，网关审计事件的 ts 也来自注入的固定 clock。
    raw_events = [
        json.loads(line)
        for line in (out / "audit-ledger.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ]
    assert [event["ts"] for event in raw_events] == [FIXED_NOW_ISO] * 4

    traces = _read_json(out / "trace.json")
    for trace_id in TRACE_IDS:
        assert traces[trace_id] == ledger.trace(trace_id)

    allow_event = ledger.trace("demo-deerflow-research-allow")[0]
    assert allow_event["decision"] == "allow"
    assert allow_event["masked"] is True
    assert "MASK" in allow_event["obligations"]
    assert allow_event["capability_id"] == RESEARCH_SKILL_ID
    assert allow_event["binding"] == "a2a"

    denied_event = ledger.trace("demo-deerflow-research-deny")[0]
    assert denied_event["decision"] == "deny"
    assert "CONSENT_MISSING" in denied_event["reasons"]

    revoked_event = ledger.trace("demo-deerflow-research-revoked")[0]
    assert revoked_event["decision"] == "deny"
    assert "CONSENT_REVOKED" in revoked_event["reasons"]

    search_event = ledger.trace("demo-deerflow-search-allow")[0]
    assert search_event["decision"] == "allow"
    assert search_event["capability_id"] == SOURCE_SEARCH_TOOL_ID
    assert "MASK" not in search_event["obligations"]

    # 原始合成手机号只允许出现在独立测试神谕的请求快照里（conformance-cases.json）。
    for name in ("audit-ledger.jsonl", "report.json", "trace.json", "summary.md"):
        text = (out / name).read_text(encoding="utf-8")
        assert RAW_PHONE not in text, name
    cases_text = (out / "conformance-cases.json").read_text(encoding="utf-8")
    assert RAW_PHONE in cases_text

    assert report["masked"] == 1
    assert report["allowed"] == 2


def test_demo_conformance_cases_match_the_actual_invocations(tmp_path: Path) -> None:
    out = tmp_path / "demo"
    _run_demo(out)
    cases = _load_cases(out)

    assert [case["case_id"] for case in cases] == TRACE_IDS
    for case in cases:
        assert set(case) == {
            "case_id",
            "capability",
            "actor_state",
            "consent",
            "request",
            "now",
            "observed",
        }
        assert case["actor_state"] == "active"
        assert case["now"] == FIXED_NOW_ISO
        assert case["request"]["actor"] == OPERATOR_AIC
        assert case["request"]["purpose"] == "research"
        assert case["request"]["trace_id"] == case["case_id"]
        assert set(case["observed"]) == {
            "allowed",
            "reason_codes",
            "obligations",
            "effective_classes",
        }

    research_allow, research_deny, search_allow, research_revoked = cases

    # ① 研究允许：声明 sensitive_personal，网关脱敏后放行。
    assert research_allow["capability"]["id"] == RESEARCH_SKILL_ID
    assert research_allow["capability"]["binding"] == "a2a"
    assert research_allow["request"]["consent_id"] == CONSENT_ID
    assert research_allow["request"]["declared_classes"] == ["sensitive_personal"]
    assert research_allow["consent"]["consent_id"] == CONSENT_ID
    assert research_allow["consent"]["revoked"] is False
    data = research_allow["request"]["payload"]["parts"][0]["data"]
    assert data["contact_phone"] == RAW_PHONE
    assert research_allow["observed"]["allowed"] is True
    assert research_allow["observed"]["reason_codes"] == []
    assert "MASK" in research_allow["observed"]["obligations"]
    assert research_allow["observed"]["effective_classes"] == ["sensitive_personal"]

    # ② 研究无同意：无 consent 快照、consent_id=None，仍按声明分级判定。
    assert research_deny["capability"]["id"] == RESEARCH_SKILL_ID
    assert research_deny["consent"] is None
    assert research_deny["request"]["consent_id"] is None
    assert research_deny["request"]["declared_classes"] == ["sensitive_personal"]
    assert research_deny["observed"]["allowed"] is False
    assert research_deny["observed"]["reason_codes"] == ["CONSENT_MISSING"]
    assert research_deny["observed"]["obligations"] == []

    # ③ 来源检索允许：MCP 字段白名单 + internal 级别。
    assert search_allow["capability"]["id"] == SOURCE_SEARCH_TOOL_ID
    assert search_allow["capability"]["binding"] == "mcp"
    assert search_allow["consent"]["consent_id"] == CONSENT_ID
    assert search_allow["request"]["consent_id"] == CONSENT_ID
    assert search_allow["request"]["declared_classes"] == ["internal"]
    assert search_allow["request"]["payload"] == {"query": "ACPs 合规", "limit": 2}
    assert search_allow["observed"]["allowed"] is True
    assert search_allow["observed"]["reason_codes"] == []
    assert search_allow["observed"]["obligations"] == ["AUDIT", "RETENTION"]
    assert search_allow["observed"]["effective_classes"] == ["internal"]

    # ④ 撤销后再调用：同一同意对象的 revoked 快照 → CONSENT_REVOKED。
    assert research_revoked["capability"]["id"] == RESEARCH_SKILL_ID
    assert research_revoked["request"]["consent_id"] == CONSENT_ID
    assert research_revoked["consent"]["consent_id"] == CONSENT_ID
    assert research_revoked["consent"]["revoked"] is True
    assert research_revoked["request"]["declared_classes"] == ["sensitive_personal"]
    assert research_revoked["observed"]["allowed"] is False
    assert research_revoked["observed"]["reason_codes"] == ["CONSENT_REVOKED"]
    assert research_revoked["observed"]["obligations"] == []

    # 导出的 JSON 可被核心导出器原样重放（纯 JSON 类型，无元组/枚举残留）。
    reexport = tmp_path / "reexport.json"
    export_conformance_cases(cases, reexport)
    assert _read_json(reexport) == _read_json(out / "conformance-cases.json")


def test_live_smoke_unreachable_writes_false_and_exits_zero(tmp_path: Path) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    out = tmp_path / "nested" / "live-smoke.json"
    base_url = f"http://127.0.0.1:{port}"

    assert (
        cli.main(
            [
                "live-smoke",
                "--out",
                str(out),
                "--base-url",
                base_url,
                "--timeout",
                "0.2",
            ]
        )
        == 0
    )

    payload = _read_json(out)
    assert payload["schema"] == LIVE_SMOKE_SCHEMA
    assert payload["base_url"] == base_url
    assert payload["reachable"] is False
    assert payload["health"] is None
    assert payload["engine"] == "live-health-only"
    assert "仅健康检查" in payload["note"]
    assert "未验证真实 LLM run" in payload["note"]
    assert "8080" not in payload["note"]
    assert isinstance(payload["error"], str) and payload["error"]
    parsed = datetime.fromisoformat(payload["at"].replace("Z", "+00:00"))
    assert parsed.utcoffset() is not None


@contextmanager
def _health_server(status: int, body: dict) -> Iterator[tuple[str, list[str]]]:
    seen_paths: list[str] = []
    raw = json.dumps(body).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            seen_paths.append(self.path)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", seen_paths
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_live_smoke_reachable_against_local_health_endpoint(tmp_path: Path) -> None:
    detail = {"status": "ready", "service": "deer-flow-gateway"}
    with _health_server(200, detail) as (base_url, seen_paths):
        out = tmp_path / "live-smoke.json"
        assert (
            cli.main(
                [
                    "live-smoke",
                    "--out",
                    str(out),
                    "--base-url",
                    f"{base_url}/",
                    "--timeout",
                    "2",
                ]
            )
            == 0
        )

    assert seen_paths == ["/health/ready"]
    payload = _read_json(out)
    assert payload["schema"] == LIVE_SMOKE_SCHEMA
    assert payload["base_url"] == base_url
    assert payload["reachable"] is True
    assert payload["health"]["status"] == "ok"
    assert payload["health"]["http_status"] == 200
    assert payload["health"]["detail"] == detail
    assert payload["engine"] == "live-health-only"
    assert payload["error"] is None
    assert "未验证真实 LLM run" in payload["note"]
    assert "8080" not in payload["note"]


def test_live_smoke_non_200_health_is_reported_unreachable(tmp_path: Path) -> None:
    with _health_server(503, {"status": "not-ready"}) as (base_url, seen_paths):
        out = tmp_path / "live-smoke.json"
        assert (
            cli.main(
                [
                    "live-smoke",
                    "--out",
                    str(out),
                    "--base-url",
                    base_url,
                    "--timeout",
                    "2",
                ]
            )
            == 0
        )

    assert seen_paths == ["/health/ready"]
    payload = _read_json(out)
    assert payload["reachable"] is False
    assert payload["health"] is None
    assert "HTTP 503" in payload["error"]


def test_live_smoke_non_http_base_url_is_recorded_without_crashing(
    tmp_path: Path,
) -> None:
    out = tmp_path / "live-smoke.json"
    assert (
        cli.main(
            [
                "live-smoke",
                "--out",
                str(out),
                "--base-url",
                "file:///tmp/deerflow-health",
                "--timeout",
                "0.2",
            ]
        )
        == 0
    )

    payload = _read_json(out)
    assert payload["schema"] == LIVE_SMOKE_SCHEMA
    assert payload["base_url"] == "file:///tmp/deerflow-health"
    assert payload["reachable"] is False
    assert payload["health"] is None
    assert payload["engine"] == "live-health-only"
    assert "http(s)" in payload["error"]


def test_bad_arguments_are_usage_errors() -> None:
    with pytest.raises(SystemExit) as missing_out:
        cli.main(["demo"])
    assert missing_out.value.code == 2

    with pytest.raises(SystemExit) as missing_command:
        cli.main([])
    assert missing_command.value.code == 2
