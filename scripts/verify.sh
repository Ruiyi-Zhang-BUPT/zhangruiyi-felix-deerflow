#!/usr/bin/env bash
# 一键复核：全量 pytest → 可复跑 demo → 独立 oracle check-trace / verify-ledger。
# 任意一步失败立即退出（set -e）；ROOT 由脚本自身位置解析，支持从任意目录绝对路径调用。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON="$ROOT/.venv/bin/python"
ORACLE_ROOT="${ACPS_ORACLE_ROOT:-$ROOT/../zhangruiyi-felix-testtools}"
if [ ! -x "$ORACLE_ROOT/.venv/bin/python" ]; then
  # git worktree 里 ROOT/.. 不是主检出目录：经 git-common-dir 定位主检出旁的 testtools。
  COMMON_DIR="$(git -C "$ROOT" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
  if [ -n "$COMMON_DIR" ]; then
    ORACLE_ROOT="$(dirname "$COMMON_DIR")/../zhangruiyi-felix-testtools"
  fi
fi
if [ ! -x "$ORACLE_ROOT/.venv/bin/python" ]; then
  echo "verify: oracle not found at $ORACLE_ROOT (need sibling zhangruiyi-felix-testtools/.venv; or set ACPS_ORACLE_ROOT)" >&2
  exit 1
fi
ORACLE_PYTHON="$ORACLE_ROOT/.venv/bin/python"
ORACLE_SRC="$ORACLE_ROOT/src"

# 本包未安装为 editable：显式把仓库 src 放进 PYTHONPATH。
# 独立 oracle 的两次调用各自覆盖 PYTHONPATH，只指向 testtools 自己的 src，
# 绝不继承生产路径（oracle 与生产核心只通过导出的 JSON/JSONL 交互）。
export PYTHONPATH="$ROOT/src"

# -o addopts= 抵消 pyproject.toml 自带的 -q（否则 -qq 会吞掉 "N passed" 总结行）。
"$PYTHON" -m pytest -q -o addopts=
"$PYTHON" -m deerflow_acps.cli demo --out evidence/demo

PYTHONPATH="$ORACLE_SRC" "$ORACLE_PYTHON" -m acps_oracle.cli check-trace \
  evidence/demo/conformance-cases.json --out evidence/demo/oracle-check-trace.json
PYTHONPATH="$ORACLE_SRC" "$ORACLE_PYTHON" -m acps_oracle.cli verify-ledger \
  evidence/demo/audit-ledger.jsonl --out evidence/demo/oracle-verify-ledger.json

echo "OK: pytest + demo + oracle check-trace + oracle verify-ledger"
