# zhangruiyi-felix-deerflow · ACPs-R 集成 spec

来源：`docs/project-charter.md`、`docs/grilling-decisions.md`、程序级
`docs/architecture/acps-refactored.md`；术语见本仓库 `GLOSSARY.md` 与程序根 `GLOSSARY.md`。

## Problem Statement

DeerFlow 的本地部署能接受研究请求，但研究消息中的用户个人数据没有统一的同意、目的、
分级与脱敏门禁，也没有可核验的审计。操作者需要在「能力已登记、同意可验证、敏感字段默认脱敏、
拒绝可追溯」的前提下使用科研助理能力。

## Solution

在 `zhangruiyi-felix-deerflow` 中实现 `deerflow_acps` 侧车适配层：
- 用共享核心的 `ACPsGateway` 登记 A2A 研究智能体（skill `deerflow.research`）与 MCP 工具
  `deerflow.source_search`；
- `DeerFlowACPS.research(...)` 组装 A2A Message 并经网关策略/脱敏后交给 A2A stub，stub 调用
  `DeerFlowUpstream.run_research(topic, context)`；`search_sources(...)` 走同一网关调用 MCP stub；
- 提供 `StubDeerFlow` / `HttpDeerFlow`（v0.1 只实现健康检查）、确定性的 `demo` CLI、`live-smoke`
  CLI 与证据导出（report/ledger/conformance cases/summary）。

## User Stories

1. 作为平台工程师，我要能从注册表发现 `deerflow.research`（binding=a2a）与 `deerflow.source_search`（binding=mcp）。
2. 作为研究请求者，我要在携带有效同意时提交研究任务，并得到上游 stub 的研究结果。
3. 作为数据保护官，我要 `contact_phone` 在进入上游之前被脱敏为 `138****8000`，原值不在账本中出现。
4. 作为数据保护官，我要没有同意时的研究请求被拒（`CONSENT_MISSING`）且上游未被调用。
5. 作为数据保护官，我要未登记的操作者被拒（`ACTOR_NOT_ACTIVE`）。
6. 作为数据保护官，我要被撤销的同意即时不可用（`CONSENT_REVOKED`）。
7. 作为数据保护官，我要声明为 `internal` 的请求在同意不覆盖 internal 时被拒（`CONSENT_CLASS_MISMATCH`）。
8. 作为审计员，我要每一次允许/拒绝都有 `interaction.decision` 哈希链记录，且 `verify` 通过。
9. 作为审计员，我要用 trace_id 找到研究请求的审计事件。
10. 作为测试者，我要导出与独立测试神谕对齐的 conformance cases，并由 `check-trace` 验证。
11. 作为运维，我要 `live-smoke` 能报告 DeerFlow `/health/ready` 是否可达，并如实标注
    `engine=live-health-only`（仅健康检查，不代表真实 LLM run 的引擎）。
12. 作为评审者，我要 demo 输出 `report.json`、`summary.md`，含 allowed/denied/masked 计数与理由码。
13. 作为平台工程师，我要同一同意可覆盖两个能力（capability_ids 列表）。
14. 作为安全评审者，我要拒绝路径不调用 `A2AAgentStub.send_message` 或 `McpToolStub.call_tool`。

## Implementation Decisions

- 包 `deerflow_acps`：`upstream.py`（`DeerFlowUpstream` Protocol、`StubDeerFlow`、`HttpDeerFlow`）、
  `adapter.py`（`DeerFlowACPS` 及 demo helper）、`cli.py`（`demo` / `live-smoke`）。
- AIC 常量：agent `1.2.156.3088.1.1.34C2.478BDF.3GF546.0JU4`；operator
  `1.2.156.3088.1.1.34C2.478BDF.3GF600.1BZJ`；ARSP salt `0x1234`（demo）。
- 能力登记：
  - A2A card skill：`{"id":"deerflow.research","name":"DeerFlow 深度研究","description":...}`；
    `register_a2a_agent(..., allowed_purposes=("research",), max_data_class=DataClass.SENSITIVE_PERSONAL, ...)`。
  - MCP tools：`[{"name":"deerflow.source_search","description":...,"inputSchema":{"type":"object","properties":{"query":{"type":"string"},"limit":{"type":"integer"}}}}]`；
    `allowed_purposes=("research",)`, `max_data_class=DataClass.INTERNAL`。
- 消息：`{"messageId": uuid4().hex, "role":"ROLE_USER", "parts":[{"data": {"topic": ..., "contact_phone": ...(可选)}}]}`。
- `DeerFlowACPS(gateway, upstream)`；`research(actor, topic, consent_id, contact_phone=None)` 返回 `InvocationResult`；
  `search_sources(actor, query, consent_id, limit=3)` 返回 `InvocationResult`。
- A2A handler：从 `parts[0]["data"]` 取 `topic`/`context`，调 `upstream.run_research(topic, context)`，
  返回 `{"kind":"message","messageId":..., "role":"ROLE_AGENT","parts":[{"data": {"thread_id":..., "text":..., "engine":...}}]}`。
- 请求的 `declared_classes` 用 ticket 09 给 gateway 的扩展参数传入（默认 `("sensitive_personal",)` 或 `()`）。
  `source_search` 用 `("internal",)`。
- 同意：`ConsentGrant(consent_id="consent-deerflow-001", subject="operator", grantee=OPERATOR_AIC,
  capability_ids=("deerflow.research","deerflow.source_search"), purposes=("research",),
  data_classes=(SENSITIVE_PERSONAL, INTERNAL), allow_raw=False, expires_at="2027-12-31T23:59:59Z")`。
- 固定时钟（demo）：`datetime(2026,12,26,12,0,tzinfo=timezone.utc)`，传给 `ACPsGateway(clock=...)`。
  固定策略时钟；ticket 11 后审计 `ts` 也由网关 `clock` 固定为 `2026-12-26T12:00:00Z`；
  A2A `messageId` 仍为 `uuid4`，因此 `conformance-cases.json` 与账本不逐字节稳定，
  报告/摘要中排除随机字段后语义一致（计数、决定、理由码与核验结论稳定）。
- 引擎标注：demo 上游为 `StubDeerFlow`，`report.engine="stub"`、`upstream="StubDeerFlow"`；
  `live-smoke` 仅做健康检查，`engine="live-health-only"`，`note` 只写「仅健康检查；未验证真实
  LLM run」，不冒充真实 LLM 推理，也不硬编码模型网关 8080 的可用性。
- demo CLI：`python -m deerflow_acps.cli demo --out DIR` → 写 `report.json`、`audit-ledger.jsonl`、
  `conformance-cases.json`、`summary.md`；`live-smoke --base-url ... --out FILE` 写 JSON。
- live smoke 仅使用 `HttpDeerFlow.health()`（`GET {base}/health/ready`，5s 超时），
  记录 `engine=live-health-only`，不验证真实 LLM run，不访问外部网络。
  `--base-url` 只接受 `http`/`https`；非 http(s) URL 不会抛裸 `TypeError`，而是明确记为不可达错误。

## Testing Decisions

- 只测公开行为：`DeerFlowACPS`、`StubDeerFlow`、`HttpDeerFlow.health` 的装配/调用；不测私有方法。
- seams：`DeerFlowACPS.register()/research()/search_sources()`、`discover(...)`、`audit.verify()/trace()`。
- 必测：登记后能力可发现；正向脱敏 + stub 收到掩码值 + ledger verify + trace；无同意拒绝 +
  stub 未调用 + deny 审计；未登记 actor 拒绝；撤销同意拒绝；declared internal 的同意级别门槛；
  conformance 导出结构与 JSON 序列化。
- 外部真实服务只作 `live-smoke` 脚本，不进 pytest 默认依赖（避免环境抖动导致假红）。

## Out of Scope

- 真实 LLM 推理验收、DeerFlow 源码修改、真实 A2A HTTP/SSE、mTLS、CAI、持久化注册中心。
- 绕过侧车适配层直连 `localhost:12026` 的路径不在本门禁内（ADR-0001）：门禁只覆盖经侧车调用
  ACPs 合规网关的路径，直连上游不经过能力登记、同意/分级检查、脱敏或审计。
- 上游 `/api/agents` 权限配置、DeerFlow thread 回收。
- 其他 DeerFlow 能力（resources/prompts/agents CRUD）。

## Further Notes

- 共享核心 v0.1 边界见 `../docs/architecture/acps-refactored.md` §8。
- 基线审计：`../docs/baseline/deploy-baseline-audit.md`（Docker VM OOM 风险、模型网关 8080 不可用）。
- 工程技能：setup（已完成：本仓库 AGENTS/docs/agents）→ grill（grilling-decisions）→ spec（本文）→
  tickets（issues/01..03）→ implement-spec/TDD → code-review → 验收证据。
