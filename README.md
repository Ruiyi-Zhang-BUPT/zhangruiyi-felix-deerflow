# zhangruiyi-felix-deerflow

[![CI](https://github.com/Ruiyi-Zhang-BUPT/zhangruiyi-felix-deerflow/actions/workflows/ci.yml/badge.svg)](https://github.com/Ruiyi-Zhang-BUPT/zhangruiyi-felix-deerflow/actions/workflows/ci.yml) [![CodeQL](https://github.com/Ruiyi-Zhang-BUPT/zhangruiyi-felix-deerflow/actions/workflows/codeql.yml/badge.svg)](https://github.com/Ruiyi-Zhang-BUPT/zhangruiyi-felix-deerflow/actions/workflows/codeql.yml) [![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

ACPs-R v0.1 的本地旁路适配项目（DeerFlow 侧车）：在 DeerFlow 前面加一层
共享核心 `ACPsGateway`，让研究（A2A）与来源检索（MCP）经统一的能力登记、
同意/目的/分级检查、默认脱敏与 SM3 哈希链审计。v0.1 是 **demo 级参考实现**，
不是生产系统，也不是合规认证。

## 目的

- 把 `deerflow.research`（A2A skill）与 `deerflow.source_search`（MCP tool）登记到
  共享核心的 `ACPsGateway`；
- `DeerFlowACPS.research(...)` / `search_sources(...)` 组装请求并经网关调用
  in-process stub（`A2AAgentStub` / `McpToolStub`）；放行、拒绝、脱敏、字段白名单
  与审计全部由网关决定，侧车不自行放行数据；
- 提供固定时钟、固定合成数据的可复跑 `demo`，导出与独立测试神谕对齐的一致性用例，
  以及只做健康检查的 `live-smoke`。

不在 v0.1 范围：真实 LLM 研究 run 验收、真实 A2A HTTP/SSE、mTLS、持久化注册中心、
DeerFlow 上游 `/api/agents` 权限配置等。详见 `.scratch/acps-integration/spec.md`。

## 目录

```
src/deerflow_acps/upstream.py   DeerFlowUpstream Protocol · StubDeerFlow · HttpDeerFlow（仅 health）
src/deerflow_acps/adapter.py    DeerFlowACPS：register / research / search_sources
src/deerflow_acps/cli.py        CLI：demo · live-smoke
tests/                          test_registration.py · test_research_flow.py · test_demo.py
scripts/verify.sh               一键复核：pytest → demo → 独立测试神谕
evidence/                       真实命令产生的证据（提交进 git）
```

## 快速开始

前置：Python 3.12。仓库 `.venv` 已装 `pytest` 与 editable 的共享核心
`acps-refactored`；本包本身未 install 为 editable，CLI 用 `PYTHONPATH=src` 即可
（pytest 由 `pyproject.toml` 的 `pythonpath = ["src"]` 自动生效）。都需要在仓库根运行。

```bash
# 全量测试（注意：pyproject 自带 -q，再加 -q 会变成 -qq 而隐藏 "N passed" 行）
.venv/bin/python -m pytest -q -o addopts=

# 可复跑 demo（固定时钟 + 合成数据）→ 覆盖重建 evidence/demo/ 下 5 个文件
PYTHONPATH=src .venv/bin/python -m deerflow_acps.cli demo --out evidence/demo

# 只做健康检查的 live smoke（记录结果即成功退出 0）
PYTHONPATH=src .venv/bin/python -m deerflow_acps.cli live-smoke \
  --out evidence/live-smoke.json --base-url http://localhost:12026 --timeout 5

# 一键复核（pytest → demo → 独立测试神谕 check-trace → verify-ledger）
scripts/verify.sh
```

环境说明：

- `scripts/verify.sh` 需要同级的独立测试神谕仓库 `../zhangruiyi-felix-testtools`
  （它有自己的 `.venv` 与 `src/`，不 import 生产核心）；可用 `ACPS_ORACLE_ROOT`
  覆盖该路径。在 git worktree 中 `ROOT/..` 不是主检出，脚本会经
  `git rev-parse --git-common-dir` 回退定位主检出旁的 testtools。
- git worktree 不携带 `.venv`；可把工作区的 `.venv` 软链到主检出的 `.venv` 再运行
  `verify.sh`（`.venv` 不入库）。
- `scripts/verify.sh` 用 `.venv/bin/python -m pytest -q -o addopts=`
  抵消 pyproject 自带的 `-q`，让输出保留 `36 passed` 总结行。

## CLI

`python -m deerflow_acps.cli <command>`；`main(argv=None) -> int`。

### `demo --out DIR`

固定时钟 `datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)`；账本在
`DIR/audit-ledger.jsonl`；`ACPsGateway(ledger, clock=...)`（固定策略时钟，审计事件
`ts` 也由网关 `clock` 固定为 `2026-12-26T12:00:00Z`）；`DeerFlowACPS(gateway)`
（`StubDeerFlow`）；`gateway.register_actor(OPERATOR_AIC)`；同意凭据
`consent-deerflow-001`（grantee=`OPERATOR_AIC`，capability=`deerflow.research` +
`deerflow.source_search`，purpose=`research`，data_classes=`sensitive_personal` +
`internal`，`allow_raw=False`，`expires_at=2027-12-31T23:59:59Z`）。四条路径使用固定
`trace_id`：

| 路径 | trace_id | 能力 / 绑定 | 同意 | 预期 |
| --- | --- | --- | --- | --- |
| research-allow | `demo-deerflow-research-allow` | `deerflow.research` / a2a | `consent-deerflow-001` | allow；`contact_phone=13800138000` 进入网关前被脱敏为 `138****8000`；义务含 `MASK` |
| research-deny | `demo-deerflow-research-deny` | `deerflow.research` / a2a | 无（`consent_id=None`） | deny `CONSENT_MISSING`；不调用下游 |
| search-allow | `demo-deerflow-search-allow` | `deerflow.source_search` / mcp | `consent-deerflow-001` | allow；`query="ACPs 合规", limit=2`；`internal` |
| research-revoked | `demo-deerflow-research-revoked` | `deerflow.research` / a2a | 撤销后的凭据快照 | deny `CONSENT_REVOKED`；不调用下游 |

每次运行先删除并重建 `DIR` 下 5 个文件，退出码 0：

- `audit-ledger.jsonl` — 每次决定一条 `interaction.decision` 的 SM3 哈希链账本（只含摘要/分级/决定）；
- `trace.json` — `{trace_id: ledger.trace(trace_id)}`；
- `conformance-cases.json` — `acps-r-conformance/v0.1`，4 条用例（`case_id == trace_id`）。
  `capability` 取 `gateway.registry.get(...).capability`；`consent` 是该路径当时的真实对象
  （无同意为 `null`，撤销路径为 revoked 快照）；`request` 是 `PolicyRequest`，其
  `declared_classes` 与 `payload` 是侧车实际交给网关的原始值（A2A 的 `messageId` 由侧车适配层
  每次生成，所以该文件不是逐字节可复现，但 4 条判定与计数稳定）；`observed` 由
  `observed_from_result(result)` 生成；
- `report.json` — `schema=acps-r-deerflow-demo-report/v0.1`、`generated_at`（固定时钟）、
  `engine=stub`、`upstream=StubDeerFlow`、`cases=4`、`allowed=2`、`denied=2`、`masked=1`、
  `reason_codes={"CONSENT_MISSING": 1, "CONSENT_REVOKED": 1}`、`trace_ids`、
  `ledger_verify=[true, 4, null]`、`paths`、`boundaries`；
- `summary.md` — 人读摘要、计数、证据清单与边界声明。

`13800138000` 只出现在 `conformance-cases.json` 的请求快照中（独立测试神谕需据此独立推算分级）；
账本、报告、trace 与摘要均不含原始手机号（脱敏值为 `138****8000`）。

### `live-smoke --out FILE [--base-url http://localhost:12026] [--timeout 5]`

只用 `HttpDeerFlow(base_url, timeout).health()` 访问 `GET {base_url}/health/ready`，
把结果写到 `FILE`（父目录自动创建），**不做真实研究 run**：

```json
{
  "schema": "acps-r-deerflow-live-smoke/v0.1",
  "at": "2026-12-26T03:50:46.092139Z",
  "base_url": "http://localhost:12026",
  "reachable": false,
  "health": null,
  "engine": "live-health-only",
  "note": "仅健康检查；未验证真实 LLM run",
  "error": "DeerFlow health check returned HTTP 503: http://localhost:12026/health/ready"
}
```

仅 HTTP 200 记为 `reachable=true` 且 `health` 为 `HttpDeerFlow.health()` 的结果
（`status/http_status/base_url`，可带 `detail`），`error=null`。不可达或非 200 如实记录
`reachable=false`、`health=null`、`error` 为错误文本；两种情况都写文件并退出 0，
只有参数错误才由 argparse 以退出码 2 拒绝。

### `scripts/verify.sh`

`set -euo pipefail`，`cd` 到仓库根（由脚本自身位置解析，可从任意目录绝对路径调用）：

1. `.venv/bin/python -m pytest -q -o addopts=`（全量 36 passed）；
2. `.venv/bin/python -m deerflow_acps.cli demo --out evidence/demo`（`PYTHONPATH=$ROOT/src`）；
3. 独立测试神谕（`PYTHONPATH=$ORACLE_ROOT/src`，用它自己的 `.venv/bin/python`）：
   `python -m acps_oracle.cli check-trace evidence/demo/conformance-cases.json --out evidence/demo/oracle-check-trace.json`；
4. 独立测试神谕：`python -m acps_oracle.cli verify-ledger evidence/demo/audit-ledger.jsonl --out evidence/demo/oracle-verify-ledger.json`；
5. `echo OK: ...`。任意一步失败即非 0 退出。

独立测试神谕进程的 `PYTHONPATH` 单独覆盖为 testtools 自己的 `src`，不继承生产路径；
两边只通过导出的 JSON 用例与 JSONL 账本交互。

## 证据（`evidence/`）

全部由实际命令产生并提交；重跑 `scripts/verify.sh` 会覆盖重建 demo 五文件与两份独立测试神谕
结果（账本 `ts` 由网关 `clock` 固定为 `2026-12-26T12:00:00Z`；A2A `messageId` 仍为
`uuid4`，随运行变化；计数/决定/核验结论稳定）：

- `demo/report.json`、`demo/audit-ledger.jsonl`、`demo/trace.json`、
  `demo/conformance-cases.json`、`demo/summary.md` — 本次 demo 五件套；
  `engine=stub`，`cases=4 / allowed=2 / denied=2 / masked=1`，`ledger_verify=[true,4,null]`；
- `demo/oracle-check-trace.json` — `{"cases": 4, "passed": 4, "mismatches": []}`（独立测试神谕 4/4 对齐）；
- `demo/oracle-verify-ledger.json` — `{"ok": true, "count": 4, "first_bad_seq": null}`（独立重算 SM3 链通过）；
- `live-smoke.json` — 对真实 `http://localhost:12026` 的本次健康检查：
  `/health/ready` 返回 HTTP 503 → `reachable=false`，记 `error`；未验证真实 LLM run；
- `verify-output.txt` — `scripts/verify.sh` 的完整输出（`36 passed`、demo 计数、独立测试神谕 PASS、`OK`）。

## 边界（引用结论时必须一并说明）

- **合成数据**：全部数据为合成数据（含合成手机号 `13800138000`，仅用于演示脱敏），不含真实用户信息。
- **stub**：上游为进程内 `StubDeerFlow`（`engine=stub`），不调用真实 LLM，也不访问外部网络。
- **非生产、非合规认证**：v0.1 为演示级参考实现，不是生产系统，不构成合规认证结论。
- **正文内嵌 PII 不检测**：检测只针对结构化字段的整值匹配；正文子串里的手机号等不会被脱敏。
- **未验证真实 LLM run**：`live-smoke` 仅做 `/health/ready` 健康检查
  （`engine=live-health-only`），不代表真实 LLM 研究可用；本次真实入口返回 HTTP 503，如实记为不可达。
- **绕过侧车适配层直连 `localhost:12026` 不在本门禁内**：门禁只覆盖经本侧车调用
  ACPs 合规网关的路径；直接访问 DeerFlow 上游不经过能力登记、同意/分级检查、脱敏或审计。
- `conformance-cases.json` 为独立测试神谕复核保留合成请求快照（含原始合成手机号），
  其余证据文件不含原始手机号。
- 本地哈希链校验是本地重算：被改记录可被发现，但无法独自发现整链重写或尾部截断。
- 独立测试神谕是有界模型 + 抽样性质测试，不是无限域证明；它不 import 生产核心，
  两边可能各自漂移，`check-trace` 正是用来暴露漂移的。

## 测试

`.venv/bin/python -m pytest -q -o addopts=` → **36 passed**：

- `tests/test_registration.py`（ticket 01）— 能力登记/发现、AIC 常量、stub 与 `HttpDeerFlow.health`；
- `tests/test_research_flow.py`（ticket 02）— 研究/检索经网关的同意、分级、脱敏、拒绝、字段白名单与审计链；
- `tests/test_demo.py`（ticket 03）— demo 五文件与稳定计数、复跑覆盖重建、账本核验、原始手机号不泄漏
  （conformance 快照除外）、conformance 用例字段、live-smoke 的不可达/本地 HTTP 200/503、
  非 http(s) base-url 处理与参数错误退出码。

外部真实服务（`localhost:12026`）不进 pytest 默认依赖；`live-smoke` 的本地 HTTP 用例用
`http.server` 起临时服务，不访问外网。

## 许可与上游

本仓库原创代码以 **Apache License 2.0** 发布（见 `LICENSE`、`NOTICE`、`CHANGELOG.md`）。
本仓库是研究原型，不包含上游源码；涉及的上游项目及其许可证（仅作事实说明）：
DeerFlow（MIT）、ChatDev（Apache-2.0）、PilotDeck（AGPL-3.0-only）。若复用上游代码/素材，请遵守其相应许可证。

安全披露：见 `SECURITY.md`（使用 GitHub 私密漏洞报告）；贡献指南：`CONTRIBUTING.md`。
