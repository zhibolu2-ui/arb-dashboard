# 安全说明 (Security Notice)

> 当前版本 (M3) **只读公开行情数据**, 不接入任何交易所私钥 / API key。
> M5 上线自动执行后, 会涉及私钥, 届时本文档会大幅扩充。

---

## 1. 当前安全模型 (M3)

| 项 | 状态 |
|---|---|
| 是否需要交易所 API key | **不需要** (只读公开 ticker/orderbook/funding) |
| 数据是否离开你的机器 | **不离开** (所有计算在你 VPS 本地) |
| 默认网络监听 | nginx 8443 (HTTPS), 容器仅监听 127.0.0.1 |
| 鉴权 | nginx Basic Auth + 16 字节随机 URL 后缀 |
| 加密 | 自签 TLS 证书 (浏览器会警告 "不安全", 是正常现象) |

## 2. 你必须做的最小安全配置

### 2.1 强密码 + 强后缀 (脚本默认已生成, 不要弱化)
- URL 后缀: 16 字节随机 hex (`openssl rand -hex 8`)
- Basic Auth 密码: 24 字节 base64 (`openssl rand -base64 18`)

### 2.2 建议开启 ufw (脚本不会强制开, 避免砸到你已有服务)
```bash
sudo ufw allow 22/tcp                  # 千万先放行 SSH 再开 ufw 否则会把自己锁外面!!
sudo ufw allow 8443/tcp                # arb-dashboard
sudo ufw allow 80/tcp                  # 如果你有别的 http 服务
sudo ufw allow 443/tcp                 # 如果你有别的 https 服务
sudo ufw enable
```

### 2.3 IP 白名单 (强烈推荐)
如果你只在固定的几个 IP 访问 (家 + 公司), 请加 IP 白名单:

```bash
# 编辑 nginx 配置
sudo vim /etc/nginx/sites-available/arb-dashboard

# 在 location /<URL_SUFFIX>/ 块里加:
#     allow 1.2.3.4;          # 你家公网 IP
#     allow 5.6.7.8;          # 你公司公网 IP
#     deny all;

sudo nginx -t && sudo systemctl reload nginx
```

### 2.4 改掉默认端口 (可选, 防扫)
默认 8443 容易被脚本扫到。可以改成奇怪的高位端口, 比如 19443, 28443:

```bash
HTTPS_PORT=19443 curl -L https://raw.githubusercontent.com/zhibolu2-ui/arb-dashboard/main/install.sh | sudo bash -
```

### 2.5 用真域名 + Let's Encrypt (推荐)
自签证书每次浏览器都警告。如果你有域名, 5 分钟可以换成正式证书:

```bash
sudo apt install certbot python3-certbot-nginx
sudo certbot --nginx -d arb.your-domain.com
```

之后浏览器锁头变绿, 不再警告。

---

## 3. M5 之前的免责声明

- **本工具不替你做交易决策**, 只显示行情和套利信号
- 信号 ≠ 利润, 实际成交滑点 / 费用 / 资金费可能让你亏钱
- 各交易所 API 公开数据可能延迟、抖动或错误, 导致**虚假套利信号**
- 任何 "100 bps 以上的价差" 都建议先**人肉双查 K 线**, 大概率是脏数据

---

## 4. M5 (自动执行) 安全承诺 (规划中)

| 设计 | 描述 |
|---|---|
| API key 加密存储 | 每个 key 用 master password 派生 AES key 加密落盘 |
| 强制 IP 白名单 | 启动时检查每个 key 是否绑了本机 IP, 没绑直接拒启 |
| 强制关闭提现 | 启动时调用每个所的 API 验证密钥**没有提现权限**, 有就拒启 |
| Kill Switch | 一个独立的 webhook + URL, 一访问立刻停掉所有持仓 |
| 单笔上限 | 配置文件里写死单笔最大金额, 代码里 hard cap |
| 净值熔断 | 当日累计亏损超过 X% 自动停 |
| Dry-Run 模式 | 默认开启, 只打印订单不真发 |
| 完整审计日志 | 所有订单 + 信号写到本地 SQLite, 可追溯 |
| 自动报警 | 异常 / 大额单 / 风控触发都推 Telegram |

---

## 5. 漏洞汇报

发现漏洞或安全隐患, 请发 issue (打 `security` label) 或者邮件:
**security@YOUR_DOMAIN** (留空待你填)

请**不要在公开 issue 里贴具体的攻击 payload**, 先私下报。
