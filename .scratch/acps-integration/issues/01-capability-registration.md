# 01: 登记 DeerFlow 的两个 ACPs-R 能力并可发现

**What to build:** `deerflow_acps` 侧车能构造 `ACPsGateway`、登记 DeerFlow 研究智能体（A2A skill
`deerflow.research`）与来源检索 MCP 工具（`deerflow.source_search`）；登记后 `discover` 可按
purpose=`research` 找到两者，绑定、用途、数据级别、字段白名单与文档契约一致。

**Blocked by:** None (can start immediately)

**Status:** done

- [x] `StubDeerFlow` / `DeerFlowUpstream` Protocol / `HttpDeerFlow.health()` 就位
- [x] `DeerFlowACPS(gateway, upstream)` 可登记 A2A agent card（含 skill）与 MCP tools
- [x] 公共常量：agent/operator AIC、两个 capability id
- [x] 测试断言 binding、allowed_purposes、max_data_class、input_fields、AIC 校验
- [x] 无外网、无真实 LLM 依赖

## Comments

- 2026-12-26 lead: 已合并 integration/acps-integration；15 passed。
