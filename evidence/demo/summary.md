# DeerFlow × ACPs-R v0.1 demo 摘要

- 生成时间（固定时钟）：`2026-12-26T12:00:00Z`
- 版本：`0.1.0` · 引擎：`stub` · 上游：`StubDeerFlow`
- 审计账本：4 条记录，verify=true（first_bad_seq=None）
- 一致性用例：`conformance-cases.json`（4 条，schema `acps-r-conformance/v0.1`），供独立测试神谕的 `check-trace` 复核。

## 结果

| 路径 | trace_id | 绑定 | 能力 | 决定 | 理由码 | 义务 | 脱敏 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 研究（有同意） | `demo-deerflow-research-allow` | a2a | `deerflow.research` | allow | — | AUDIT, RETENTION, MASK | 是（手机号 → 138****8000） |
| 研究（无同意） | `demo-deerflow-research-deny` | a2a | `deerflow.research` | deny | CONSENT_MISSING | — | 不转发（下游未调用） |
| 来源检索（有同意） | `demo-deerflow-search-allow` | mcp | `deerflow.source_search` | allow | — | AUDIT, RETENTION | 否 |
| 研究（撤销同意后） | `demo-deerflow-research-revoked` | a2a | `deerflow.research` | deny | CONSENT_REVOKED | — | 不转发（下游未调用） |

## 计数

- 用例 4 条：允许 2，拒绝 2，脱敏 1 次。
- 理由码：CONSENT_MISSING ×1, CONSENT_REVOKED ×1。
- 研究允许路径的合成手机号在进入上游前被网关脱敏为 `138****8000`；拒绝路径不调用下游 stub。
- 原始合成手机号只出现在 `conformance-cases.json` 的请求快照中（独立测试神谕 需要它独立推算分级），账本 / 报告 / trace / 本摘要均不含。

## 证据文件

- `audit-ledger.jsonl` — SM3 哈希链账本（每次决定一条 `interaction.decision`）。
- `trace.json` — 四个固定 trace_id 各自的账本事件。
- `conformance-cases.json` — 4 条一致性用例（输入快照 + observed）。
- `report.json` — 机器可读的计数、理由码、核验结果与边界。
- `summary.md` — 本摘要。

## 边界

- 全部数据为合成数据（合成手机号仅用于演示脱敏），不含真实用户信息。
- 上游为进程内 StubDeerFlow（engine=stub），不调用真实 LLM，也不访问外部网络。
- v0.1 为演示级参考实现，非生产系统，非合规认证（不构成合规认证结论）。
- 正文内嵌 PII 不检测：检测只针对结构化字段的整值匹配，正文子串里的手机号等不会被脱敏。
- 未验证真实 LLM run：live-smoke 仅做 /health/ready 健康检查（engine=live-health-only），不代表真实 LLM 研究可用。
- 绕过侧车适配层直连 localhost:12026 不在本门禁内：门禁只覆盖经本侧车调用 ACPs 合规网关的路径。
- conformance-cases.json 为独立测试神谕复核保留合成请求快照（含原始合成手机号），其余证据文件不含原始手机号。
- 本地哈希链校验无法独自发现整链重写或尾部截断。

## 复跑与复核

```bash
PYTHONPATH=src .venv/bin/python -m deerflow_acps.cli demo --out evidence/demo
scripts/verify.sh   # pytest + demo + 独立测试神谕 check-trace / verify-ledger
```

`live-smoke` 只做健康检查（`live-health-only`），不代表真实 LLM 研究可用。
