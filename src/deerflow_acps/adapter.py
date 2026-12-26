"""DeerFlow 的 ACPs-R 侧车适配层：能力登记与经网关的研究/检索调用（ticket 01/02）。

本模块把 DeerFlow 的两个能力声明登记到共享核心的 ``ACPsGateway``，并把研究
（A2A）与来源检索（MCP）请求交给网关；是否放行、脱敏与审计始终由网关决定，
本层不自行放行数据，也不假定下游看到的是原始载荷。
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any
from uuid import uuid4

from acps_refactored.adapters.a2a import A2AAgentStub
from acps_refactored.adapters.mcp import McpToolStub
from acps_refactored.gateway import ACPsGateway
from acps_refactored.models import (
    ActorState,
    CapabilityRecord,
    DataClass,
    InvocationResult,
)

from .upstream import DeerFlowUpstream, StubDeerFlow

__all__ = [
    "A2A_URL",
    "AGENT_AIC",
    "OPERATOR_AIC",
    "PURPOSE",
    "RESEARCH_SKILL_ID",
    "SOURCE_SEARCH_TOOL_ID",
    "DeerFlowACPS",
]

# demo 用黄金 AIC（ACPs 规范示例）；生产 AIC 由 ARSP 分配，本项目不声称已注册。
AGENT_AIC = "1.2.156.3088.1.1.34C2.478BDF.3GF546.0JU4"
OPERATOR_AIC = "1.2.156.3088.1.1.34C2.478BDF.3GF600.1BZJ"
RESEARCH_SKILL_ID = "deerflow.research"
SOURCE_SEARCH_TOOL_ID = "deerflow.source_search"
PURPOSE = "research"
A2A_URL = "http://localhost:12026/a2a"

# 确定性来源桩一次最多返回的条数（防止调用方传入过大的 limit）。
_MAX_STUB_SOURCES = 100

_RESEARCH_SKILL = {
    "id": RESEARCH_SKILL_ID,
    "name": "DeerFlow 深度研究",
    "description": "对给定主题执行深度研究并返回研究报告（DeerFlow Research Agent）。",
}

_SOURCE_SEARCH_TOOL = {
    "name": SOURCE_SEARCH_TOOL_ID,
    "description": "检索 DeerFlow 来源并返回来源摘要列表（v0.1 确定性结果）。",
    "inputSchema": {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "limit": {"type": "integer"},
        },
    },
}


class DeerFlowACPS:
    """DeerFlow 侧车：显式登记 A2A 研究智能体与 MCP 来源检索工具。"""

    def __init__(
        self, gateway: ACPsGateway, upstream: DeerFlowUpstream | None = None
    ) -> None:
        self.gateway = gateway
        self.upstream: DeerFlowUpstream = (
            upstream if upstream is not None else StubDeerFlow()
        )
        self.agent_aic = AGENT_AIC
        self.operator_aic = OPERATOR_AIC
        self.research_agent = A2AAgentStub(
            agent_aic=self.agent_aic,
            name="DeerFlow Research Agent",
            description="DeerFlow 深度研究智能体：经 ACPs 合规网关提供 deerflow.research 能力。",
            skills=[deepcopy(_RESEARCH_SKILL)],
            url=A2A_URL,
            handler=self._handle_research_message,
        )
        self.source_stub = McpToolStub(
            [deepcopy(_SOURCE_SEARCH_TOOL)],
            handlers={SOURCE_SEARCH_TOOL_ID: self._handle_source_search},
        )

    def register(self) -> None:
        """登记两个能力并把智能体身份置为 ACTIVE；重复调用保持同一结果。"""
        self.gateway.register_a2a_agent(
            self.agent_aic,
            self.research_agent.agent_card(),
            allowed_purposes=(PURPOSE,),
            max_data_class=DataClass.SENSITIVE_PERSONAL,
            allow_raw_sensitive=False,
            endpoint=self.research_agent.url,
        )
        self.gateway.register_mcp_server(
            self.agent_aic,
            self.source_stub.list_tools(),
            allowed_purposes=(PURPOSE,),
            max_data_class=DataClass.INTERNAL,
            allow_raw_sensitive=False,
        )
        self.gateway.register_actor(self.agent_aic, ActorState.ACTIVE)

    def capabilities(self) -> list[CapabilityRecord]:
        """返回本侧车登记的两个能力；未登记时返回空列表。"""
        registry = self.gateway.registry
        records = [
            registry.get(RESEARCH_SKILL_ID),
            registry.get(SOURCE_SEARCH_TOOL_ID),
        ]
        return [record for record in records if record is not None]

    # ------------------------------------------------------ 经网关的能力调用

    def research(
        self,
        *,
        actor: str,
        topic: str,
        consent_id: str | None,
        contact_phone: str | None = None,
        trace_id: str | None = None,
    ) -> InvocationResult:
        """经网关发起 A2A 研究；放行、脱敏与审计均由网关决定。"""
        data: dict[str, Any] = {"topic": topic}
        if contact_phone is not None:
            data["contact_phone"] = contact_phone
        message = {
            "messageId": uuid4().hex,
            "role": "ROLE_USER",
            "parts": [{"data": data}],
        }
        return self.gateway.invoke_a2a_skill(
            actor=actor,
            skill_id=RESEARCH_SKILL_ID,
            message=message,
            purpose=PURPOSE,
            consent_id=consent_id,
            agent=self.research_agent,
            trace_id=trace_id,
            declared_classes=("sensitive_personal",),
        )

    def search_sources(
        self,
        *,
        actor: str,
        query: str,
        consent_id: str | None,
        limit: int = 3,
        trace_id: str | None = None,
    ) -> InvocationResult:
        """经网关调用 MCP 来源检索；字段白名单等策略由网关决定。"""
        return self.gateway.invoke_mcp_tool(
            actor=actor,
            tool_name=SOURCE_SEARCH_TOOL_ID,
            arguments={"query": query, "limit": limit},
            purpose=PURPOSE,
            consent_id=consent_id,
            stub=self.source_stub,
            trace_id=trace_id,
            declared_classes=("internal",),
        )

    # ------------------------------------------------------- 下游 stub handlers

    def _handle_research_message(self, message: dict) -> dict:
        """A2A 下游：只消费网关转发后的 message（可能已脱敏），再调用上游。"""
        parts = message.get("parts") or []
        part = parts[0] if parts else None
        data = part.get("data") if isinstance(part, dict) else None
        if not isinstance(data, dict):
            raise ValueError("deerflow.research message requires a data part")
        topic = data.get("topic", "")
        result = self.upstream.run_research(topic, context=data)
        return {
            "kind": "message",
            "messageId": uuid4().hex,
            "role": "ROLE_AGENT",
            "parts": [
                {
                    "data": {
                        "thread_id": result.get("thread_id"),
                        "text": result.get("text"),
                        "engine": result.get("engine"),
                    }
                }
            ],
        }

    def _handle_source_search(self, arguments: dict) -> dict:
        """MCP 下游：返回确定性来源列表；不访问网络。"""
        limit = arguments.get("limit")
        count = 0
        if isinstance(limit, int) and not isinstance(limit, bool):
            count = max(0, min(limit, _MAX_STUB_SOURCES))
        return {
            "query": arguments.get("query"),
            "limit": limit,
            "sources": [
                {
                    "title": f"示例来源 {index}",
                    "url": f"https://example.invalid/source-{index}",
                }
                for index in range(1, count + 1)
            ],
        }
