#!/usr/bin/env bash
# 本地一键启动脚本

set -e

cd "$(dirname "$0")/.."  # 跳到仓库根

# 优先使用现有 venv
if [ -x "venv/bin/python" ]; then
    PY="venv/bin/python"
    PIP="venv/bin/pip"
else
    PY="python3"
    PIP="pip3"
fi

# 安装/更新依赖
"$PIP" install -q -r arb_dashboard/requirements.txt

# 加载环境变量
if [ -f arb_dashboard/.env ]; then
    set -a
    # shellcheck disable=SC1091
    . arb_dashboard/.env
    set +a
fi

PORT="${DASHBOARD_PORT:-8501}"
HOST="${DASHBOARD_HOST:-0.0.0.0}"

echo "🚀 启动 arb_dashboard，监听 ${HOST}:${PORT}"
"$PY" -m streamlit run arb_dashboard/ui/app.py \
    --server.address="${HOST}" \
    --server.port="${PORT}" \
    --server.headless=true \
    --browser.gatherUsageStats=false
