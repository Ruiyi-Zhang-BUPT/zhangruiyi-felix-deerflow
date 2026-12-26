# 03: 可复跑 demo、一致性用例与 live smoke

**What to build:** `python -m deerflow_acps.cli demo --out DIR` 以固定时钟与固定合成数据跑通
「允许（脱敏）研究」「无同意拒绝」「来源检索允许」三条路径，产出 report.json、audit-ledger.jsonl、
conformance-cases.json、summary.md；`live-smoke` 访问上游 `/health/ready` 并写结果 JSON；
`scripts/verify.sh` 串起 pytest、demo，并调用独立 oracle 的 `check-trace` 与 `verify-ledger`。

**Blocked by:** 02

**Status:** done

- [x] demo 可重复运行且计数稳定（allowed/denied/masked、理由码、trace_ids、engine=stub）
- [x] conformance cases 含 capability/consent/request/now/observed，与 oracle schema 对齐
- [x] live-smoke 结果标明 `engine`（live health only）与 HTTP 状态/可达性，不冒充 LLM 推理
- [x] README 写清安装、运行、证据与边界；scripts/verify.sh 可复跑
- [x] 形成 evidence/ 下原始输出；pytest 仍全绿

## Comments

- 2026-12-26 lead: 已合并；34 passed；check-trace 4/4；verify-ledger OK；live-smoke 真实 /health/ready 本次 503（如实记录，稍后复核）。
