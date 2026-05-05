<div align="center">

# arb-dashboard

**13 家主流永续 DEX 一站式套利监控面板**

跨所价差套利 + Funding 资金费率套利 + 5 分钟一键自托管

[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED.svg?logo=docker)](https://github.com/zhibolu2-ui/arb-dashboard/pkgs/container/arb-dashboard)
[![GHCR](https://img.shields.io/badge/GHCR-multi--arch-181717.svg?logo=github)](https://github.com/zhibolu2-ui/arb-dashboard/pkgs/container/arb-dashboard)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](#贡献)

</div>

---

## 这是什么?

`arb-dashboard` 是一个**完全开源、自托管**的多交易所合约套利监控面板, 全程跑在你**自己的 VPS** 上, **不向任何第三方上报数据**, 不需要交易所 API key (M5 才需要)。

设计参考了 [Astro](https://github.com/astro-btc/Astro) 的部署形态 (一行 curl + Docker + nginx + 自签 HTTPS), 但**核心程序完全开源**, 你随时可以审计每一行代码。

### 当前能干什么 (M3)

| 功能 | 状态 |
|---|---|
| 跨所价差套利信号 (含吃单 fees / spread / 净利 bps) | ✅ |
| Funding 资金费率套利信号 (含 8h/年化 APR / 净 APR) | ✅ |
| 7 个所实时行情 (Backpack / Lighter / Hyperliquid / Aster / Paradex / Extended / Apex) | ✅ |
| HTTPS + Basic Auth + 随机 URL 防扫 | ✅ |
| Streamlit Web 面板 (3 个 Tab) | ✅ |
| Telegram 告警推送 (可选) | ✅ |
| Docker + 一键 curl 部署 | ✅ |

### Roadmap

- **M3.5**: SQLite 历史 + 多所勾选 + 启用真域名 + Let's Encrypt 教程
- **M4**: 替换 Streamlit → FastAPI + Next.js, 强制 2FA (Google Authenticator), 多用户支持
- **M5**: 自动执行引擎 (加密 vault + 13 所下单适配器 + 风控 + Kill Switch)
- 已支持的所计划扩到 13 家: + EdgeX / GRVT / Nado / Decibel / Rise / Ethereal / StandX

---

## 5 分钟自托管 (一行命令)

### 前置要求
| 项 | 要求 |
|---|---|
| **服务器位置** | **境外 VPS** (推荐日本 / 新加坡 / 香港; 美国部分所封 IP, 中国境内大量所不通) |
| **系统** | Ubuntu 22.04 / Debian 11+ |
| **架构** | x86_64 (amd64) 或 aarch64 (arm64) |
| **内存** | 最少 1GB, 推荐 2GB+ |
| **端口** | 22 (SSH) + 8443 (HTTPS, 可改) |

### 一行命令

以 **root** 或 **sudo** 跑:

```bash
curl -L https://raw.githubusercontent.com/zhibolu2-ui/arb-dashboard/main/install.sh | sudo bash -
```

脚本结束时会显示:

```
🌐 访问地址 : https://你的IP:8443/<16位随机后缀>
🔑 用户名   : admin
🔑 密  码   : <自动生成的 24 位强密码>
```

**保存好这三行**, 关掉就找不回来了 (虽然在 `/opt/arb-dashboard/.env` 和 nginx 配置里也能找回)。

打开浏览器 → 输入访问地址 → 浏览器警告 "您的连接不是私密连接" → **高级 → 继续前往** → 输入用户名密码 → 进入面板。

### 自定义参数 (可选)

```bash
# 改端口
HTTPS_PORT=19443 curl -L https://raw.githubusercontent.com/zhibolu2-ui/arb-dashboard/main/install.sh | sudo bash -

# 用域名而不是 IP (要先把域名解析到这台 VPS)
PUBLIC_IP=arb.your-domain.com curl -L https://raw.githubusercontent.com/zhibolu2-ui/arb-dashboard/main/install.sh | sudo bash -

# 装到非默认目录
INSTALL_DIR=/srv/arb curl -L https://raw.githubusercontent.com/zhibolu2-ui/arb-dashboard/main/install.sh | sudo bash -

# 用自己 fork 的镜像
IMAGE=ghcr.io/yourname/arb-dashboard:latest curl -L https://raw.githubusercontent.com/zhibolu2-ui/arb-dashboard/main/install.sh | sudo bash -
```

---

## 升级

```bash
curl -L https://raw.githubusercontent.com/zhibolu2-ui/arb-dashboard/main/update.sh | sudo bash -
```

或手动:
```bash
cd /opt/arb-dashboard
docker compose pull
docker compose up -d
```

升级**不会**改你的 URL 后缀 / 用户名 / 密码 / 证书。

---

## 卸载

```bash
cd /opt/arb-dashboard && docker compose down
docker rmi $(docker images "ghcr.io/zhibolu2-ui/arb-dashboard*" -q) || true
sudo rm -rf /opt/arb-dashboard
sudo rm /etc/nginx/sites-enabled/arb-dashboard /etc/nginx/sites-available/arb-dashboard
sudo rm -rf /etc/nginx/arb-dashboard
sudo systemctl reload nginx
sudo ufw delete allow 8443/tcp
```

---

## 已支持的交易所 (7 / 13)

| 交易所 | 类型 | 价差套利 | Funding 套利 | 备注 |
|---|---|:---:|:---:|---|
| **Backpack** | CEX-style | ✅ | ✅ | 公开 REST, 不用 key |
| **Lighter** | DEX | ✅ | ✅ | zk-rollup, 公开 REST |
| **Hyperliquid** | DEX | ✅ | ✅ | 单一 POST `/info` |
| **Aster** | CEX-style | ✅ | ✅ | Binance 风格 API |
| **Paradex** | DEX | ✅ | ✅ | StarkNet appchain |
| **Extended (x10)** | DEX | ✅ | ✅ | 单一 `/markets` |
| **Apex Pro** | DEX | ✅ | ✅ | 需要并发拉 ticker |
| EdgeX | DEX | 🚧 | 🚧 | API 待研究 |
| GRVT | DEX | 🚧 | 🚧 | API 待研究 |
| Nado | DEX | 🚧 | 🚧 | API 待研究 |
| Decibel | DEX | 🚧 | 🚧 | 可能需要走 SDK |
| Rise | DEX | 🚧 | 🚧 | 可能需要走 SDK |
| Ethereal | DEX | 🚧 | 🚧 | 可能需要走 indexer |
| StandX | DEX | 🚧 | 🚧 | 可能需要走 indexer |

PR 加新所是最受欢迎的贡献! 实现 `arb_dashboard/collectors/<name>.py` 继承 `BaseCollector` 即可。

---

## 面板预览

> 截图待补 (M3 用 Streamlit 三个 Tab: 全局概览 / 跨所价差 / Funding 套利)

---

## 安全说明 (**强烈建议先读**)

详见 [SECURITY.md](SECURITY.md)。摘要:

- ✅ 当前 (M3) **不需要任何 API key**, 只读公开行情, 数据不出你 VPS
- ✅ HTTPS + 16 字节随机 URL 后缀 + Basic Auth 三层防护
- ⚠️ 自签证书浏览器会警告, 想消除请用真域名 + Let's Encrypt
- ⚠️ 推荐加 IP 白名单 (家 + 公司), 详见 SECURITY.md 2.3
- ⚠️ M5 自动交易上线后会涉及 API key, 那时严防的清单完全在 SECURITY.md 4

---

## 高级配置

### 修改阈值

编辑 `/opt/arb-dashboard/.env`:

```
SPREAD_NET_BPS_MIN=5         # 跨所价差套利最小净 bps (默认 5)
FUNDING_APR_DIFF_MIN=20      # Funding 套利最小年化差异 % (默认 20)
POLL_INTERVAL_SEC=10         # UI 自动刷新间隔秒
```

改完重启:
```bash
cd /opt/arb-dashboard && docker compose restart
```

### 启用 Telegram 告警

```bash
# 1. 在 Telegram 找 @BotFather 建一个 bot, 拿到 token
# 2. 把 bot 拉进你的私聊或群, 拿 chat_id
# 3. 写到 .env:
#    TG_BOT_TOKEN=123456:abcdef...
#    TG_CHAT_ID=-1001234567890
# 4. 重启
cd /opt/arb-dashboard && docker compose restart
```

### 看日志

```bash
cd /opt/arb-dashboard && docker compose logs -f
```

---

## 自己开发 / 二次开发

### 本地开发

```bash
git clone https://github.com/zhibolu2-ui/arb-dashboard.git
cd arb-dashboard

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
streamlit run ui/app.py
```

### 加新交易所

1. `cp collectors/backpack.py collectors/<your_name>.py`
2. 改三个方法: `_fetch_markets()`, `_fetch_tickers()`, (可选) `_fetch_funding()`
3. 在 `collectors/registry.py` 的 `_CLASSES` 字典里加一行
4. 在 `.env.example` 的 `ENABLED_EXCHANGES` 加上你的所
5. 提 PR!

### 镜像构建

```bash
docker build -t arb-dashboard:dev .
docker run -p 8501:8501 --env-file .env arb-dashboard:dev
```

GitHub Actions 已配置 (`.github/workflows/docker-publish.yml`):
- push 到 main → 自动构建多架构 (amd64+arm64) 并推到 GHCR
- 打 tag `v1.2.3` → 同时推 `:v1.2.3` 和 `:latest`

---

## FAQ

**Q: 为什么浏览器红警 "您的连接不是私密连接"?**
A: 自签证书的正常现象。要消除请用真域名 + Let's Encrypt (SECURITY.md 2.5)。

**Q: 把 URL / 密码忘了怎么办?**
A: SSH 上去看:
```bash
cat /etc/nginx/sites-available/arb-dashboard | grep location  # URL 后缀
sudo cat /etc/nginx/arb-dashboard/htpasswd                   # 用户名 (密码已 hash 看不到)
```
密码看不到, 重新跑 install.sh 会重新生成 (URL 后缀也会重新生成)。

**Q: 为什么我看到一些**离谱的 14000 bps 价差**?**
A: 大概率是脏数据 / API 抖动 / 那个所暂时下架了某个币。现在已加过滤 (>500 bps + 2 倍以上价差全部丢弃)。如果还看到, 提 issue。

**Q: 中国境内 VPS 能用吗?**
A: **强烈不建议**。Lighter / Backpack / Hyperliquid 等多家所封中国 IP, 装上去也跑不通。优先选**日本 / 新加坡 / 香港**。

**Q: M5 上线后会不会偷我 API key?**
A: 全程开源, 你可以审计 `collectors/` 和 `engine/` 每一行。M5 还会强制做"启动时检查 API 没有提现权限"和"必须绑 IP 白名单", 详见 SECURITY.md 4。

**Q: 看到的 funding 套利信号能直接照抄?**
A: 不能。信号是"满足你设定的阈值"的提示, 真正进场前请自己:
1. 检查这两个所的合约**最小下单数量**和**滑点**
2. 算上转账成本 (gas / 跨链桥)
3. 评估**funding 历史稳定性** (一次性 spike 没意义)
4. 留够保证金, 别裸奔到爆仓

---

## 贡献

PR 大欢迎! 重点方向:

- ⭐ 实现剩下 6 个所 (EdgeX / GRVT / Nado / Decibel / Rise / Ethereal / StandX)
- ⭐ M4 的 FastAPI + Next.js 重写 (替换 Streamlit)
- ⭐ Telegram bot 实现按钮一键平仓 (M5 之后)
- 文档翻译 (English README)
- 单元测试

---

## License

[MIT](LICENSE) © 2026 zhibolu2-ui

---

## Disclaimer

本工具仅供教育和研究目的。使用本工具进行的任何交易行为及由此产生的盈亏完全由你自己负责。
**This tool is for educational and research purposes only. You are solely responsible for any trading actions and resulting profits or losses.**
