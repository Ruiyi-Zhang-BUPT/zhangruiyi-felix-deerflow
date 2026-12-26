"""Ticket 02 公开行为：研究/检索经网关的策略、脱敏与审计端到端。"""

from __future__ import annotations

from pathlib import Path

import pytest

from acps_refactored.audit import AuditLedger
from acps_refactored.gateway import ACPsGateway
from acps_refactored.models import ConsentGrant, DataClass
from deerflow_acps.adapter import (
    OPERATOR_AIC,
    PURPOSE,
    RESEARCH_SKILL_ID,
    SOURCE_SEARCH_TOOL_ID,
    DeerFlowACPS,
)

SENSITIVE_PERSONAL = DataClass.SENSITIVE_PERSONAL
INTERNAL = DataClass.INTERNAL
RAW_PHONE = "13800138000"
MASKED_PHONE = "138****8000"
OTHER_ACTOR = "1.2.156.3088.1.1.34C2.478BDF.3GF600.1BZZ"


def _consent(consent_id: str = "c1", **overrides: object) -> ConsentGrant:
    fields: dict[str, object] = {
        "consent_id": consent_id,
        "subject": "operator",
        "grantee": OPERATOR_AIC,
        "capability_ids": (RESEARCH_SKILL_ID, SOURCE_SEARCH_TOOL_ID),
        "purposes": (PURPOSE,),
        "data_classes": (SENSITIVE_PERSONAL, INTERNAL),
        "allow_raw": False,
        "expires_at": "2027-12-31T23:59:59Z",
    }
    fields.update(overrides)
    return ConsentGrant(**fields)


@pytest.fixture
def ledger(tmp_path: Path) -> AuditLedger:
    return AuditLedger(tmp_path / "audit-ledger.jsonl")


@pytest.fixture
def gateway(ledger: AuditLedger) -> ACPsGateway:
    gateway = ACPsGateway(ledger)
    gateway.register_actor(OPERATOR_AIC)
    gateway.grant_consent(_consent())
    return gateway


@pytest.fixture
def adapter(gateway: ACPsGateway) -> DeerFlowACPS:
    sidecar = DeerFlowACPS(gateway)
    sidecar.register()
    return sidecar


def test_research_with_consent_masks_phone_before_it_reaches_upstream(
    adapter: DeerFlowACPS,
) -> None:
    result = adapter.research(
        actor=OPERATOR_AIC,
        topic="ACPs 合规网关",
        consent_id="c1",
        contact_phone=RAW_PHONE,
        trace_id="trace-research-allow",
    )

    assert result.allowed is True
    assert result.reason_codes == []
    assert result.result["kind"] == "message"
    assert result.result["role"] == "ROLE_AGENT"
    assert result.result["parts"][0]["data"] == {
        "thread_id": "stub-0001",
        "text": "[stub] 研究报告：ACPs 合规网关",
        "engine": "stub",
    }

    assert adapter.upstream.calls == [
        {
            "topic": "ACPs 合规网关",
            "context": {"topic": "ACPs 合规网关", "contact_phone": MASKED_PHONE},
        }
    ]
    assert adapter.upstream.calls[0]["context"]["contact_phone"] == MASKED_PHONE
    assert (
        result.forwarded_payload["parts"][0]["data"]["contact_phone"] == MASKED_PHONE
    )
    assert (
        adapter.research_agent.calls[0]["parts"][0]["data"]["contact_phone"]
        == MASKED_PHONE
    )


def test_research_writes_verifiable_audit_trace_without_raw_phone(
    adapter: DeerFlowACPS, ledger: AuditLedger
) -> None:
    result = adapter.research(
        actor=OPERATOR_AIC,
        topic="ACPs 合规网关",
        consent_id="c1",
        contact_phone=RAW_PHONE,
        trace_id="trace-research-audit",
    )

    assert ledger.verify() == (True, 1, None)
    events = ledger.trace("trace-research-audit")
    assert len(events) == 1
    event = events[0]
    assert event["seq"] == result.audit_seq
    assert event["event_type"] == "interaction.decision"
    assert event["decision"] == "allow"
    assert event["capability_id"] == RESEARCH_SKILL_ID
    assert event["binding"] == "a2a"
    assert event["trace_id"] == "trace-research-audit"
    assert event["masked"] is True
    assert "MASK" in event["obligations"]
    assert event["data_classes"] == [SENSITIVE_PERSONAL.value]
    assert RAW_PHONE not in ledger.path.read_text(encoding="utf-8")


def test_research_without_consent_is_denied_audited_and_never_reaches_upstream(
    adapter: DeerFlowACPS, ledger: AuditLedger
) -> None:
    result = adapter.research(
        actor=OPERATOR_AIC,
        topic="ACPs 合规网关",
        consent_id=None,
        contact_phone=RAW_PHONE,
        trace_id="trace-research-deny",
    )

    assert result.allowed is False
    assert "CONSENT_MISSING" in result.reason_codes
    assert result.result is None
    assert result.forwarded_payload is None
    assert adapter.research_agent.calls == []
    assert adapter.upstream.calls == []

    assert ledger.verify() == (True, 1, None)
    events = ledger.trace("trace-research-deny")
    assert len(events) == 1
    assert events[0]["event_type"] == "interaction.decision"
    assert events[0]["decision"] == "deny"
    assert events[0]["capability_id"] == RESEARCH_SKILL_ID
    assert "CONSENT_MISSING" in events[0]["reasons"]
    assert RAW_PHONE not in ledger.path.read_text(encoding="utf-8")


def test_unregistered_actor_is_denied_without_downstream_call(
    gateway: ACPsGateway, adapter: DeerFlowACPS, ledger: AuditLedger
) -> None:
    gateway.grant_consent(_consent("c-other", grantee=OTHER_ACTOR))

    result = adapter.research(
        actor=OTHER_ACTOR,
        topic="ACPs 合规网关",
        consent_id="c-other",
        trace_id="trace-actor-inactive",
    )

    assert result.allowed is False
    assert "ACTOR_NOT_ACTIVE" in result.reason_codes
    assert result.result is None
    assert adapter.research_agent.calls == []
    assert adapter.upstream.calls == []
    assert ledger.verify() == (True, 1, None)
    event = ledger.trace("trace-actor-inactive")[0]
    assert event["decision"] == "deny"
    assert "ACTOR_NOT_ACTIVE" in event["reasons"]


def test_revoked_consent_is_denied_without_downstream_call(
    gateway: ACPsGateway, adapter: DeerFlowACPS, ledger: AuditLedger
) -> None:
    gateway.revoke_consent("c1")

    result = adapter.research(
        actor=OPERATOR_AIC,
        topic="ACPs 合规网关",
        consent_id="c1",
        trace_id="trace-consent-revoked",
    )

    assert result.allowed is False
    assert "CONSENT_REVOKED" in result.reason_codes
    assert result.result is None
    assert adapter.research_agent.calls == []
    assert adapter.upstream.calls == []
    assert ledger.verify() == (True, 1, None)
    assert ledger.trace("trace-consent-revoked")[0]["decision"] == "deny"


def test_research_declares_sensitive_class_and_requires_matching_consent(
    gateway: ACPsGateway, adapter: DeerFlowACPS, ledger: AuditLedger
) -> None:
    gateway.grant_consent(_consent("c-internal-only", data_classes=(INTERNAL,)))

    denied = adapter.research(
        actor=OPERATOR_AIC,
        topic="ACPs 合规网关",
        consent_id="c-internal-only",
        trace_id="trace-class-mismatch",
    )

    assert denied.allowed is False
    assert "CONSENT_CLASS_MISMATCH" in denied.reason_codes
    assert denied.result is None
    assert adapter.research_agent.calls == []
    assert adapter.upstream.calls == []
    event = ledger.trace("trace-class-mismatch")[0]
    assert event["decision"] == "deny"
    # 未携带手机号、也无 PII：sensitive_personal 只能来自声明的级别。
    assert event["data_classes"] == [SENSITIVE_PERSONAL.value]

    allowed = adapter.research(
        actor=OPERATOR_AIC,
        topic="ACPs 合规网关",
        consent_id="c1",
        trace_id="trace-class-allowed",
    )
    assert allowed.allowed is True
    assert allowed.effective_classes == (SENSITIVE_PERSONAL,)
    assert ledger.trace("trace-class-allowed")[0]["decision"] == "allow"
    assert ledger.verify() == (True, 2, None)


def test_search_sources_with_internal_consent_is_allowed_and_deterministic(
    gateway: ACPsGateway, adapter: DeerFlowACPS, ledger: AuditLedger
) -> None:
    gateway.grant_consent(_consent("c-internal-only", data_classes=(INTERNAL,)))

    result = adapter.search_sources(
        actor=OPERATOR_AIC,
        query="ACPs 合规网关",
        consent_id="c-internal-only",
        limit=2,
        trace_id="trace-search-allow",
    )

    assert result.allowed is True
    assert result.result == {
        "query": "ACPs 合规网关",
        "limit": 2,
        "sources": [
            {"title": "示例来源 1", "url": "https://example.invalid/source-1"},
            {"title": "示例来源 2", "url": "https://example.invalid/source-2"},
        ],
    }
    assert result.forwarded_payload == {"query": "ACPs 合规网关", "limit": 2}
    assert adapter.source_stub.calls == [
        (SOURCE_SEARCH_TOOL_ID, {"query": "ACPs 合规网关", "limit": 2})
    ]
    event = ledger.trace("trace-search-allow")[0]
    assert event["decision"] == "allow"
    assert event["binding"] == "mcp"
    assert event["capability_id"] == SOURCE_SEARCH_TOOL_ID
    assert event["data_classes"] == [INTERNAL.value]
    assert "MASK" not in event["obligations"]


def test_search_sources_declares_internal_class_and_requires_internal_consent(
    gateway: ACPsGateway, adapter: DeerFlowACPS, ledger: AuditLedger
) -> None:
    gateway.grant_consent(
        _consent("c-sensitive-only", data_classes=(SENSITIVE_PERSONAL,))
    )

    result = adapter.search_sources(
        actor=OPERATOR_AIC,
        query="ACPs 合规网关",
        consent_id="c-sensitive-only",
        trace_id="trace-search-class-mismatch",
    )

    assert result.allowed is False
    assert "CONSENT_CLASS_MISMATCH" in result.reason_codes
    assert result.result is None
    assert adapter.source_stub.calls == []
    assert ledger.verify() == (True, 1, None)
    event = ledger.trace("trace-search-class-mismatch")[0]
    assert event["decision"] == "deny"
    assert event["data_classes"] == [INTERNAL.value]


def test_search_sources_without_consent_is_denied_and_audited(
    adapter: DeerFlowACPS, ledger: AuditLedger
) -> None:
    result = adapter.search_sources(
        actor=OPERATOR_AIC,
        query="ACPs 合规网关",
        consent_id=None,
        trace_id="trace-search-deny",
    )

    assert result.allowed is False
    assert "CONSENT_MISSING" in result.reason_codes
    assert result.result is None
    assert result.forwarded_payload is None
    assert adapter.source_stub.calls == []
    assert ledger.verify() == (True, 1, None)
    event = ledger.trace("trace-search-deny")[0]
    assert event["event_type"] == "interaction.decision"
    assert event["decision"] == "deny"
    assert event["capability_id"] == SOURCE_SEARCH_TOOL_ID
    assert "CONSENT_MISSING" in event["reasons"]


def test_gateway_field_whitelist_rejects_unregistered_source_search_field(
    gateway: ACPsGateway, adapter: DeerFlowACPS, ledger: AuditLedger
) -> None:
    result = gateway.invoke_mcp_tool(
        actor=OPERATOR_AIC,
        tool_name=SOURCE_SEARCH_TOOL_ID,
        arguments={"query": "ACPs 合规网关", "limit": 2, "evil": "y"},
        purpose=PURPOSE,
        consent_id="c1",
        stub=adapter.source_stub,
        trace_id="trace-search-field",
        declared_classes=("internal",),
    )

    assert result.allowed is False
    assert "FIELD_NOT_REGISTERED" in result.reason_codes
    assert result.result is None
    assert adapter.source_stub.calls == []
    assert ledger.verify() == (True, 1, None)
    event = ledger.trace("trace-search-field")[0]
    assert event["decision"] == "deny"
    assert "FIELD_NOT_REGISTERED" in event["reasons"]


def test_audit_chain_stays_valid_across_allow_and_deny_interactions(
    gateway: ACPsGateway, adapter: DeerFlowACPS, ledger: AuditLedger
) -> None:
    adapter.research(
        actor=OPERATOR_AIC,
        topic="ACPs 合规网关",
        consent_id="c1",
        contact_phone=RAW_PHONE,
        trace_id="trace-mix-allow-a2a",
    )
    adapter.research(
        actor=OPERATOR_AIC,
        topic="ACPs 合规网关",
        consent_id=None,
        trace_id="trace-mix-deny-a2a",
    )
    adapter.search_sources(
        actor=OPERATOR_AIC,
        query="ACPs 合规网关",
        consent_id="c1",
        trace_id="trace-mix-allow-mcp",
    )
    gateway.invoke_mcp_tool(
        actor=OPERATOR_AIC,
        tool_name=SOURCE_SEARCH_TOOL_ID,
        arguments={"query": "x", "limit": 1, "evil": "y"},
        purpose=PURPOSE,
        consent_id="c1",
        stub=adapter.source_stub,
        trace_id="trace-mix-deny-field",
        declared_classes=("internal",),
    )
    gateway.revoke_consent("c1")
    adapter.research(
        actor=OPERATOR_AIC,
        topic="ACPs 合规网关",
        consent_id="c1",
        trace_id="trace-mix-deny-revoked",
    )

    assert ledger.verify() == (True, 5, None)
    assert {record["event_type"] for record in ledger.records()} == {
        "interaction.decision"
    }
    decisions = [
        ledger.trace(trace_id)[0]["decision"]
        for trace_id in (
            "trace-mix-allow-a2a",
            "trace-mix-deny-a2a",
            "trace-mix-allow-mcp",
            "trace-mix-deny-field",
            "trace-mix-deny-revoked",
        )
    ]
    assert decisions == ["allow", "deny", "allow", "deny", "deny"]
    assert len(ledger.trace("trace-mix-allow-a2a")) == 1
    assert RAW_PHONE not in ledger.path.read_text(encoding="utf-8")
