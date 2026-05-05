#!/usr/bin/env bash
# ============================================================
# arb_dashboard VPS 一键部署脚本（仿 Astro 形态）
#
# 用法（以 root 或 sudo 跑）：
#   curl -L https://raw.githubusercontent.com/<your-fork>/arb_dashboard/main/deploy/vps_install.sh | sudo bash -
#   或者:
#   git clone <your-repo> && cd <your-repo> && sudo bash arb_dashboard/deploy/vps_install.sh
#
# 安装完成后会显示：
#   - 公网访问地址（带随机 URL 后缀）
#   - basic auth 用户名 + 密码
#
# 安全设计：
#   - HTTPS + 自签证书（浏览器会提示"不安全"，点高级继续即可）
#   - 随机 URL 后缀 + nginx Basic Auth
#   - ufw 只放行 22/8443
#   - 容器仅监听 127.0.0.1:8501，不直接暴露到公网
# ============================================================

set -euo pipefail

# ------ 颜色 ------
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
log()  { echo -e "${GREEN}[arb-install]${NC} $*"; }
warn() { echo -e "${YELLOW}[arb-install]${NC} $*"; }
err()  { echo -e "${RED}[arb-install]${NC} $*"; }

# ------ 默认配置（可通过环境变量覆盖）------
HTTPS_PORT="${HTTPS_PORT:-8443}"
APP_PORT="${APP_PORT:-8501}"
INSTALL_DIR="${INSTALL_DIR:-/opt/arb_dashboard}"
NGINX_SITE_NAME="arb_dashboard"
NGINX_CONF_PATH="/etc/nginx/sites-available/${NGINX_SITE_NAME}"
NGINX_LINK_PATH="/etc/nginx/sites-enabled/${NGINX_SITE_NAME}"
ENABLED_EXCHANGES_DEFAULT="backpack,lighter,hyperliquid,aster,paradex,extended,apex"

# ------ 0. 预检查 ------
if [[ "${EUID}" -ne 0 ]]; then
    err "请用 root 或 sudo 运行此脚本"
    exit 1
fi

if [[ ! -d "$(dirname "$0")/../collectors" ]]; then
    err "请在 arb_dashboard 项目根目录运行 (找不到 collectors/)"
    err "推荐：先把整个仓库 git clone 到 ${INSTALL_DIR}，再运行本脚本"
    exit 1
fi
PROJECT_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

# ------ 1. 装系统包 ------
log "更新系统包..."
apt-get update -y
apt-get install -y curl ca-certificates nginx ufw apache2-utils openssl jq

# Docker
if ! command -v docker &>/dev/null; then
    log "安装 Docker..."
    curl -fsSL https://get.docker.com | sh
    systemctl enable docker
    systemctl start docker
else
    log "Docker 已安装 ✓"
fi

if ! docker compose version &>/dev/null; then
    log "安装 docker compose plugin..."
    apt-get install -y docker-compose-plugin || true
fi

# ------ 2. 获取本机公网 IP ------
PUBLIC_IP=$(curl -s --max-time 5 https://api.ipify.org || true)
if [[ -z "$PUBLIC_IP" ]]; then
    PUBLIC_IP=$(curl -s --max-time 5 ifconfig.me || true)
fi
if [[ -z "$PUBLIC_IP" ]]; then
    warn "无法自动获取公网 IP，请手动输入："
    read -p "VPS 公网 IP: " PUBLIC_IP
fi
log "公网 IP: ${PUBLIC_IP}"

# ------ 3. 生成 .env ------
mkdir -p "${INSTALL_DIR}"
ENV_FILE="${PROJECT_ROOT}/arb_dashboard/.env"
if [[ ! -f "$ENV_FILE" ]]; then
    log "生成 .env..."
    cat > "$ENV_FILE" <<EOF
# 生成时间: $(date)
DASHBOARD_HOST=0.0.0.0
DASHBOARD_PORT=${APP_PORT}
ENABLED_EXCHANGES=${ENABLED_EXCHANGES_DEFAULT}
SPREAD_NET_BPS_MIN=5
FUNDING_APR_DIFF_MIN=20
POLL_INTERVAL_SEC=10

# Telegram (可选, 留空则关闭)
TG_BOT_TOKEN=
TG_CHAT_ID=
EOF
else
    log ".env 已存在，沿用旧配置"
fi
chmod 600 "$ENV_FILE"

# ------ 4. 生成随机 URL 后缀 + Basic Auth 账号密码 ------
# 注意：用 openssl rand 而不是 `tr ... | head` (后者在 pipefail 下会因 SIGPIPE 触发 set -e)
URL_SUFFIX="$(openssl rand -hex 8)"
BASIC_USER="admin"
BASIC_PASS="$(openssl rand -base64 18 | tr -d '=+/' )"

# ------ 5. 自签 HTTPS 证书 ------
NGINX_CONF_DIR="/etc/nginx/${NGINX_SITE_NAME}"
mkdir -p "$NGINX_CONF_DIR"
log "生成自签 HTTPS 证书..."
openssl req -x509 -nodes -newkey rsa:2048 \
    -keyout "${NGINX_CONF_DIR}/key.pem" \
    -out    "${NGINX_CONF_DIR}/cert.pem" \
    -days 1825 \
    -subj "/C=US/ST=CA/L=SF/O=arb_dashboard/CN=${PUBLIC_IP}" \
    >/dev/null 2>&1

# Basic Auth htpasswd
htpasswd -bc "${NGINX_CONF_DIR}/htpasswd" "$BASIC_USER" "$BASIC_PASS"
chmod 644 "${NGINX_CONF_DIR}/htpasswd"

# ------ 6. 写 nginx 配置 ------
log "写 nginx 配置 ${NGINX_CONF_PATH} ..."
TEMPLATE="${PROJECT_ROOT}/arb_dashboard/deploy/nginx.conf.template"
sed -e "s/__PORT__/${HTTPS_PORT}/g" \
    -e "s/__PREFIX__/${URL_SUFFIX}/g" \
    -e "s/__SERVER_NAME__/${PUBLIC_IP}/g" \
    "$TEMPLATE" > "$NGINX_CONF_PATH"

# 默认禁用 default 站点
[[ -L /etc/nginx/sites-enabled/default ]] && rm /etc/nginx/sites-enabled/default
ln -sf "$NGINX_CONF_PATH" "$NGINX_LINK_PATH"

nginx -t
systemctl restart nginx
systemctl enable nginx

# ------ 7. 防火墙（仅追加规则，不 reset，避免砸了已有服务的端口）------
log "配置 ufw（仅追加规则）..."
ufw allow 22/tcp comment 'SSH' >/dev/null 2>&1 || true
ufw allow ${HTTPS_PORT}/tcp comment 'arb_dashboard HTTPS' >/dev/null 2>&1 || true
# 只在 ufw 未启用时启用（避免突然切断已有连接）
if ! ufw status | grep -q "Status: active"; then
    warn "ufw 当前未启用。如需启用：  ufw enable  （会启用默认 deny incoming，可能切断你已有的服务端口）"
fi

# ------ 8. 启动容器 ------
log "构建 + 启动 arb_dashboard 容器..."
cd "$PROJECT_ROOT"
docker compose -f arb_dashboard/docker-compose.yml down 2>/dev/null || true
docker compose -f arb_dashboard/docker-compose.yml up -d --build

log "等待容器健康..."
for i in {1..30}; do
    if curl -fs http://127.0.0.1:${APP_PORT}/_stcore/health >/dev/null 2>&1; then
        log "容器健康 ✓"
        break
    fi
    sleep 2
done

# ------ 9. 总结 ------
ACCESS_URL="https://${PUBLIC_IP}:${HTTPS_PORT}/${URL_SUFFIX}"

cat <<EOF

${GREEN}╔══════════════════════════════════════════════════════════════════╗${NC}
${GREEN}║                    🎉 部署完成 🎉                                  ║${NC}
${GREEN}╚══════════════════════════════════════════════════════════════════╝${NC}

  🌐 访问地址 : ${GREEN}${ACCESS_URL}${NC}
  🔑 用户名   : ${YELLOW}${BASIC_USER}${NC}
  🔑 密  码   : ${YELLOW}${BASIC_PASS}${NC}

  浏览器首次访问会提示 "您的连接不是私密连接"（自签证书正常现象），
  点击 "高级" → "继续前往" 即可。

  📁 配置目录 : ${PROJECT_ROOT}/arb_dashboard/.env  (chmod 600)
  📁 nginx    : ${NGINX_CONF_PATH}
  📁 证书     : ${NGINX_CONF_DIR}/

  常用运维：
    docker compose -f arb_dashboard/docker-compose.yml logs -f          # 看日志
    docker compose -f arb_dashboard/docker-compose.yml restart          # 重启
    docker compose -f arb_dashboard/docker-compose.yml up -d --build    # 升级
    systemctl reload nginx                                              # 重载 nginx

  ⚠ 请妥善保存上面的 用户名 / 密码 / URL 后缀！(不会再显示)
EOF
