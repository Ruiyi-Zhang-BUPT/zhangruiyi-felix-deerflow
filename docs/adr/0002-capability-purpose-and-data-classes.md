# 能力、处理目的与数据分级的约定

DeerFlow 侧车适配层登记两个能力：A2A `deerflow.research`（处理目的 `research`，最高
`sensitive_personal`，默认 `allow_raw_sensitive=false`）与 MCP `deerflow.source_search`
（处理目的 `research`，最高 `internal`，允许字段 `query`/`limit`）。
研究消息的 `parts[].data.contact_phone` 若携带手机号（合成数据），按 `sensitive_personal`
检测并默认脱敏；未经同意或目的不符一律拒绝。

## 后果

- 同意凭据的 `capability_ids` 必须逐个覆盖被调用能力；同一同意可列两个能力。
- 测试里出现的 13800138000 等均为公开合成示例数据，不是真实用户信息。
- 正文内嵌 PII 不在 v0.1 的检测范围（与共享核心边界一致）。
