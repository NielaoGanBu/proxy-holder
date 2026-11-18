# proxy-holder（SubHub 订阅中心）

把多个机场订阅和自建节点聚合成**一条订阅链接**，同时定时检测节点连通性、离线时发邮件提醒；每个用户都可以在网页上在线编辑自己的分流规则，客户端（FlClash / Clash Verge / Mihomo Party 等 mihomo 内核客户端）导入订阅后会自动下载规则，不用在每台设备上单独配置覆写。

## 功能

- **节点聚合**：支持机场订阅链接（Clash YAML / Base64 / 分享链接列表），以及手动粘贴的分享链接（`ss` `vmess` `vless`(含 Reality) `trojan` `hysteria2` `hysteria` `tuic` `anytls` `socks5`）或 Clash 格式 `proxies:`。
- **真实协议测速**：后台用 mihomo 内核对每个节点做真实的代理连通测试（不只是端口探测），显示在线状态、延迟和最近 30 次走势。
- **离线邮件提醒**：连续 N 次失败判定离线并发邮件，恢复时可选再发一封；整轮全失败时视为服务器自身网络问题，不计入。
- **多用户**：每个用户有自己的账号、分流规则和订阅链接；节点由管理员统一维护。
- **在线覆写规则**：类似 FlClash / Clash Verge 的覆写，支持 `prepend-rules` / `append-rules` / `rules` / `rule-providers`（含 `inline`）/ `append-proxy-groups` / `keep-proxy-groups` 等，保存前可检查并预览最终配置。
- **链式代理**：节点来源可勾选「经前置中转连接」（生成 `dialer-proxy`），适合住宅 IP / 落地节点；可勾选「专用节点」使其不参与自动选择。
- **节点管理**：重命名（按原名记忆，机场刷新后保留）、拖动自定义顺序、按正则排除机场里的信息类假节点。

## 架构

```
客户端 ──https──> nginx :443 ──> SubHub (FastAPI, 127.0.0.1:8100) ──> SQLite
                                     │
                                     └── 控制 API ──> mihomo (127.0.0.1:9097，只用于测速)
```

- `app/main.py` 网页与 API；`app/engine.py` 订阅拉取、测速循环与告警；`app/subgen.py` 订阅生成与覆写合并；`app/links.py` 分享链接解析；`app/mailer.py` SMTP。
- 前端是无构建步骤的原生 JS（`app/static/`）：`/` 是展示首页，控制台在 `/app`；首页的滚动动效用随仓库提供的 GSAP（`app/static/vendor/`），不依赖外部 CDN。

## 部署（Debian / Ubuntu）

以下示例假设域名为 `sub.example.com`，已解析到服务器，且 80/443 端口可用。

```bash
# 1. 依赖
apt-get install -y python3-venv nginx certbot sqlite3

# 2. mihomo 测速内核（到 MetaCubeX/mihomo 的 Releases 下载对应架构）
gunzip mihomo-linux-amd64-compatible-*.gz && install -m 755 mihomo-linux-amd64-compatible-* /usr/local/bin/mihomo

# 3. 代码与运行用户
useradd --system --home /opt/subhub --shell /usr/sbin/nologin subhub
mkdir -p /opt/subhub/data/mihomo && cp -r app deploy requirements.txt /opt/subhub/
python3 -m venv /opt/subhub/venv && /opt/subhub/venv/bin/pip install -r /opt/subhub/requirements.txt
chown -R subhub:subhub /opt/subhub/data && chmod 750 /opt/subhub/data

# 4. 初始化数据库，并写入 mihomo 的初始配置（secret 必须与数据库里的一致）
cd /opt/subhub/app
SEC=$(runuser -u subhub -- env SUBHUB_DB=/opt/subhub/data/subhub.db ../venv/bin/python -c "import db; db.init(); print(db.get_setting('mihomo_secret'))")
cat > /opt/subhub/data/mihomo/config.yaml <<EOF
mode: rule
external-controller: 127.0.0.1:9097
secret: "$SEC"
proxies: []
proxy-groups: [{name: __SUBHUB_ALL__, type: select, proxies: [DIRECT]}]
rules: ["MATCH,DIRECT"]
EOF
chown subhub:subhub /opt/subhub/data/mihomo/config.yaml

# 5. systemd
cp /opt/subhub/deploy/subhub.service /opt/subhub/deploy/subhub-mihomo.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now subhub-mihomo subhub

# 6. 证书 + nginx（先把 deploy/nginx-subhub.conf 里的 example.com 改成你的域名）
certbot certonly --standalone -d sub.example.com
install -m 755 /opt/subhub/deploy/certbot-deploy-hook.sh /etc/letsencrypt/renewal-hooks/deploy/subhub-reload.sh
cp /opt/subhub/deploy/nginx-subhub.conf /etc/nginx/sites-enabled/subhub.conf
nginx -t && systemctl reload nginx

# 7. 创建管理员（交互式输入用户名和密码）
cd /opt/subhub/app && runuser -u subhub -- env SUBHUB_DB=/opt/subhub/data/subhub.db ../venv/bin/python manage.py admin
```

`deploy/nginx-subhub.conf` 里第二个 `server` 块是把同机 S-UI 的订阅转发到 `proxy.example.com/sub/` 的示例，不需要可以删掉；`deploy/certbot-deploy-hook.sh` 里重启 s-ui 的那行同理。

### 放在 Cloudflare 后面（隐藏源站 IP）

想让别人查不到服务器 IP 时，用一个**不和节点共用**的域名和服务器，DNS 记录开橙色云朵，然后把第 6 步换成：

1. Cloudflare 里：SSL/TLS 模式设为 **Full (strict)**；在 Origin Server 用服务器上生成的 CSR 签一张 Origin CA 证书（私钥不出服务器），并打开 **Authenticated Origin Pulls**（Global）。
2. 服务器上：

```bash
install -d -m 700 /etc/subhub/tls && cd /etc/subhub/tls
openssl ecparam -genkey -name prime256v1 -noout -out origin.key && chmod 600 origin.key
openssl req -new -key origin.key -subj "/CN=sub.example.com" -addext "subjectAltName=DNS:sub.example.com" -out origin.csr
# 把 origin.csr 贴到 Cloudflare，签出的证书存为 origin.crt
curl -fsS -o cloudflare-aop-ca.pem https://developers.cloudflare.com/ssl/static/authenticated_origin_pull_ca.pem

bash /opt/subhub/deploy/cloudflare-origin.sh          # 生成 real-IP 片段和只放行 Cloudflare 的防火墙
cp /opt/subhub/deploy/subhub-firewall.service /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now subhub-firewall
cp /opt/subhub/deploy/nginx-subhub-cloudflare.conf /etc/nginx/sites-enabled/subhub.conf   # 改成你的域名
nginx -t && systemctl reload nginx
```

这样 443 只有 Cloudflare 能连，且必须带 Cloudflare 的客户端证书；直接扫 IP 拿不到证书也拿不到页面。客户端真实 IP 取自 `CF-Connecting-IP`（登录限流依赖它）。Cloudflare 默认不缓存 `/s/…`、`/api/…` 这类无扩展名路径，订阅响应也带 `Cache-Control: no-store`；不要对订阅路径开 Bot Fight Mode / JS 挑战，否则客户端拉不到。Cloudflare 偶尔调整 IP 段，重新跑一次 `cloudflare-origin.sh` 即可。

## 使用

1. 管理员登录后在「节点来源」添加机场订阅或节点链接。
2. 「系统设置」里填写 SMTP（QQ / 163 邮箱需使用授权码）和收件邮箱，点「发送测试邮件」确认。
3. 「用户管理」添加用户；每个用户在「我的订阅」复制自己的链接导入客户端。
4. 「分流规则」编辑覆写，保存后客户端更新订阅即可生效。

### 覆写语法

| 键 | 作用 |
|---|---|
| `rules` | 整体替换规则 |
| `prepend-rules` / `append-rules` | 插到规则最前 / 追加到末尾 |
| `rule-providers` | 与默认规则集合并，支持 `type: http` 和 `type: inline` |
| `prepend-proxy-groups` / `append-proxy-groups` | 添加自定义代理组 |
| `keep-proxy-groups` | 只保留列出的代理组，其余自动生成的组隐藏（组内节点仍自动更新） |
| `prepend-proxies` / `append-proxies` | 追加自定义节点 |
| 其它顶层键（`dns`、`mode` 等） | 字典深度合并，其余直接覆盖 |

自动生成的代理组：`节点选择`、`自动选择`、`故障转移`、每个节点来源一个组；存在「经前置中转」的来源时还会生成 `✈️ 前置中转`。

`examples/ai-residential-override.yaml` 是一份完整示例：国外 AI（ChatGPT / Claude / Gemini 等）及 AI 客户端进程走住宅 IP，国内与国内 AI 直连，STUN/TURN 与其余 UDP 统一走前置中转以避免 WebRTC 泄露。使用前需要先添加一个名为 `🏠 静态住宅IP` 并勾选「经前置中转连接」「专用节点」的节点来源，并把示例里的服务器 IP 改成自己的。

## 开发与发布

- 改动通过 Pull Request 提交；PR 会自动运行 CI（语法检查、`pytest`、敏感信息扫描）。
- 合并到 `main` 后，`.github/workflows/deploy.yml` 通过 SSH 以受限的 `deploy` 用户发布到服务器：先快照当前版本，上传 `app/`，安装依赖、重启并做健康检查，失败自动回滚。
- 需要的 Actions secrets：`DEPLOY_HOST`（服务器地址）、`DEPLOY_SSH_KEY`（deploy 用户私钥）、`DEPLOY_KNOWN_HOSTS`（服务器 host key）、`SENSITIVE_STRINGS`（可选，每行一个禁止出现在仓库里的私有字符串）。
- 服务器上的 `deploy` 用户需要：可写 `/opt/subhub/app`、`/opt/subhub/venv`、`/opt/subhub/requirements.txt`，以及 sudoers 规则 `deploy ALL=(root) NOPASSWD: /usr/bin/systemctl restart subhub, /usr/bin/systemctl is-active subhub`。

## 环境变量

| 变量 | 默认值 |
|---|---|
| `SUBHUB_DB` | `/opt/subhub/data/subhub.db` |
| `SUBHUB_MIHOMO_API` | `http://127.0.0.1:9097` |
| `SUBHUB_MIHOMO_DIR` | `/opt/subhub/data/mihomo` |
| `SUBHUB_NO_LOOP` | 设置后不启动后台检测循环（调试用） |

## 安全说明

- 订阅链接等同于账号凭证，可在「我的订阅」随时重置。
- 密码用 scrypt 加盐哈希存储；登录有失败次数限制；会话 Cookie 为 `Secure` + `SameSite=Strict`。
- 数据库（含节点凭据和 SMTP 授权码）以 `600` 权限保存在 `/opt/subhub/data`，服务以无登录权限的 `subhub` 用户运行。
- 测速延迟是服务器到节点的结果，不代表客户端本地到节点的延迟。
