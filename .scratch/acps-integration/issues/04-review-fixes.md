# 04: 代码评审修复（deerflow 两轴评审）

**What to build:** 处理 `evidence/code-review/deerflow-standards.md` 与 `deerflow-spec.md`。

**Blocked by:** 03

**Status:** done

- [x] 术语：README/cli 正文把禁称「oracle」「适配器」「用途」改为「独立测试神谕」「侧车适配层」「处理目的」
      （命令/路径/文件名中的 oracle 不改；GLOSSARY 的 _Avoid_ 为准）
- [x] A2：spec 复现性表述改为「固定策略时钟；ticket 11 后审计 ts 也由网关 clock 固定；messageId 仍为 uuid4，
      报告/摘要中排除随机字段后语义一致」；engine 文案对齐 live-health-only/stub
- [x] A3：live-smoke/demo 的 note/boundary 不硬编码「模型网关 8080 不可用」，只写「未验证真实 LLM run」；
      同步更新断言该文本的测试
- [x] M2：在 BOUNDARIES/report/summary/README 补「绕过侧车适配层直连 localhost:12026 不在本门禁内」
- [x] A4：拒绝路径测试补 `ledger.verify()` 断言
- [x] A5：公开函数补简洁 docstring（cli/main/upstream 等）
- [x] core ticket 11 合入后（gateway 审计 ts 用 clock）：重跑 demo 与 verify.sh 刷新证据；
      校验 ledger ts == fixed 12:00:00Z（可加测试）
- [x] 全量 pytest 全绿（原 34 + 新增）

## Comments

- 2026-12-26 lead: 已合并；36 passed；ledger ts 固定；oracle 4/4；verify.sh exit 0。
