"""Ticket 01 公开行为：DeerFlow 的 ACPs-R 能力登记、发现与上游健康检查。"""

from __future__ import annotations

import json
import socket
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import pytest

from acps_refactored.aic import validate_aic
from acps_refactored.audit import AuditLedger
from acps_refactored.gateway import ACPsGateway
from acps_refactored.models import ActorState, DataClass
from deerflow_acps import __version__
from deerflow_acps.adapter import (
    AGENT_AIC,
    OPERATOR_AIC,
    PURPOSE,
    RESEARCH_SKILL_ID,
    SOURCE_SEARCH_TOOL_ID,
    DeerFlowACPS,
)
from deerflow_acps.upstream import (
    DeerFlowUnavailable,
    DeerFlowUpstream,
    HttpDeerFlow,
    StubDeerFlow,
)


@pytest.fixture
def gateway(tmp_path: Path) -> ACPsGateway:
    return ACPsGateway(AuditLedger(tmp_path / "audit-ledger.jsonl"))


@pytest.fixture
def adapter(gateway: ACPsGateway) -> DeerFlowACPS:
    sidecar = DeerFlowACPS(gateway)
    sidecar.register()
    return sidecar


def test_package_exposes_a_version() -> None:
    assert isinstance(__version__, str) and __version__


def test_documented_constants_are_valid_acps_identifiers() -> None:
    assert AGENT_AIC == "1.2.156.3088.1.1.34C2.478BDF.3GF546.0JU4"
    assert OPERATOR_AIC == "1.2.156.3088.1.1.34C2.478BDF.3GF600.1BZJ"
    assert validate_aic(AGENT_AIC, "0x1234") == AGENT_AIC
    assert validate_aic(OPERATOR_AIC, "0x1234") == OPERATOR_AIC
    assert RESEARCH_SKILL_ID == "deerflow.research"
    assert SOURCE_SEARCH_TOOL_ID == "deerflow.source_search"
    assert PURPOSE == "research"


def test_constructor_does_not_register_until_register_is_called(
    gateway: ACPsGateway,
) -> None:
    sidecar = DeerFlowACPS(gateway)
    assert sidecar.gateway is gateway
    assert isinstance(sidecar.upstream, StubDeerFlow)
    assert gateway.registry.list() == []
    assert gateway.registry.get_actor_state(AGENT_AIC) is None
    assert sidecar.capabilities() == []

    sidecar.register()
    assert len(gateway.registry.list()) == 2


def test_custom_upstream_is_kept(gateway: ACPsGateway) -> None:
    upstream = StubDeerFlow()
    sidecar = DeerFlowACPS(gateway, upstream=upstream)
    assert sidecar.upstream is upstream


def test_register_is_idempotent_and_activates_the_agent(
    adapter: DeerFlowACPS, gateway: ACPsGateway
) -> None:
    adapter.register()

    records = gateway.registry.list()
    assert len(records) == 2
    assert {record.capability.id for record in records} == {
        RESEARCH_SKILL_ID,
        SOURCE_SEARCH_TOOL_ID,
    }
    assert gateway.registry.get_actor_state(AGENT_AIC) is ActorState.ACTIVE


def test_research_skill_is_registered_as_a2a(
    adapter: DeerFlowACPS, gateway: ACPsGateway
) -> None:
    record = gateway.registry.get(RESEARCH_SKILL_ID)
    assert record is not None
    capability = record.capability

    assert capability.binding == "a2a"
    assert capability.allowed_purposes == (PURPOSE,)
    assert capability.max_data_class is DataClass.SENSITIVE_PERSONAL
    assert capability.allow_raw_sensitive is False
    assert capability.title == "DeerFlow 深度研究"
    assert capability.input_fields is None
    assert record.agent_aic == AGENT_AIC
    assert record.endpoint == adapter.research_agent.url == "http://localhost:12026/a2a"

    card = adapter.research_agent.agent_card()
    assert card["name"] == "DeerFlow Research Agent"
    assert [skill["id"] for skill in card["skills"]] == [RESEARCH_SKILL_ID]


def test_source_search_is_registered_as_mcp_with_field_whitelist(
    adapter: DeerFlowACPS, gateway: ACPsGateway
) -> None:
    record = gateway.registry.get(SOURCE_SEARCH_TOOL_ID)
    assert record is not None
    capability = record.capability

    assert capability.binding == "mcp"
    assert capability.allowed_purposes == (PURPOSE,)
    assert capability.max_data_class is DataClass.INTERNAL
    assert capability.allow_raw_sensitive is False
    assert capability.input_fields is not None
    assert set(capability.input_fields) == {"query", "limit"}
    assert record.agent_aic == AGENT_AIC

    tools = adapter.source_stub.list_tools()
    assert [tool["name"] for tool in tools] == [SOURCE_SEARCH_TOOL_ID]
    schema = tools[0]["inputSchema"]
    assert schema["type"] == "object"
    assert set(schema["properties"]) == {"query", "limit"}
    assert schema["properties"]["query"]["type"] == "string"
    assert schema["properties"]["limit"]["type"] == "integer"


def test_discover_by_research_purpose_returns_both_capabilities(
    adapter: DeerFlowACPS, gateway: ACPsGateway
) -> None:
    found = gateway.registry.discover(purpose=PURPOSE)

    assert len(found) == 2
    assert {record.capability.id for record in found} == {
        RESEARCH_SKILL_ID,
        SOURCE_SEARCH_TOOL_ID,
    }
    assert {record.capability.id: record.capability.binding for record in found} == {
        RESEARCH_SKILL_ID: "a2a",
        SOURCE_SEARCH_TOOL_ID: "mcp",
    }
    assert {record.capability.id for record in adapter.capabilities()} == {
        RESEARCH_SKILL_ID,
        SOURCE_SEARCH_TOOL_ID,
    }

    # 数据级别上限仍能区分两个能力：internal 上限只发现 source_search。
    internal_only = gateway.registry.discover(
        purpose=PURPOSE, max_data_class=DataClass.INTERNAL
    )
    assert [record.capability.id for record in internal_only] == [SOURCE_SEARCH_TOOL_ID]


def test_stub_health_is_deterministic() -> None:
    assert StubDeerFlow().health() == {"status": "ok", "engine": "stub"}


def test_stub_run_research_is_deterministic_and_records_calls() -> None:
    stub = StubDeerFlow()
    context = {"contact_phone": "138****8000"}

    result = stub.run_research("ACPs 合规网关", context)
    assert result == {
        "thread_id": "stub-0001",
        "text": "[stub] 研究报告：ACPs 合规网关",
        "engine": "stub",
    }
    assert stub.calls == [{"topic": "ACPs 合规网关", "context": context}]

    assert stub.run_research("ACPs 合规网关") == result
    assert stub.calls[-1] == {"topic": "ACPs 合规网关", "context": None}
    assert len(stub.calls) == 2


def test_stub_and_http_upstreams_satisfy_the_protocol() -> None:
    assert isinstance(StubDeerFlow(), DeerFlowUpstream)
    assert isinstance(HttpDeerFlow("http://127.0.0.1:1"), DeerFlowUpstream)


def test_http_base_url_requires_an_http_or_https_scheme_with_host() -> None:
    for bad in (
        "file:///tmp/health/ready",
        "ftp://127.0.0.1/health",
        "localhost:12026",
        "http://",
        "",
    ):
        with pytest.raises(DeerFlowUnavailable):
            HttpDeerFlow(bad, timeout=0.2)


@contextmanager
def _http_server(status: int) -> Iterator[tuple[str, list[str]]]:
    seen_paths: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            seen_paths.append(self.path)
            raw = json.dumps(
                {"status": "ready", "service": "deer-flow-gateway"}
            ).encode("utf-8")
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


def test_http_health_gets_health_ready_and_reports_ok() -> None:
    with _http_server(200) as (base_url, seen_paths):
        upstream = HttpDeerFlow(f"{base_url}/", timeout=2.0)
        assert upstream.base_url == base_url
        result = upstream.health()

    assert seen_paths == ["/health/ready"]
    assert result["status"] == "ok"
    assert result["http_status"] == 200


def test_http_health_non_200_raises_unavailable() -> None:
    with _http_server(503) as (base_url, seen_paths):
        with pytest.raises(DeerFlowUnavailable):
            HttpDeerFlow(base_url, timeout=2.0).health()

    assert seen_paths == ["/health/ready"]


def test_http_health_unreachable_raises_unavailable() -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    with pytest.raises(DeerFlowUnavailable):
        HttpDeerFlow(f"http://127.0.0.1:{port}", timeout=0.2).health()


def test_http_research_is_out_of_scope_in_v01() -> None:
    with pytest.raises(NotImplementedError):
        HttpDeerFlow("http://127.0.0.1:1", timeout=0.2).run_research("topic")
