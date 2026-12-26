# 02: 研究/检索经网关的策略、脱敏与审计端到端

**What to build:** `DeerFlowACPS.research(...)` 与 `search_sources(...)` 走 ACPs 网关：有同意时
研究消息中的合成手机号被脱敏后才到达上游 stub，并返回结果；无同意/未登记/撤销/级别不符时被拒且
不调用下游；允许与拒绝都写审计哈希链，可按 trace 查。声明级别（`declared_classes`）生效。

**Blocked by:** 01

**Status:** done

- [x] 正向：stub 收到 `contact_phone == "138****8000"`，`forwarded_payload` 已掩码，`allowed=True`
- [x] 正向：`ledger.verify() == (True, n, None)`，trace 有 `interaction.decision`；账本全文无原手机号
- [x] 负向（至少 3 条）：无同意 → CONSENT_MISSING；未登记 actor → ACTOR_NOT_ACTIVE；撤销 → CONSENT_REVOKED；
      下游 calls 保持为空，deny 审计存在
- [x] declared_classes=("internal",) 且同意不含 internal → CONSENT_CLASS_MISMATCH；同意含 internal → 允许
- [x] `search_sources` 正向/无同意反向均覆盖；字段白名单 `query`/`limit` 生效
- [x] 全部既有测试仍绿

## Comments

- 2026-12-26 lead: 已合并 integration/acps-integration；全量 26 passed。
