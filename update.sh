#!/usr/bin/env bash
# ============================================================
#  arb-dashboard 一键升级脚本
#
#  用法:
#    curl -L https://raw.githubusercontent.com/zhibolu2-ui/arb-dashboard/main/update.sh | sudo bash -
#
#  作用:
#    1. docker pull 最新镜像
#    2. docker compose up -d  (滚动重启)
#
#  保留:
#    .env / nginx 配置 / htpasswd / 证书 (用户名密码 / URL 后缀都不变)
# ============================================================
set -euo pipefail

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
log()  { echo -e "${GREEN}[arb-update]${NC} $*"; }
warn() { echo -e "${YELLOW}[arb-update]${NC} $*"; }
err()  { echo -e "${RED}[arb-update]${NC} $*" >&2; }

INSTALL_DIR="${INSTALL_DIR:-/opt/arb-dashboard}"

if [[ "${EUID}" -ne 0 ]]; then
    err "请用 root 或 sudo 运行此脚本"
    exit 1
fi

if [[ ! -f "${INSTALL_DIR}/docker-compose.yml" ]]; then
    err "未找到 ${INSTALL_DIR}/docker-compose.yml"
    err "看起来你还没装过, 请先跑 install.sh"
    exit 1
fi

cd "${INSTALL_DIR}"

log "拉取最新镜像..."
docker compose pull

log "重启容器..."
docker compose up -d

log "等待健康检查..."
APP_PORT="$(grep -oE '127\.0\.0\.1:[0-9]+' docker-compose.yml | head -1 | cut -d: -f2)"
APP_PORT="${APP_PORT:-8501}"
for i in {1..30}; do
    if curl -fs "http://127.0.0.1:${APP_PORT}/_stcore/health" >/dev/null 2>&1; then
        log "升级完成, 容器健康 ✓"
        exit 0
    fi
    sleep 2
done

warn "升级完成但健康检查未通过, 看日志: docker logs arb-dashboard"
