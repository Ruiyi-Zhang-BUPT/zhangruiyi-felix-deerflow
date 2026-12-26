"""deerflow_acps 命令行入口：可复跑 demo、证据导出与 live smoke。

子命令::

    python -m deerflow_acps.cli demo --out DIR
    python -m deerflow_acps.cli live-smoke --out FILE [--base-url URL] [--timeout SECONDS]

``demo`` 用固定时钟与固定合成数据，经 ``DeerFlowACPS`` 侧车走网关跑通
研究允许（脱敏）、研究无同意拒绝、来源检索允许、撤销同意后拒绝四条路径，
在 ``DIR`` 下覆盖重建五份证据文件：

    audit-ledger.jsonl        SM3 哈希链账本（只含摘要/分级/决定）
    trace.json                {trace_id: 该 trace 的账本事件}
    conformance-cases.json    acps-r-conformance/v0.1 用例（4 条路径的输入快照 + observed）
    report.json               机器可读计数、理由码、核验结果与边界
    summary.md                人读摘要与边界声明

``live-smoke`` 只用 ``HttpDeerFlow.health()`` 访问 ``{base_url}/health/ready``，
记录可达性与引擎，不发起真实研究 run。

边界：v0.1 是演示级参考实现，非生产系统，也不构成合规认证；上游为进程内
``StubDeerFlow``（``engine=stub``），未验证真实 LLM run。
``conformance-cases.json`` 为独立测试神谕复核保留合成请求快照（含原始合成手机号），
其余证据文件不含原始手机号。绕过侧车适配层直连 localhost:12026 不在本门禁内。
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Sequence
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from acps_refactored.audit import AuditLedger
from acps_refactored.conformance import (
    case_from_observation,
    export_conformance_cases,
    observed_from_result,
)
from acps_refactored.gateway import ACPsGateway
from acps_refactored.models import (
    ConsentGrant,
    DataClass,
    InvocationResult,
    PolicyRequest,
)
from acps_refactored.reasons import OBLIGATION_MASK

from . import __version__
from .adapter import (
    OPERATOR_AIC,
    PURPOSE,
    RESEARCH_SKILL_ID,
    SOURCE_SEARCH_TOOL_ID,
    DeerFlowACPS,
)
from .upstream import DeerFlowUnavailable, HttpDeerFlow, StubDeerFlow

__all__ = [
    "FIXED_NOW",
    "build_parser",
    "main",
    "run_demo",
    "run_live_smoke",
]

#: demo 的固定时钟：``report.json`` 的 ``generated_at`` 与一致性用例的 ``now``。
FIXED_NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)

DEMO_REPORT_SCHEMA = "acps-r-deerflow-demo-report/v0.1"
LIVE_SMOKE_SCHEMA = "acps-r-deerflow-live-smoke/v0.1"

CONSENT_ID = "consent-deerflow-001"
CONSENT_EXPIRES_AT = "2027-12-31T23:59:59Z"
SYNTHETIC_PHONE = "13800138000"  # 合成手机号，仅用于演示脱敏
MASKED_PHONE = "138****8000"
RESEARCH_TOPIC = "ACPs 合规网关"
SEARCH_QUERY = "ACPs 合规"
SEARCH_LIMIT = 2

RESEARCH_ALLOW_TRACE = "demo-deerflow-research-allow"
RESEARCH_DENY_TRACE = "demo-deerflow-research-deny"
SEARCH_ALLOW_TRACE = "demo-deerflow-search-allow"
RESEARCH_REVOKED_TRACE = "demo-deerflow-research-revoked"
TRACE_IDS = (
    RESEARCH_ALLOW_TRACE,
    RESEARCH_DENY_TRACE,
    SEARCH_ALLOW_TRACE,
    RESEARCH_REVOKED_TRACE,
)

ARTIFACT_FILES = (
    "audit-ledger.jsonl",
    "trace.json",
    "conformance-cases.json",
    "report.json",
    "summary.md",
)

DEFAULT_BASE_URL = "http://localhost:12026"
LIVE_SMOKE_NOTE = "仅健康检查；未验证真实 LLM run"

BOUNDARIES = [
    "全部数据为合成数据（合成手机号仅用于演示脱敏），不含真实用户信息。",
    "上游为进程内 StubDeerFlow（engine=stub），不调用真实 LLM，也不访问外部网络。",
    "v0.1 为演示级参考实现，非生产系统，非合规认证（不构成合规认证结论）。",
    "正文内嵌 PII 不检测：检测只针对结构化字段的整值匹配，正文子串里的手机号等不会被脱敏。",
    "未验证真实 LLM run：live-smoke 仅做 /health/ready 健康检查（engine=live-health-only），不代表真实 LLM 研究可用。",
    "绕过侧车适配层直连 localhost:12026 不在本门禁内：门禁只覆盖经本侧车调用 ACPs 合规网关的路径。",
    "conformance-cases.json 为独立测试神谕复核保留合成请求快照（含原始合成手机号），其余证据文件不含原始手机号。",
    "本地哈希链校验无法独自发现整链重写或尾部截断。",
]


def _utc_iso(value: datetime) -> str:
    """Render an aware datetime as UTC ISO-8601 with a ``Z`` suffix."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


class _RecordingGateway(ACPsGateway):
    """仅 demo 使用：记录侧车实际交给网关的调用参数（不改网关行为）。

    conformance 用例的 ``request`` 必须对应侧车适配层真实发出的载荷（包括侧车
    适配层自己生成的 A2A ``messageId``），因此在网关调用边界做记录，而不是在用例里
    另造一份可能与实际不一致的载荷。
    """

    def __init__(
        self,
        ledger: AuditLedger,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        super().__init__(ledger, clock=clock)
        self.invocations: list[dict[str, Any]] = []

    def invoke_a2a_skill(self, **kwargs: Any) -> InvocationResult:
        """Record the gateway-bound A2A invocation, then delegate to the base gateway."""
        result = super().invoke_a2a_skill(**kwargs)
        self.invocations.append(
            {
                "binding": "a2a",
                "capability_id": kwargs["skill_id"],
                "actor": kwargs["actor"],
                "purpose": kwargs["purpose"],
                "declared_classes": tuple(kwargs.get("declared_classes") or ()),
                "payload": deepcopy(kwargs["message"]),
                "consent_id": kwargs.get("consent_id"),
                "trace_id": result.trace_id,
            }
        )
        return result

    def invoke_mcp_tool(self, **kwargs: Any) -> InvocationResult:
        """Record the gateway-bound MCP invocation, then delegate to the base gateway."""
        result = super().invoke_mcp_tool(**kwargs)
        self.invocations.append(
            {
                "binding": "mcp",
                "capability_id": kwargs["tool_name"],
                "actor": kwargs["actor"],
                "purpose": kwargs["purpose"],
                "declared_classes": tuple(kwargs.get("declared_classes") or ()),
                "payload": deepcopy(kwargs["arguments"]),
                "consent_id": kwargs.get("consent_id"),
                "trace_id": result.trace_id,
            }
        )
        return result


def _demo_consent() -> ConsentGrant:
    """合成同意凭据（spec 约定字段；非真实授权）。"""
    return ConsentGrant(
        consent_id=CONSENT_ID,
        subject="operator",
        grantee=OPERATOR_AIC,
        capability_ids=(RESEARCH_SKILL_ID, SOURCE_SEARCH_TOOL_ID),
        purposes=(PURPOSE,),
        data_classes=(DataClass.SENSITIVE_PERSONAL, DataClass.INTERNAL),
        allow_raw=False,
        expires_at=CONSENT_EXPIRES_AT,
    )


def _summary_markdown(report: dict[str, Any]) -> str:
    ok, count, first_bad_seq = report["ledger_verify"]
    rows = {
        "research-allow": "研究（有同意）",
        "research-deny": "研究（无同意）",
        "search-allow": "来源检索（有同意）",
        "research-revoked": "研究（撤销同意后）",
    }
    lines = [
        "# DeerFlow × ACPs-R v0.1 demo 摘要",
        "",
        f"- 生成时间（固定时钟）：`{report['generated_at']}`",
        f"- 版本：`{report['version']}` · 引擎：`{report['engine']}` · "
        f"上游：`{report['upstream']}`",
        f"- 审计账本：{count} 条记录，verify={str(ok).lower()}"
        f"（first_bad_seq={first_bad_seq}）",
        "- 一致性用例：`conformance-cases.json`（"
        f"{report['cases']} 条，schema `acps-r-conformance/v0.1`），"
        "供独立测试神谕的 `check-trace` 复核。",
        "",
        "## 结果",
        "",
        "| 路径 | trace_id | 绑定 | 能力 | 决定 | 理由码 | 义务 | 脱敏 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for path in report["paths"]:
        decision = "allow" if path["allowed"] else "deny"
        reason_text = ", ".join(path["reason_codes"]) or "—"
        obligation_text = ", ".join(path["obligations"]) or "—"
        if path["masked"]:
            masked_text = f"是（手机号 → {MASKED_PHONE}）"
        elif not path["allowed"]:
            masked_text = "不转发（下游未调用）"
        else:
            masked_text = "否"
        lines.append(
            "| {name} | `{trace}` | {binding} | `{cap}` | {decision} | {reason} | "
            "{obligations} | {masked} |".format(
                name=rows.get(path["name"], path["name"]),
                trace=path["trace_id"],
                binding=path["binding"],
                cap=path["capability_id"],
                decision=decision,
                reason=reason_text,
                obligations=obligation_text,
                masked=masked_text,
            )
        )
    reason_text = (
        ", ".join(f"{code} ×{count}" for code, count in report["reason_codes"].items())
        or "—"
    )
    lines.extend(
        [
            "",
            "## 计数",
            "",
            f"- 用例 {report['cases']} 条：允许 {report['allowed']}，拒绝 {report['denied']}，"
            f"脱敏 {report['masked']} 次。",
            f"- 理由码：{reason_text}。",
            "- 研究允许路径的合成手机号在进入上游前被网关脱敏为 "
            f"`{MASKED_PHONE}`；拒绝路径不调用下游 stub。",
            "- 原始合成手机号只出现在 `conformance-cases.json` 的请求快照中（独立测试神谕 "
            "需要它独立推算分级），账本 / 报告 / trace / 本摘要均不含。",
            "",
            "## 证据文件",
            "",
            "- `audit-ledger.jsonl` — SM3 哈希链账本（每次决定一条 `interaction.decision`）。",
            "- `trace.json` — 四个固定 trace_id 各自的账本事件。",
            "- `conformance-cases.json` — 4 条一致性用例（输入快照 + observed）。",
            "- `report.json` — 机器可读的计数、理由码、核验结果与边界。",
            "- `summary.md` — 本摘要。",
            "",
            "## 边界",
            "",
        ]
    )
    lines.extend(f"- {item}" for item in report["boundaries"])
    lines.extend(
        [
            "",
            "## 复跑与复核",
            "",
            "```bash",
            "PYTHONPATH=src .venv/bin/python -m deerflow_acps.cli demo --out evidence/demo",
            "scripts/verify.sh   # pytest + demo + 独立测试神谕 check-trace / verify-ledger",
            "```",
            "",
            "`live-smoke` 只做健康检查（`live-health-only`），不代表真实 LLM 研究可用。",
            "",
        ]
    )
    return "\n".join(lines)


def run_demo(out_dir: str | Path) -> dict[str, Any]:
    """Run the deterministic synthetic demo, write the five evidence files, return report."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    # Re-running into the same directory must not append to (or keep) stale evidence.
    for name in ARTIFACT_FILES:
        target = out / name
        if target.is_file() or target.is_symlink():
            target.unlink()

    ledger = AuditLedger(out / "audit-ledger.jsonl")
    gateway = _RecordingGateway(ledger, clock=lambda: FIXED_NOW)
    gateway.register_actor(OPERATOR_AIC)
    consent = gateway.grant_consent(_demo_consent())
    sidecar = DeerFlowACPS(gateway, StubDeerFlow())
    sidecar.register()

    cases: list[dict[str, Any]] = []
    paths: list[dict[str, Any]] = []

    def capture(
        name: str, result: InvocationResult, consent_snapshot: ConsentGrant | None
    ) -> None:
        """Pair the gateway result with the exact invocation the adapter made."""
        invocation = gateway.invocations[-1]
        if invocation["trace_id"] != result.trace_id:
            raise RuntimeError("demo invariant violated: recorded invocation drifted")
        record = gateway.registry.get(invocation["capability_id"])
        if record is None:
            raise RuntimeError("demo invariant violated: capability is not registered")
        capability = record.capability
        request = PolicyRequest(
            actor=invocation["actor"],
            capability_id=invocation["capability_id"],
            purpose=invocation["purpose"],
            declared_classes=invocation["declared_classes"],
            payload=invocation["payload"],
            consent_id=invocation["consent_id"],
            trace_id=invocation["trace_id"],
        )
        cases.append(
            case_from_observation(
                invocation["trace_id"],
                capability=capability,
                actor_state="active",
                consent=consent_snapshot,
                request=request,
                now=FIXED_NOW,
                observed=observed_from_result(result),
            )
        )
        obligations = [str(item) for item in result.obligations]
        paths.append(
            {
                "name": name,
                "trace_id": result.trace_id,
                "binding": capability.binding,
                "capability_id": capability.id,
                "purpose": invocation["purpose"],
                "consent_id": invocation["consent_id"],
                "allowed": bool(result.allowed),
                "masked": OBLIGATION_MASK in obligations,
                "obligations": obligations,
                "reason_codes": [str(code) for code in result.reason_codes],
                "effective_classes": [
                    DataClass.from_value(value).value
                    for value in result.effective_classes
                ],
                "audit_seq": result.audit_seq,
            }
        )

    # ① 研究允许：合成手机号随请求进入网关 → 网关脱敏后交给 A2A stub / 上游。
    research_allow = sidecar.research(
        actor=OPERATOR_AIC,
        topic=RESEARCH_TOPIC,
        consent_id=CONSENT_ID,
        contact_phone=SYNTHETIC_PHONE,
        trace_id=RESEARCH_ALLOW_TRACE,
    )
    capture("research-allow", research_allow, consent)

    # ② 研究无同意：拒放行、不调用下游。
    research_deny = sidecar.research(
        actor=OPERATOR_AIC,
        topic=RESEARCH_TOPIC,
        consent_id=None,
        contact_phone=SYNTHETIC_PHONE,
        trace_id=RESEARCH_DENY_TRACE,
    )
    capture("research-deny", research_deny, None)

    # ③ 来源检索允许：MCP 工具，internal 声明级别。
    search_allow = sidecar.search_sources(
        actor=OPERATOR_AIC,
        query=SEARCH_QUERY,
        consent_id=CONSENT_ID,
        limit=SEARCH_LIMIT,
        trace_id=SEARCH_ALLOW_TRACE,
    )
    capture("search-allow", search_allow, consent)

    # ④ 撤销同一同意后再研究：CONSENT_REVOKED，不调用下游。
    revoked_consent = gateway.revoke_consent(CONSENT_ID)
    research_revoked = sidecar.research(
        actor=OPERATOR_AIC,
        topic=RESEARCH_TOPIC,
        consent_id=CONSENT_ID,
        trace_id=RESEARCH_REVOKED_TRACE,
    )
    capture("research-revoked", research_revoked, revoked_consent)

    # Defensive invariants: a drifted implementation must fail loudly, not emit bad evidence.
    outcomes = [path["allowed"] for path in paths]
    if outcomes != [True, False, True, False]:
        raise RuntimeError(
            "demo invariant violated: allow/deny outcomes are not as expected"
        )
    if "CONSENT_MISSING" not in research_deny.reason_codes:
        raise RuntimeError("demo invariant violated: missing consent was not denied")
    if "CONSENT_REVOKED" not in research_revoked.reason_codes:
        raise RuntimeError("demo invariant violated: revoked consent was not denied")
    if research_allow.forwarded_payload is None or (
        SYNTHETIC_PHONE
        in json.dumps(research_allow.forwarded_payload, ensure_ascii=False)
    ):
        raise RuntimeError("demo invariant violated: forwarded payload is not masked")
    if [path["trace_id"] for path in paths] != list(TRACE_IDS):
        raise RuntimeError("demo invariant violated: trace ids drifted")

    export_conformance_cases(cases, out / "conformance-cases.json")

    traces = {trace_id: ledger.trace(trace_id) for trace_id in TRACE_IDS}
    if any(len(events) != 1 for events in traces.values()):
        raise RuntimeError("demo invariant violated: expected one ledger event per trace")
    _write_json(out / "trace.json", traces)

    ok, record_count, first_bad_seq = ledger.verify()
    if not ok or record_count != len(TRACE_IDS):
        raise RuntimeError(
            f"demo invariant violated: ledger verify failed: "
            f"{ok, record_count, first_bad_seq}"
        )

    reason_counts: dict[str, int] = {}
    for path in paths:
        for code in path["reason_codes"]:
            reason_counts[code] = reason_counts.get(code, 0) + 1
    allowed_count = sum(1 for path in paths if path["allowed"])
    masked_count = sum(1 for path in paths if path["masked"])

    report: dict[str, Any] = {
        "schema": DEMO_REPORT_SCHEMA,
        "version": __version__,
        "generated_at": _utc_iso(FIXED_NOW),
        "fixed_now": _utc_iso(FIXED_NOW),
        "engine": "stub",
        "upstream": "StubDeerFlow",
        "cases": len(paths),
        "allowed": allowed_count,
        "denied": len(paths) - allowed_count,
        "masked": masked_count,
        "reason_codes": reason_counts,
        "trace_ids": list(TRACE_IDS),
        "ledger_verify": [ok, record_count, first_bad_seq],
        "actor": OPERATOR_AIC,
        "consent_id": CONSENT_ID,
        "capabilities": [RESEARCH_SKILL_ID, SOURCE_SEARCH_TOOL_ID],
        "paths": paths,
        "boundaries": list(BOUNDARIES),
    }

    report_text = json.dumps(report, ensure_ascii=False)
    summary = _summary_markdown(report)
    if SYNTHETIC_PHONE in report_text or SYNTHETIC_PHONE in summary:
        raise RuntimeError("demo invariant violated: raw synthetic phone leaked")

    _write_json(out / "report.json", report)
    (out / "summary.md").write_text(summary, encoding="utf-8")
    return report


def run_live_smoke(
    out_file: str | Path,
    *,
    base_url: str = DEFAULT_BASE_URL,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Probe ``{base_url}/health/ready`` and record the outcome (never raises on unreachable or invalid URL)."""
    payload: dict[str, Any] = {
        "schema": LIVE_SMOKE_SCHEMA,
        "at": _utc_iso(datetime.now(timezone.utc)),
        "base_url": str(base_url).rstrip("/"),
        "reachable": False,
        "health": None,
        "engine": "live-health-only",
        "note": LIVE_SMOKE_NOTE,
        "error": None,
    }
    try:
        upstream = HttpDeerFlow(base_url, timeout)
        health = upstream.health()
    except DeerFlowUnavailable as exc:
        payload["error"] = str(exc)
    else:
        payload["base_url"] = upstream.base_url
        payload["reachable"] = True
        payload["health"] = health
    _write_json(Path(out_file), payload)
    return payload


def build_parser() -> argparse.ArgumentParser:
    """Build the ``deerflow-acps`` argument parser (``demo`` and ``live-smoke``)."""
    parser = argparse.ArgumentParser(
        prog="deerflow-acps",
        description="DeerFlow 的 ACPs-R 侧车：可复跑 demo 与 live smoke（仅健康检查）",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    demo_parser = subparsers.add_parser(
        "demo", help="用固定时钟与合成数据生成 demo 证据文件"
    )
    demo_parser.add_argument(
        "--out",
        required=True,
        metavar="DIR",
        help="输出目录；会先移除其中同名的五份演示证据文件再重建",
    )

    smoke_parser = subparsers.add_parser(
        "live-smoke", help="GET {base-url}/health/ready 并写结果 JSON（不验证真实 LLM run）"
    )
    smoke_parser.add_argument(
        "--out", required=True, metavar="FILE", help="live-smoke 结果 JSON 路径"
    )
    smoke_parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        metavar="URL",
        help=f"DeerFlow 入口（默认 {DEFAULT_BASE_URL}）",
    )
    smoke_parser.add_argument(
        "--timeout",
        type=float,
        default=5.0,
        metavar="SECONDS",
        help="健康检查超时秒数（默认 5）",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return the process exit code (0 on success, argparse 2 on bad usage)."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "demo":
        report = run_demo(args.out)
        ok, count, first_bad_seq = report["ledger_verify"]
        print(f"demo evidence written to: {args.out}")
        print(
            "cases={cases} allowed={allowed} denied={denied} masked={masked} "
            "engine={engine} upstream={upstream}".format(**report)
        )
        print(f"trace_ids: {', '.join(report['trace_ids'])}")
        print(f"ledger verify: ok={ok} count={count} first_bad_seq={first_bad_seq}")
        print(f"reason_codes: {report['reason_codes']}")
        return 0

    if args.command == "live-smoke":
        payload = run_live_smoke(
            args.out, base_url=args.base_url, timeout=args.timeout
        )
        print(f"live-smoke written to: {args.out}")
        print(
            f"base_url={payload['base_url']} reachable={payload['reachable']} "
            f"engine={payload['engine']}"
        )
        if payload["error"]:
            print(f"error={payload['error']}")
        return 0

    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
