# 设计树自答（grill-with-docs，lead 代决）

用户已授权「除非 skill 建议问我，其他所有都授权给你」。事实来自标准研究、协议映射与基线审计三份文档。

| # | 问题 | 决定 |
|---|---|---|
| Q1 | ACPs-R 用在哪一层？ | 侧车适配层 + 共享网关；不改 DeerFlow 内核（ADR-0001）。 |
| Q2 | 对外暴露哪个能力？ | A2A `deerflow.research`；MCP `deerflow.source_search`（ADR-0002）。 |
| Q3 | 敏感数据怎么演示？ | 合成手机号 `13800138000` 放在消息 `parts[].data.contact_phone`，默认脱敏。 |
| Q4 | 真实 LLM 不可用怎么办？ | 用 `StubDeerFlow` + `engine=stub` 标注；live-smoke 仅健康检查（ADR-0003）。 |
| Q5 | 同意范围多大？ | 一条同意覆盖两个能力；`data_classes=("sensitive_personal","internal")`，`allow_raw=False`。 |
| Q6 | 如何跟独立 oracle 对齐？ | 用共享核心 `conformance` 导出 cases；`check-trace`/`verify-ledger` 联跑。 |
| Q7 | 是否起 HTTP 服务？ | v0.1 以库 + CLI demo 为主，`serve` 可选；不做 mTLS。 |
