#!/usr/bin/env bash
# ============================================================
#  arb-dashboard 一键自托管安装脚本
#
#  用法:
#    curl -L https://raw.githubusercontent.com/zhibolu2-ui/arb-dashboard/main/install.sh | sudo bash -
#
#  可选环境变量 (在 curl 前面 export 即可生效):
#    IMAGE         默认 ghcr.io/zhibolu2-ui/arb-dashboard:latest
#    HTTPS_PORT    默认 8443
#    INSTALL_DIR   默认 /opt/arb-dashboard
#    PUBLIC_IP     默认自动检测; 想用域名时填域名
#
#  示例 - 使用自定义端口和域名:
#    HTTPS_PORT=9443 PUBLIC_IP=arb.example.com \
#      curl -L https://raw.githubusercontent.com/zhibolu2-ui/arb-dashboard/main/install.sh | sudo bash -
# ============================================================
set -euo pipefail

# ---------- 颜色 ----------
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
log()  { echo -e "${GREEN}[arb-install]${NC} $*"; }
warn() { echo -e "${YELLOW}[arb-install]${NC} $*"; }
err()  { echo -e "${RED}[arb-install]${NC} $*" >&2; }

# ---------- 配置 ----------
IMAGE="${IMAGE:-ghcr.io/zhibolu2-ui/arb-dashboard:latest}"
HTTPS_PORT="${HTTPS_PORT:-8443}"
APP_PORT="${APP_PORT:-8501}"
INSTALL_DIR="${INSTALL_DIR:-/opt/arb-dashboard}"
PUBLIC_IP="${PUBLIC_IP:-}"
NGINX_SITE_NAME="arb-dashboard"
NGINX_CONF_PATH="/etc/nginx/sites-available/${NGINX_SITE_NAME}"
NGINX_LINK_PATH="/etc/nginx/sites-enabled/${NGINX_SITE_NAME}"

# ---------- 0. 预检查 ----------
if [[ "${EUID}" -ne 0 ]]; then
    err "请用 root 或 sudo 运行此脚本"
    exit 1
fi

ARCH="$(uname -m)"
case "$ARCH" in
    x86_64|amd64|aarch64|arm64) log "架构: $ARCH ✓";;
    *) err "不支持的架构: $ARCH (仅支持 amd64 / arm64)"; exit 1;;
esac

if [[ ! -f /etc/os-release ]]; then
    err "无法识别操作系统"; exit 1
fi
. /etc/os-release
if [[ "$ID" != "ubuntu" && "$ID" != "debian" ]]; then
    warn "建议使用 Ubuntu / Debian; 你当前是 $ID, 脚本可能需要小调整"
fi

# ---------- 1. 装系统包 ----------
log "更新系统包索引..."
export DEBIAN_FRONTEND=noninteractive

# 探测 archive.ubuntu.com 是否可达; 不可达自动换 jaist 镜像
if [[ "$ID" == "ubuntu" ]] && ! curl -sf --max-time 6 http://archive.ubuntu.com >/dev/null 2>&1; then
    warn "archive.ubuntu.com 不可达, 自动切换到 ftp.jaist.ac.jp 日本镜像源"
    cp /etc/apt/sources.list "/etc/apt/sources.list.bak.$(date +%s)" 2>/dev/null || true
    sed -i 's|archive.ubuntu.com|ftp.jaist.ac.jp/pub/Linux|g; s|security.ubuntu.com|ftp.jaist.ac.jp/pub/Linux|g' /etc/apt/sources.list || true
fi

apt-get update -y
apt-get install -y curl ca-certificates nginx ufw apache2-utils openssl jq

# ---------- 2. 装 Docker ----------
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

# ---------- 3. 公网 IP / 域名 ----------
if [[ -z "$PUBLIC_IP" ]]; then
    PUBLIC_IP=$(curl -sf --max-time 5 https://api.ipify.org || true)
    [[ -z "$PUBLIC_IP" ]] && PUBLIC_IP=$(curl -sf --max-time 5 ifconfig.me || true)
fi
if [[ -z "$PUBLIC_IP" ]]; then
    warn "无法自动获取公网 IP, 请手动输入:"
    read -rp "VPS 公网 IP 或域名: " PUBLIC_IP </dev/tty
fi
log "公网入口: ${PUBLIC_IP}"

# ---------- 4. 生成随机 URL 后缀 + Basic Auth 密码 ----------
URL_SUFFIX="$(openssl rand -hex 8)"
BASIC_USER="admin"
BASIC_PASS="$(openssl rand -base64 18 | tr -d '=+/' )"

# ---------- 5. 准备目录 + .env ----------
mkdir -p "${INSTALL_DIR}"
cd "${INSTALL_DIR}"

ENV_FILE="${INSTALL_DIR}/.env"
if [[ ! -f "$ENV_FILE" ]]; then
    log "生成 ${ENV_FILE}..."
    cat > "$ENV_FILE" <<EOF
# 生成时间: $(date)
DASHBOARD_HOST=0.0.0.0
DASHBOARD_PORT=${APP_PORT}
ENABLED_EXCHANGES=backpack,lighter,hyperliquid,aster,paradex,extended,apex
SPREAD_NET_BPS_MIN=5
FUNDING_APR_DIFF_MIN=20
POLL_INTERVAL_SEC=10

# Telegram 告警 (可选, 留空关闭)
TG_BOT_TOKEN=
TG_CHAT_ID=
EOF
else
    log ".env 已存在, 沿用旧配置"
fi
chmod 600 "$ENV_FILE"

# ---------- 6. 生成 docker-compose.yml ----------
log "生成 docker-compose.yml..."
cat > "${INSTALL_DIR}/docker-compose.yml" <<EOF
# arb-dashboard 自动生成 - 由 install.sh 维护
services:
  arb-dashboard:
    image: ${IMAGE}
    container_name: arb-dashboard
    restart: always
    pull_policy: always
    ports:
      - "127.0.0.1:${APP_PORT}:${APP_PORT}"
    env_file:
      - ${ENV_FILE}
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://127.0.0.1:${APP_PORT}/_stcore/health"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 30s
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "5"
EOF

# ---------- 7. 自签 HTTPS 证书 ----------
NGINX_CONF_DIR="/etc/nginx/${NGINX_SITE_NAME}"
mkdir -p "$NGINX_CONF_DIR"
if [[ ! -f "${NGINX_CONF_DIR}/cert.pem" ]]; then
    log "生成自签 HTTPS 证书 (5 年有效期)..."
    openssl req -x509 -nodes -newkey rsa:2048 \
        -keyout "${NGINX_CONF_DIR}/key.pem" \
        -out    "${NGINX_CONF_DIR}/cert.pem" \
        -days 1825 \
        -subj "/C=US/ST=CA/L=SF/O=arb-dashboard/CN=${PUBLIC_IP}" \
        >/dev/null 2>&1
else
    log "HTTPS 证书已存在, 沿用"
fi

# Basic Auth htpasswd
htpasswd -bc "${NGINX_CONF_DIR}/htpasswd" "$BASIC_USER" "$BASIC_PASS"
chmod 644 "${NGINX_CONF_DIR}/htpasswd"

# ---------- 8. 写 nginx 配置 ----------
log "写 nginx 配置 ${NGINX_CONF_PATH} ..."
cat > "$NGINX_CONF_PATH" <<EOF
# arb-dashboard 反代 (HTTPS + Basic Auth + 随机 URL 前缀)
server {
    listen ${HTTPS_PORT} ssl;
    listen [::]:${HTTPS_PORT} ssl;
    http2 on;

    server_name ${PUBLIC_IP};

    ssl_certificate     ${NGINX_CONF_DIR}/cert.pem;
    ssl_certificate_key ${NGINX_CONF_DIR}/key.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers HIGH:!aNULL:!MD5;
    ssl_session_cache shared:SSL:10m;

    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Frame-Options "SAMEORIGIN" always;
    add_header X-Content-Type-Options "nosniff" always;

    client_max_body_size 16m;

    location = / {
        return 404;
    }

    location /${URL_SUFFIX}/ {
        auth_basic "arb-dashboard";
        auth_basic_user_file ${NGINX_CONF_DIR}/htpasswd;

        proxy_pass http://127.0.0.1:${APP_PORT}/;
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 86400;
    }

    location / {
        return 404;
    }
}
EOF

# 默认 default 站点禁用
[[ -L /etc/nginx/sites-enabled/default ]] && rm -f /etc/nginx/sites-enabled/default
ln -sf "$NGINX_CONF_PATH" "$NGINX_LINK_PATH"

nginx -t
systemctl restart nginx
systemctl enable nginx

# ---------- 9. ufw 防火墙 (仅追加, 不 reset) ----------
log "配置 ufw (仅追加, 不动你已有规则)..."
ufw allow 22/tcp comment 'SSH' >/dev/null 2>&1 || true
ufw allow ${HTTPS_PORT}/tcp comment 'arb-dashboard HTTPS' >/dev/null 2>&1 || true
if ! ufw status | grep -q "Status: active"; then
    warn "ufw 当前未启用 (你已有的服务端口不会被影响)"
    warn "如需启用: sudo ufw enable  (会启用 deny incoming, 请确认其它服务都 allow)"
fi

# ---------- 10. 拉镜像 + 启动 ----------
log "拉取镜像 ${IMAGE} ..."
docker pull "${IMAGE}"

log "启动 arb-dashboard 容器..."
cd "${INSTALL_DIR}"
docker compose down 2>/dev/null || true
docker compose up -d

log "等待容器健康..."
healthy=false
for i in {1..30}; do
    if curl -fs http://127.0.0.1:${APP_PORT}/_stcore/health >/dev/null 2>&1; then
        log "容器健康 ✓"
        healthy=true
        break
    fi
    sleep 2
done
if [[ "$healthy" != "true" ]]; then
    warn "容器健康检查未通过, 看日志: docker logs arb-dashboard"
fi

# ---------- 11. 输出结果 ----------
ACCESS_URL="https://${PUBLIC_IP}:${HTTPS_PORT}/${URL_SUFFIX}"

cat <<EOF

${GREEN}╔══════════════════════════════════════════════════════════════════╗${NC}
${GREEN}║                    🎉 部署完成 🎉                                  ║${NC}
${GREEN}╚══════════════════════════════════════════════════════════════════╝${NC}

  🌐 访问地址 : ${GREEN}${ACCESS_URL}${NC}
  🔑 用户名   : ${YELLOW}${BASIC_USER}${NC}
  🔑 密  码   : ${YELLOW}${BASIC_PASS}${NC}

  浏览器首次访问会提示 "您的连接不是私密连接" (自签证书正常现象),
  点击 "高级" → "继续前往" 即可。

  📁 配置文件 : ${INSTALL_DIR}/.env  (chmod 600)
  📁 compose  : ${INSTALL_DIR}/docker-compose.yml
  📁 nginx    : ${NGINX_CONF_PATH}
  📁 证书     : ${NGINX_CONF_DIR}/

  常用运维:
    cd ${INSTALL_DIR}
    docker compose logs -f          # 看日志
    docker compose restart          # 重启
    docker compose pull && docker compose up -d   # 升级
    systemctl reload nginx          # 重载 nginx

  升级 (推荐):
    curl -L https://raw.githubusercontent.com/zhibolu2-ui/arb-dashboard/main/update.sh | sudo bash -

  ⚠ 请妥善保存上面的 用户名 / 密码 / URL 后缀 !!! (不会再显示)
EOF
