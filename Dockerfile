# arb-dashboard 镜像
# 参照 Astro 的 single-container 形态; 使用 streamlit 作为 UI
#
# 构建时假设 build context = arb_dashboard/ 本目录:
#   docker build -t arb-dashboard:latest -f arb_dashboard/Dockerfile arb_dashboard
# 或 (从 arb_dashboard 目录内):
#   docker build -t arb-dashboard:latest .

FROM python:3.12-slim

LABEL org.opencontainers.image.source="https://github.com/zhibolu2-ui/arb-dashboard"
LABEL org.opencontainers.image.description="多交易所合约价差 + funding 套利监控面板 (开源)"
LABEL org.opencontainers.image.licenses="MIT"

# 系统依赖 (matplotlib + healthcheck 用 curl)
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl \
        ca-certificates \
        tini \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 先装依赖 (利用层缓存)
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# 复制项目代码 (build context 是 arb_dashboard 本身)
COPY . /app/arb_dashboard

# 默认环境变量
ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    DASHBOARD_PORT=8501 \
    DASHBOARD_HOST=0.0.0.0 \
    ENABLED_EXCHANGES=backpack,lighter,hyperliquid,aster,paradex,extended,apex \
    SPREAD_NET_BPS_MIN=5 \
    FUNDING_APR_DIFF_MIN=20

EXPOSE 8501

ENTRYPOINT ["/usr/bin/tini", "--"]

CMD ["sh", "-c", "python -m streamlit run /app/arb_dashboard/ui/app.py \
    --server.address=${DASHBOARD_HOST} \
    --server.port=${DASHBOARD_PORT} \
    --server.headless=true \
    --browser.gatherUsageStats=false"]
