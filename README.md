<div align="center">

<img src="app/static/favicon.svg" alt="Babel Host" width="76" height="76" />

# Babel Host

**自托管的代理订阅中心**  
*多份机场订阅与自建节点合成一条链接 · mihomo 真实测速与离线告警 · 每个人的分流规则写在云端*

<p>
  <img src="https://img.shields.io/badge/Python-3.12%2B-111318?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+" />
  <img src="https://img.shields.io/badge/FastAPI-SQLite-111318?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI + SQLite" />
  <img src="https://img.shields.io/badge/内核-mihomo-111318?style=flat-square" alt="mihomo" />
  <img src="https://img.shields.io/badge/前端-原生%20JS%20零构建-111318?style=flat-square&logo=javascript&logoColor=white" alt="Vanilla JS" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-2ea043?style=flat-square" alt="MIT License" /></a>
</p>

<p>
  <a href="#-核心功能">核心功能</a> ·
  <a href="#-界面预览">界面预览</a> ·
  <a href="#-系统架构">系统架构</a> ·
  <a href="#-快速开始">快速开始</a> ·
  <a href="#-生产部署">生产部署</a> ·
  <a href="#-覆写语法">覆写语法</a> ·
  <a href="#-开发与发布">开发与发布</a>
</p>

<br />

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/home-hero-dark.webp" />
  <img src="docs/screenshots/home-hero.webp" alt="Babel Host 首页：多份订阅，合成一条链接" width="100%" />
</picture>

</div>

---

> **为什么做这个项目？**  
> 同时用几家机场、再加几台自建 VPS 时，每台设备都要分别导入订阅、分别写覆写；节点挂了往往要等到用的时候才发现；想让家人朋友也用上，又不想把节点凭据和自己的住宅 IP 一起交出去。  
> **Babel Host** 把这些放到一台服务器上：节点统一汇总、后台持续测速、规则在网页上改，所有设备只认一条订阅链接。

代码、服务名和路径里的 `subhub` 是内部名（项目最早叫 SubHub），对外品牌是 Babel Host。生成的订阅适用于 mihomo 内核的客户端，例如 FlClash、Clash Verge Rev、Mihomo Party。

## ✨ 核心功能

### 🔗 订阅聚合
- **多来源合一**：机场订阅（Clash YAML / Base64 / 分享链接列表），或直接粘贴分享链接：`ss` `vmess` `vless`（含 Reality）`trojan` `hysteria2` `hysteria` `tuic` `anytls` `socks5`，也可以贴 Clash 的 `proxies:` 片段。
- **节点管理**：重命名（按原名记忆，机场刷新后保留）、拖动排序、用正则排除机场里「剩余流量」「到期时间」这类假节点，可选在订阅里隐藏离线节点。
- **链式代理**：来源可设为「经前置中转连接」（生成 `dialer-proxy`），适合住宅 IP 和落地机；还能单独指定它的第一跳并按顺序故障转移；落地机可以在客户端的「🌐 出口」里手动切换；标为「专用节点」的来源不进自动选择，只在规则或手动指定时使用。
- **防 UDP 泄露**：给支持 UDP 的协议默认加 `udp: true`，避免 UDP 被 mihomo 静默直连，造成 WebRTC 泄露真实 IP。

### 📡 测速与告警
- **真实代理请求**：由 mihomo 对每个节点发真实的 HTTP 请求，不是端口探测；每轮测 3 次取中位数，开启 `unified-delay`，结果和客户端里看到的一致。
- **双测速点**：可以再接一个备用测速点，两边结果并排显示；主测速点不可用或整轮全部失败时自动改用备用，恢复后切回。
- **离线提醒**：连续 N 次失败判定离线并发邮件，恢复时可选再发一封；整轮全部失败视为服务器自身网络问题，不告警。

### 🧭 云端分流规则
- **在线覆写**：写法接近 FlClash / Clash Verge 的覆写，保存前可以检查并预览最终配置，客户端更新订阅即生效。
- **默认规则分级**：普通用户和管理员各有一套默认规则；内置的默认规则让国内网站和国内 AI 直连、国外 AI 单独成组、STUN / TURN 走代理。
- **完整示例**：[`examples/ai-residential-override.yaml`](examples/ai-residential-override.yaml) 演示 AI 流量走住宅 IP，同时防止 WebRTC 泄露。

### 👥 多用户与权限
- **按需授权**：新用户默认没有节点，由管理员按来源或单个节点分配；用户也能添加自己的订阅（只进自己的订阅，服务器不替他测速）。
- **可撤销的节点访问**：默认直连模式只能更改下次订阅内容。部署[节点鉴权网关](docs/node-gateway.md)后，可按账号和节点撤销已下载的网关配置，并关闭已有连接。此前下发的直连凭据仍需在上游停用。
- **仅管理员来源**：标为「仅管理员」的来源（例如住宅 IP）在生成订阅时强制排除，不能分配给普通用户。
- **邀请注册**：管理员生成邀请码（可设人数、有效期、备注），对方先过邀请码、再用邮箱验证码注册。

### 📱 客户端
- 配套的 Babel Host 客户端（Android / Windows / macOS，基于 FlClash）用账号密码登录，自动导入并同步订阅；网页上能看到登录过的设备并逐个下线。客户端代码不在本仓库。

---

## 📸 界面预览

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/console-nodes.webp" alt="节点状态：双测速点延迟与最近 30 次走势" width="100%" /><br />
      <sub><b>节点状态</b> · 双测速点延迟、在线率与最近 30 次走势</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/console-rules.webp" alt="分流规则编辑器" width="100%" /><br />
      <sub><b>分流规则</b> · YAML 覆写编辑器，一键插入代理组与规则片段</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/console-sub.webp" alt="我的订阅与客户端设备" width="100%" /><br />
      <sub><b>我的订阅</b> · 一条链接，客户端设备可逐个下线</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/console-users.webp" alt="用户管理与邀请码" width="100%" /><br />
      <sub><b>用户管理</b> · 按来源或单个节点授权，邀请码注册</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/console-sources.webp" alt="节点来源" width="100%" /><br />
      <sub><b>节点来源</b> · 仅管理员、经前置中转、专用节点</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/console-nodes-dark.webp" alt="深色模式" width="100%" /><br />
      <sub><b>深色模式</b> · 跟随系统自动切换</sub>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td align="center" width="33%">
      <img src="docs/screenshots/mobile-home.webp" alt="手机端首页" width="100%" /><br />
      <sub><b>首页</b> · 手机宽度</sub>
    </td>
    <td align="center" width="33%">
      <img src="docs/screenshots/mobile-nodes.webp" alt="手机端节点状态" width="100%" /><br />
      <sub><b>节点状态</b> · 窄屏表格自适应</sub>
    </td>
    <td align="center" width="33%">
      <img src="docs/screenshots/mobile-sub.webp" alt="手机端我的订阅" width="100%" /><br />
      <sub><b>我的订阅</b> · 手机上直接复制链接</sub>
    </td>
  </tr>
</table>

<sub>截图来自本地演示实例，节点、用户和地址都是虚构的（`example.com` 与文档保留 IP 段）。</sub>

---

## 🏗 系统架构

```mermaid
flowchart TB
    C1["FlClash / Clash Verge Rev<br/>Mihomo Party"]
    C2["Babel Host 客户端"]
    WEB["浏览器 · 首页与控制台"]

    CF["Cloudflare"]

    subgraph Origin["源站"]
        APP["nginx → Babel Host<br/>FastAPI :8100"]
        LOOP["后台循环<br/>engine.py"]
        DB[("SQLite")]
    end

    SRC["机场订阅<br/>节点链接"]
    M1["mihomo<br/>主测速点"]
    M2["mihomo<br/>备用测速点"]
    SMTP["SMTP"]

    C1 -- "/s/{token}" --> CF
    C2 -- "/api/client/*" --> CF
    WEB --> CF
    CF --> APP
    APP <--> DB
    LOOP <--> DB
    LOOP -- "拉取" --> SRC
    LOOP -- "下发配置 · 测速" --> M1
    LOOP -. "可选" .-> M2
    LOOP -- "告警" --> SMTP
```

- **nginx** 只监听 443，固定 Host，从 `CF-Connecting-IP` 取客户端真实 IP；防火墙只放行 Cloudflare，且要求 Cloudflare 的客户端证书（AOP）。
- **Babel Host** 是一个 Python 进程：FastAPI 处理网页和订阅请求，同进程里的后台循环负责拉取来源、测速和告警，两者共用一个 SQLite 文件。
- **mihomo** 只用来测速，不承载任何用户流量；备用测速点可以放在另一台机器上，通过控制 API 接入。

### 订阅是怎么生成的

客户端每次拉取 `/s/{token}`，网站都按这个账号的当前状态重新生成一份 mihomo 配置：

```mermaid
flowchart LR
    T["/s/{token}"] --> U["找到用户<br/>停用即 404"]
    U --> R["选规则<br/>自己的覆写 › 角色默认 › 内置默认"]
    U --> N["选节点 nodes_for()<br/>共享池 ∩ 授权 − 仅管理员<br/>＋ 用户自己的来源"]
    N --> H["可选：去掉离线节点"]
    H --> B["base_config()<br/>代理组 · 链式代理 · udp: true"]
    R --> O["apply_override()<br/>规则 / 规则集 / 代理组合并"]
    B --> O
    O --> Y["YAML 响应<br/>no-store · 每 12 小时更新"]
```

- 管理员拿到整个共享池；普通用户只拿到被授权的来源或节点。「仅管理员」的来源在这一步强制排除。
- 覆写解析失败时退回内置默认规则，客户端不会拿到坏配置。
- 节点按「来源 ID + 原名」作为 key 记忆重命名、排序和授权，机场改了节点顺序也不会错位。

### 测速循环

| 环节 | 行为 |
|---|---|
| 来源刷新 | 默认每 6 小时拉一次全部来源；用户自己的订阅在拉取时逐跳解析并拒绝内网、本机、Tailscale（`100.64/10`）等地址，响应最大 5 MB、最多 1000 个节点 |
| 下发配置 | 共享池的节点写成一份 mihomo 配置，通过控制 API 热加载到每个测速点；测速点重启后会自动重新下发 |
| 测速 | 默认每 5 分钟一轮，每个节点 3 次取中位数，3 次都失败再单独重试一次 |
| 判定 | 连续失败达到阈值（默认 3）为离线；主测速点不可用或整轮全部失败时改用备用测速点 |
| 告警 | 只对原本可用的节点发离线邮件，可选发恢复邮件；整轮全部失败不告警 |

### 数据模型

| 表 | 内容 |
|---|---|
| `users` | 账号、scrypt 密码哈希、订阅 token、自己的覆写、邮箱 |
| `sources` | 节点来源：订阅地址或链接、排除正则、链式代理 / 专用 / 仅管理员 / 第一跳，`owner_id` 区分共享与用户自有 |
| `node_status` | 每个节点的状态、各测速点延迟、最近 30 次历史 |
| `node_grants` | 授权：整个来源或单个节点 |
| `node_names` · `node_order` | 管理员的重命名和排序 |
| `client_devices` | 客户端设备，令牌只存 sha256 |
| `invites` · `email_codes` | 邀请码与注册验证码 |
| `settings` · `events` | 系统设置与事件日志 |

表结构变动在启动时由 `db.py` 自动迁移。

### 项目结构

```text
proxy-holder/
├── app/                         # 部署到服务器的全部代码
│   ├── main.py                  # 路由与 API：登录注册、订阅 /s/{token}、来源、用户、设置、客户端接口
│   ├── engine.py                # 来源拉取、mihomo 配置下发、测速循环、双测速点切换、邮件告警
│   ├── subgen.py                # 订阅生成：代理组、链式代理、覆写合并与校验
│   ├── links.py                 # 分享链接与订阅内容解析
│   ├── db.py                    # SQLite 连接、表结构与迁移、默认设置
│   ├── mailer.py                # SMTP 发信与邮件模板
│   ├── manage.py                # 命令行创建 / 重置管理员
│   ├── default_override.yaml    # 内置的普通用户默认规则
│   └── static/                  # 原生 JS 前端，无构建步骤
│       ├── home.html/.css/.js   # 首页 /（动效用 vendor/ 里固定版本的 GSAP）
│       ├── index.html, app.js   # 控制台 /app
│       ├── style.css            # 设计 token 与控制台样式，首页共用同一套配色
│       └── fonts/               # 首页标题用的思源宋体子集
├── deploy/                      # systemd 单元、nginx 配置、Cloudflare 脚本、发布脚本
├── examples/                    # 覆写示例
├── scripts/                     # 开发脚本（生成标题字体子集）
├── tests/                       # pytest
└── docs/screenshots/            # README 截图
```

---

## 🚀 快速开始

### 环境要求
- **Python 3.12+**，`hashlib` 需要带 `scrypt`。macOS 自带的 Python 3.9（LibreSSL）没有它，请用 Homebrew、python.org 或 `uv` 装的 Python。
- **mihomo**：只有真正要测速时才需要，本地看界面可以不装。

### 本地运行

```bash
git clone https://github.com/NielaoGanBu/proxy-holder.git
cd proxy-holder
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest

# 运行测试
.venv/bin/pytest -q tests

# 创建管理员（交互式输入用户名和密码）
cd app
SUBHUB_DB=/tmp/subhub-dev.db ../.venv/bin/python manage.py admin

# 启动：不跑测速循环，mihomo 指向一个不存在的地址
SUBHUB_DB=/tmp/subhub-dev.db SUBHUB_NO_LOOP=1 SUBHUB_MIHOMO_API=http://127.0.0.1:1 \
  ../.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8101
```

打开 `http://localhost:8101/app` 登录。会话 Cookie 带 `Secure`，浏览器只在 HTTPS 或 `localhost` 下保存，本地调试请通过 `localhost` 访问。

---

## 📦 生产部署

以 Debian / Ubuntu、域名 `sub.example.com` 为例。推荐放在 Cloudflare 后面隐藏源站 IP；建议订阅站与节点分开部署。选择[同机部署鉴权网关](docs/node-gateway.md)时，请使用独立域名和端口，并注意直连网关会暴露同机的公网地址。

### 1. 依赖与 mihomo

```bash
apt-get install -y python3-venv nginx sqlite3
# 到 MetaCubeX/mihomo 的 Releases 下载对应架构
gunzip mihomo-linux-amd64-compatible-*.gz && install -m 755 mihomo-linux-amd64-compatible-* /usr/local/bin/mihomo
```

### 2. 代码与运行用户

```bash
useradd --system --home /opt/subhub --shell /usr/sbin/nologin subhub
mkdir -p /opt/subhub/data/mihomo && cp -r app deploy requirements.txt /opt/subhub/
python3 -m venv /opt/subhub/venv && /opt/subhub/venv/bin/pip install -r /opt/subhub/requirements.txt
chown -R subhub:subhub /opt/subhub/data && chmod 750 /opt/subhub/data
```

### 3. 初始化数据库和 mihomo 配置

mihomo 的 `secret` 必须和数据库里的一致：

```bash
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
```

### 4. systemd 与管理员

```bash
cp /opt/subhub/deploy/subhub.service /opt/subhub/deploy/subhub-mihomo.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now subhub-mihomo subhub

# 交互式输入用户名和密码；用户名已存在时会重置它的密码并设为管理员
cd /opt/subhub/app && runuser -u subhub -- env SUBHUB_DB=/opt/subhub/data/subhub.db ../venv/bin/python manage.py admin
```

### 5. HTTPS：放在 Cloudflare 后面（推荐）

1. DNS 记录开橙色云朵。Cloudflare 的 SSL/TLS 模式设为 **Full (strict)**，打开 **Authenticated Origin Pulls**（Global）。
2. 在服务器上生成私钥和 CSR，到 Cloudflare 的 Origin Server 用这个 CSR 签一张 Origin CA 证书，私钥不离开服务器：

```bash
install -d -m 700 /etc/subhub/tls && cd /etc/subhub/tls
openssl ecparam -genkey -name prime256v1 -noout -out origin.key && chmod 600 origin.key
openssl req -new -key origin.key -subj "/CN=sub.example.com" -addext "subjectAltName=DNS:sub.example.com" -out origin.csr
# 把 origin.csr 贴到 Cloudflare，签出的证书存为 origin.crt
curl -fsS -o cloudflare-aop-ca.pem https://developers.cloudflare.com/ssl/static/authenticated_origin_pull_ca.pem
```

3. 生成 real-IP 片段和只放行 Cloudflare 的防火墙，再装 nginx 配置（先把里面的 `example.com` 改成你的域名）：

```bash
bash /opt/subhub/deploy/cloudflare-origin.sh
cp /opt/subhub/deploy/subhub-firewall.service /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now subhub-firewall
cp /opt/subhub/deploy/nginx-subhub-cloudflare.conf /etc/nginx/sites-enabled/subhub.conf
nginx -t && systemctl reload nginx
```

效果：80/443 只有 Cloudflare（以及本机、`tailscale0`）能连，且必须带 Cloudflare 的客户端证书，直接扫 IP 拿不到页面；其它 SNI 直接拒绝握手。

- 客户端真实 IP 取自 `CF-Connecting-IP`，登录失败限流依赖它。
- 订阅响应带 `Cache-Control: no-store`，Cloudflare 不会缓存。
- 不要对订阅路径开 Bot Fight Mode 或 JS 挑战，否则客户端拉不到订阅。
- Cloudflare 调整 IP 段后，重新跑一次 `cloudflare-origin.sh`。

<details>
<summary><b>方案 B：直连 + Let's Encrypt（点击展开）</b></summary>

域名直接解析到服务器，80/443 可用：

```bash
apt-get install -y certbot
certbot certonly --standalone -d sub.example.com
install -m 755 /opt/subhub/deploy/certbot-deploy-hook.sh /etc/letsencrypt/renewal-hooks/deploy/subhub-reload.sh
cp /opt/subhub/deploy/nginx-subhub.conf /etc/nginx/sites-enabled/subhub.conf   # 改成你的域名
nginx -t && systemctl reload nginx
```

`nginx-subhub.conf` 里第二个 `server` 块是把同机 S-UI 的订阅转发到 `proxy.example.com/sub/` 的示例，`certbot-deploy-hook.sh` 里重启 s-ui 的那行同理，不需要就删掉。

</details>

### 6. 开始使用

1. 管理员登录 `/app`，在「节点来源」添加机场订阅或节点链接。
2. 「系统设置」里调整检测间隔、失败阈值、单次超时；填写 SMTP 和收件邮箱并发送测试邮件（QQ / 163 邮箱要用授权码）；按需修改两套默认分流规则。
3. 「用户管理」添加用户并分配节点，或生成邀请码，把 `https://你的域名/app#register=邀请码` 发给对方。邀请注册的验证码走 SMTP，所以要先配好发信。
4. 每个用户在「我的订阅」复制链接导入客户端，在「分流规则」改覆写，客户端更新订阅即生效。

<details>
<summary><b>环境变量（点击展开）</b></summary>

| 变量 | 默认值 / 作用 |
|---|---|
| `SUBHUB_DB` | `/opt/subhub/data/subhub.db` |
| `SUBHUB_MIHOMO_API` | `http://127.0.0.1:9097`，主测速点的 mihomo 控制 API |
| `SUBHUB_MIHOMO_DIR` | `/opt/subhub/data/mihomo`，写出测速配置的目录 |
| `SUBHUB_MIHOMO_LABEL` | `服务器`，主测速点名称，显示在节点页和日志里 |
| `SUBHUB_MIHOMO_API_BACKUP` | 不设置。备用测速点的控制 API；主测速点连不上、或本轮所有节点都失败时改用它，网站同步节点时也会给它下发配置 |
| `SUBHUB_MIHOMO_BACKUP_LABEL` | `备用测速点`，备用测速点名称 |
| `SUBHUB_NO_LOOP` | 设置后不启动后台循环（调试、演示用） |
| `SUBHUB_DOWNLOAD_DIR` | `/opt/subhub/downloads`，客户端安装包和 `manifest.json` |

</details>

---

## 🧩 覆写语法

覆写是一段 YAML，合并到生成的配置里：

| 键 | 作用 |
|---|---|
| `rules` | 整体替换规则列表 |
| `prepend-rules` / `append-rules` | 插到规则最前 / 追加到末尾 |
| `rule-providers` | 与默认规则集合并，支持 `type: http` 和 `type: inline` |
| `prepend-proxy-groups` / `append-proxy-groups` | 添加自定义代理组 |
| `keep-proxy-groups` | 只保留列出的代理组，其余自动生成的组隐藏（组内节点仍自动更新） |
| `prepend-proxies` / `append-proxies` | 追加自定义节点 |
| 其它顶层键（`dns`、`mode` 等） | 字典深度合并，其余直接覆盖 |

规则从上往下匹配，命中第一条就停止。

**自动生成的代理组**

| 组 | 何时生成 | 说明 |
|---|---|---|
| `节点选择` | 总是 | 手动选择：自动选择、故障转移、各来源组、全部节点和 `DIRECT` |
| `自动选择` · `故障转移` | 总是 | 测速选最快 / 按顺序切换，不含「专用节点」 |
| 每个来源一个组 | 总是 | 以来源名命名；多个节点时自动测速选最快 |
| `✈️ 前置中转` | 有「经前置中转连接」的来源 | 手动选择，默认是排序第一的节点；链式来源的节点经它连接 |
| `🔗 <来源名> 前置` | 链式来源指定了第一跳 | 故障转移：按顺序尝试指定节点，最后退回 `✈️ 前置中转` |
| `🌐 出口` | 有链式来源 | 手动选择：默认 `✈️ 前置中转`，也可以选落地机（链式、非专用的节点） |

用 `keep-proxy-groups` 时，节点要经过的组会自动保留。落地机不能放进 `✈️ 前置中转`，因为它自己就经前置中转连接。

<details>
<summary><b>内置默认规则与住宅 IP 示例（点击展开）</b></summary>

**普通用户的默认规则**（`app/default_override.yaml`，「系统设置」里没有保存默认规则时使用）：

- 局域网、Tailscale、国内网站、国内 IP、国内 AI（智谱、豆包、通义、Kimi、DeepSeek 等）直连；
- 国外 AI（ChatGPT / Claude / Gemini 等）及 AI 客户端进程走 `🤖 AI`，默认跟随 `节点选择`，可以在客户端里单独切换；
- 国外网站和其余流量走 `节点选择`，STUN / TURN 和泄露检测站点也走代理，防止 WebRTC 泄露；
- B 站 App（安卓，按程序名匹配）整个直连，排在 STUN 规则前面：它的 P2P 加速走代理会卡顿、多耗流量。

**AI 走住宅 IP + 防 WebRTC 泄露**（`examples/ai-residential-override.yaml`）：

- 国外 AI 及 AI 客户端进程走住宅 IP，国内网站和国内 AI 直连；
- STUN / TURN、其余 UDP 和其余流量统一走 `🌐 出口`，网页和 WebRTC 看到同一个出口 IP；
- 使用前先添加一个名为 `🏠 静态住宅IP`、勾选「经前置中转连接」和「专用节点」的来源，并把示例里的服务器 IP 换成自己的。可以把它设为「管理员的默认分流规则」。

</details>

---

## 📱 客户端与 API

<details>
<summary><b>客户端接口与安装包发布（点击展开）</b></summary>

客户端用 `Authorization: Bearer <token>` 调用，令牌在服务器上只存 sha256。修改密码会让所有设备下线。

| 接口 | 作用 |
|---|---|
| `POST /api/client/login` | `{username, password, device, platform}` → `{token, username, is_admin}`，和网页登录共用失败限流 |
| `GET /api/client/profile` | `{username, sub_url, update_interval_hours, node_count, notice}` |
| `POST /api/client/delay` | `{"names": [...]}`（最多 500 个）→ 各节点从测速点测得的延迟，15 秒内的结果共享 |
| `POST /api/client/logout` | 注销当前设备 |
| `GET /api/client/version` | 不需要登录，返回下载目录里的 `manifest.json`，文件名换成完整下载地址 |
| `GET /download/<文件名>` | 下载安装包 |

发布新版本：把安装包和 `manifest.json` 放进 `SUBHUB_DOWNLOAD_DIR`（`subhub` 用户要能读），首页「客户端」一节会自动显示下载按钮：

```json
{
  "version": "1.0.0",
  "build": 1,
  "notes": "首个版本",
  "files": {
    "android-arm64": "babel-host-1.0.0-android-arm64-v8a.apk",
    "windows-x64": "babel-host-1.0.0-windows-x64-setup.exe",
    "macos-universal": "babel-host-1.0.0-macos-universal.dmg"
  }
}
```

`files` 的键以 `android` / `windows` / `macos` 开头决定放在哪个系统下面，文件名只能包含字母、数字和 `. _ -`。

</details>

---

## 🔐 安全

- **订阅链接等同于账号凭证**：泄露后在「我的订阅」重置即可。
- **账号**：密码用 scrypt 加盐哈希；登录失败过多限流 10 分钟；会话 Cookie 为 `Secure` + `SameSite=Strict`。
- **数据**：数据库（含节点凭据和 SMTP 授权码）以 `600` 权限放在 `/opt/subhub/data`，服务以无登录权限的 `subhub` 用户运行。
- **用户自己的订阅**：服务器拉取时逐跳检查重定向，拒绝内网和本机地址，防止借此访问测速内核等内部服务。
- **源站**：不要在页面、订阅内容或邮件里写出源站 IP；放在 Cloudflare 后面时，源站只接受带 Cloudflare 客户端证书的连接。
- 测速延迟是测速点到节点的结果，不代表你本地到节点的延迟。

---

## 🛠 开发与发布

- **流程**：改动走 Pull Request，`main` 有分支保护。CI 跑 JS / Shell 语法检查、`pytest -q tests`，以及敏感信息扫描（私钥、GitHub 令牌，以及 `SENSITIVE_STRINGS` 里列出的私有字符串）。
- **发布**：合并到 `main` 后，`.github/workflows/deploy.yml` 以受限的 `deploy` 用户通过 SSH 发布：将 `app/` 和 `requirements.txt` 打成一个归档上传到部署用户家目录，校验 SHA-256、解包并预编译通过后才快照和更新运行目录。上传或预检失败不会覆盖线上文件；从开始写入到安装、重启和健康检查期间，命令失败会尝试恢复快照和旧依赖，再重启并检查。只有 `app/**`、`requirements.txt`、`deploy/remote-deploy.sh`、`deploy.yml` 变动时触发，也可以手动运行。
- **范围**：发布只覆盖代码和依赖；nginx、systemd、证书、防火墙、mihomo 和数据库在服务器上手动维护。
- **前端约定**：没有构建步骤。改了 `app.js` / `style.css` 要把 `index.html` 里的 `?v=N` 加一；改了 `home.css` / `home.js` 同样改 `home.html`。首页标题用的字体子集由 `scripts/build_display_font.py` 生成，改了标题文案要重新生成。

<details>
<summary><b>自动发布需要的 Secrets 与服务器权限（点击展开）</b></summary>

| 名称 | 内容 |
|---|---|
| `DEPLOY_HOST` | 服务器地址 |
| `DEPLOY_SSH_KEY` | `deploy` 用户的私钥 |
| `DEPLOY_KNOWN_HOSTS` | 服务器 host key |
| `SENSITIVE_STRINGS` | 可选，每行一个禁止出现在仓库里的私有字符串 |

服务器需有 `rsync`、`tar`、`sha256sum` 和 `flock`。部署用户的家目录需能存放归档、解包内容和备份。保留 `prepare` / `activate` 手工入口，但手工上传不享受暂存保护。现有权限下只能延迟逐文件替换，不是整目录原子切换；断电、强杀或回滚失败时需检查 `$HOME/release-prev` 及虚拟环境。回滚不会还原数据库迁移。

服务器上的 `deploy` 用户需要能写 `/opt/subhub/app`、`/opt/subhub/venv`、`/opt/subhub/requirements.txt`，以及 sudoers 规则：

```
deploy ALL=(root) NOPASSWD: /usr/bin/systemctl restart subhub, /usr/bin/systemctl is-active subhub
```

</details>

---

## 📄 开源协议与免责声明

- 本项目的代码以 [MIT 协议](LICENSE) 开源，欢迎参考、二次开发和提 Issue / PR。
- 随仓库分发的第三方文件保留各自的授权，不受 MIT 协议覆盖：
  - `app/static/vendor/gsap.min.js`、`ScrollTrigger.min.js`：GSAP 3.12.5，按 GreenSock 的 [Standard License](https://gsap.com/community/standard-license/) 免费使用和分发；
  - `app/static/fonts/noto-serif-sc-black.woff2`：思源宋体（Noto Serif SC）的子集，SIL Open Font License 1.1，全文见 `app/static/fonts/OFL.txt`。
- 本项目只做订阅管理、测速和规则生成，本身不提供任何代理节点。请在遵守所在地法律法规和服务商条款的前提下使用。
