"""DeerFlow 的 ACPs-R 侧车适配层：能力登记与发现（ticket 01）。

本模块只负责把 DeerFlow 的两个能力声明登记到共享核心的 ``ACPsGateway``；
是否放行一次交互始终由网关的登记、同意、策略与脱敏决定，本层不自行放行数据。
"""

from __future__ import annotations

from copy import deepcopy

from acps_refactored.adapters.a2a import A2AAgentStub
from acps_refactored.adapters.mcp import McpToolStub
from acps_refactored.gateway import ACPsGateway
from acps_refactored.models import ActorState, CapabilityRecord, DataClass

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
        )
        self.source_stub = McpToolStub([deepcopy(_SOURCE_SEARCH_TOOL)])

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
