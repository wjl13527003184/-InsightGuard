#!/usr/bin/env bash
# 项目质量门禁（本地与 CI 通用，需 bash + Python 3.11+ + Node 18+）
#
# 用法：bash scripts/ci.sh
# 前置：MySQL 可连接（pytest 会自动创建 <DB_NAME>_test 测试库，业务库不受影响）
#
# 为什么不用 .github/workflows：仓库托管在 gitee，GitHub Actions 不会执行；
# 这个脚本可被任意 CI（Gitee Go / Jenkins / GitLab）直接调用，本地也能先跑一遍。

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
echo "== 项目根目录：$ROOT"

echo ""
echo "== [1/6] 后端静态检查 (ruff)"
cd "$ROOT/backend"
python -m ruff check .

echo ""
echo "== [2/6] 后端测试 (pytest，运行于独立测试库)"
python -m pytest -q

echo ""
echo "== [3/6] 前端依赖（按 lock 安装）"
cd "$ROOT/frontend"
npm ci --no-audit --no-fund

echo ""
echo "== [4/6] 前端静态检查 (eslint)"
npm run lint

echo ""
echo "== [5/6] 前端类型检查 + 单元测试"
npm run type-check
npm run test

echo ""
echo "== [6/6] 前端构建"
npm run build

echo ""
echo "[OK] 全部检查通过"
