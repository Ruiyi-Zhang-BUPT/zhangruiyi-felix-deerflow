# zhangruiyi-felix-deerflow 立项书

- 立项日期：2026-12-26（Asia/Shanghai）
- 项目名：`zhangruiyi-felix-deerflow`
- 上游基线：`deerflow-enterprise` 的 DeerFlow v2.2.0 本地部署（Helm release `deerflow`，namespace `deer-flow`，
  管理入口 `http://localhost:12026`）；源码只读参考 `deerflow-enterprise/source/deer-flow-v2.2.0`
- 计划类型：本地重构（旁路适配层），不 fork 上游、不改上游业务内核
- 工程方法：mattpocock/skills（setup → grill-with-docs → to-spec → to-tickets → implement-spec/TDD → code-review）

## 1. 为什么做

DeerFlow 提供深度研究智能体的编排与运行时，但它的对外能力还缺少一套可被审计的个人数据安全门禁：
操作者的研究请求里可能带有手机号等用户个人数据，直接送入智能体会带来超范围处理与不可追溯的问题。
393 号文公开二手解读提出的「权限最小化、数据应隐尽隐、操作留痕、可溯源」需要落到每次交互上。
本项目把 DeerFlow 的研究交互接到 **ACPs 合规网关** 后面：先登记能力、再按目的/同意/级别做策略决定、
默认脱敏后转发、全过程写哈希链审计。

## 2. 目标（v0.1）

1. 把 DeerFlow 的研究入口登记为 ACPs-R 能力：
   - A2A 技能 `deerflow.research`（研究智能体 DeerFlow Research Agent）；
   - MCP 工具 `deerflow.source_search`（来源检索，返回确定性来源摘要）。
2. 适配层 `deerflow_acps` 使用共享核心 `acps-refactored` 的 `ACPsGateway`，不自行放行数据。
3. 正向（有同意）路径：`contact_phone`（合成）默认脱敏为 `138****8000` 后才进入上游；
   负向（无同意/未登记 actor）路径拒绝且不调用上游，同样写审计。
4. 产出可复跑 demo 证据（报告、审计账本、conformance cases）并可用独立 oracle 交叉复核。
5. 提供 live smoke：核验 DeerFlow 管理入口 `/health/ready`；无模型网关时明示只到健康检查。

## 3. 能力与数据契约

| 能力 id | 绑定 | 用途 | 最高级别 | 原值 | 输入字段 |
|---|---|---|---|---|---|
| `deerflow.research` | A2A | `research` | `sensitive_personal` | 否（默认 MASK） | 未固定（消息 `parts[].data` 含 `topic`、可选 `contact_phone`） |
| `deerflow.source_search` | MCP | `research` | `internal` | 否 | `query`, `limit` |

- 研究智能体 AIC：`1.2.156.3088.1.1.34C2.478BDF.3GF546.0JU4`（ACPs 规范黄金 AIC，用于演示；
  生产 AIC 由 ARSP 分配，本项目不声称已注册）。
- 操作者 AIC：`1.2.156.3088.1.1.34C2.478BDF.3GF600.1BZJ`（demo）。
- 同意：`ConsentGrant` 绑定 grantee（操作者）、capability_ids、purpose=`research`、data_classes、
  allow_raw=false、有效期与撤销状态。缺省无同意即拒。

## 4. 不在范围

- 不修改 DeerFlow 上游源码、不重建镜像、不改 Helm release、不改运行中 Deployment。
- 不调用真实 LLM 做验收：模型网关 `127.0.0.1:8080` 当前不可用（见基线审计报告），确定性路径用
  `StubDeerFlow` 并在证据中标明 `engine=stub`。
- 不实现 CAI/mTLS、真实 wire HTTP 服务、持久化注册中心（由共享核心 v0.1 边界声明）。
- 不将「测试通过」表述为通过 393 号文合规测评。

## 5. 安全控制（来自程序级 C 表，局部已实现）

- 默认拒绝：无登记能力 / 非 ACTIVE actor / 无有效同意 → 拒。
- 应隐尽隐：检测到手机号等敏感字段 → `MASK` 义务；上游收到掩码值，审计不含原值。
- 操作留痕：允许与拒绝都写 `interaction.decision` 到 SM3 哈希链，可按 trace_id 查询。
- 数据分级：使用 `DataClass` 四级；映射见 `docs/adr/0002-capability-purpose-and-data-classes.md`。

## 6. 验收标准

- AC-DF-1：`pytest` 全绿；至少覆盖登记/发现、正向脱敏、无同意拒绝、未登记 actor 拒绝、审计链核验。
- AC-DF-2：`python -m deerflow_acps.cli demo --out evidence/demo` 产出 report.json、audit-ledger.jsonl、
  conformance-cases.json 与 summary.md，且 ledger `verify` 通过。
- AC-DF-3：`zhangruiyi-felix-testtools` 的 `check-trace` 对本案 conformance cases 通过、`verify-ledger`
  对本案账本通过（由 `scripts/verify.sh` 联跑）。
- AC-DF-4：live smoke 记录 DeerFlow `/health/ready` 实测结果，写清「未验证真实 LLM run」。
- AC-DF-5：代码评审两轴（Standards / Spec）有报告，fix 后复审通过。

## 7. 团队与任务

- lead（主控）：总纲、集成、验收与最终交付。
- deerflow 实现子智能体：按 `.scratch/acps-integration/issues/` 的 tracer-bullet tickets 在独立 worktree 实现。
- 评审子智能体：在集成分支相对固定点做 Standards / Spec 两轴评审。
- 任务树：程序 Timeline 树 `tree-cad038b4b14e3e38` 的 `deerflow` 组（`df-setup`…`df-verify`）。
