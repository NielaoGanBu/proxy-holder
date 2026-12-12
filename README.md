# Babel Host

<img src="app/static/favicon.svg" width="56" align="right" alt="">

一个自托管的订阅中心：把多个机场订阅和自建节点合成**一条订阅链接**，后台用 mihomo 内核真实测速，节点离线时发邮件提醒；每个用户在网页上维护自己的分流规则，客户端更新订阅就能用上，不用在每台设备上单独配覆写。

适用于 mihomo 内核的客户端，例如 FlClash、Clash Verge Rev、Mihomo Party。

> 代码、服务名和路径里的 `subhub` 是内部名（项目最早叫 SubHub），对外品牌是 Babel Host。

## 功能

| | |
|---|---|
| **节点聚合** | 机场订阅（Clash YAML / Base64 / 分享链接列表），或手动粘贴分享链接：`ss` `vmess` `vless`（含 Reality）`trojan` `hysteria2` `hysteria` `tuic` `anytls` `socks5`，也可以直接贴 Clash 的 `proxies:` |
| **真实测速** | mihomo 对每个节点做真实代理请求（不只是端口探测），显示在线状态、延迟和近期走势 |
| **离线提醒** | 连续 N 次失败判定离线并发邮件，恢复时可选再发一封；整轮全部失败视为服务器自身网络问题，不告警 |
| **多用户** | 每个用户有自己的账号、规则和订阅链接；新用户默认没有节点，由管理员按来源或单个节点分配，也可以添加自己的订阅（只进自己的订阅，服务器不测速）；标为「仅管理员」的来源（如住宅 IP）永远不会给普通用户 |
| **邀请注册** | 管理员生成邀请码，对方先填邀请码、再用邮箱收验证码注册，注册出来的都是普通用户 |
| **在线覆写** | 写法接近 FlClash / Clash Verge 的覆写，保存前可检查并预览最终配置 |
| **默认规则分级** | 普通用户和管理员各有一套默认规则，在「系统设置」里修改；用户自己保存过规则后就以自己的为准 |
| **链式代理** | 节点来源可设为「经前置中转连接」（生成 `dialer-proxy`），适合住宅 IP / 落地节点；还可以单独指定它的第一跳（按顺序故障转移），不影响前置中转本身；落地机可以在客户端的「🌐 出口」里手动选；「专用节点」不参与自动选择 |
| **节点管理** | 重命名（按原名记忆，机场刷新后保留）、拖动排序、用正则排除机场里的信息类假节点、可选在订阅中隐藏离线节点 |
| **防 UDP 泄露** | 生成订阅时给支持 UDP 的协议默认加 `udp: true`，避免 UDP 被静默直连导致 WebRTC 泄露 |

## 架构

```
客户端 ──https──> Cloudflare ──> nginx :443 ──> Babel Host (FastAPI, 127.0.0.1:8100) ──> SQLite
                                                    │
                                                    └── 控制 API ──> mihomo (127.0.0.1:9097，只用于测速)
```

| 路径 | 内容 |
|---|---|
| `app/main.py` | 网页路由与 API |
| `app/engine.py` | 订阅拉取、测速循环、告警 |
| `app/subgen.py` | 订阅生成与覆写合并 |
| `app/links.py` | 分享链接解析 |
| `app/db.py` | SQLite 存储与简单迁移 |
| `app/mailer.py` | SMTP 发信 |
| `app/manage.py` | 命令行创建 / 重置管理员 |
| `app/static/` | 原生 JS 前端，无构建步骤。`/` 是展示首页（动效用 `vendor/` 里固定版本的 GSAP，不依赖外部 CDN；GSAP 有自己的授权，见文末「许可」），控制台在 `/app` |
| `deploy/` | systemd 单元、nginx 配置、Cloudflare 脚本、发布脚本 |
| `examples/` | 覆写示例 |
| `tests/` | pytest |

## 部署（Debian / Ubuntu）

下面以域名 `sub.example.com` 为例。推荐放在 Cloudflare 后面隐藏源站 IP（见第 6 步的方案 A）；订阅站不要和节点共用服务器或域名。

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

### 4. systemd

```bash
cp /opt/subhub/deploy/subhub.service /opt/subhub/deploy/subhub-mihomo.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now subhub-mihomo subhub
```

### 5. 创建管理员

交互式输入用户名和密码；用户名已存在时会重置它的密码并设为管理员：

```bash
cd /opt/subhub/app && runuser -u subhub -- env SUBHUB_DB=/opt/subhub/data/subhub.db ../venv/bin/python manage.py admin
```

之后也可以在网页「用户管理」里添加用户或管理员。

### 6. HTTPS 与 nginx

#### 方案 A：放在 Cloudflare 后面（推荐）

1. DNS 记录开橙色云朵。Cloudflare 里 SSL/TLS 模式设为 **Full (strict)**，打开 **Authenticated Origin Pulls**（Global）。
2. 在服务器上生成私钥和 CSR，到 Cloudflare 的 Origin Server 用这个 CSR 签一张 Origin CA 证书，私钥不出服务器：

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

效果：80/443 只有 Cloudflare（以及本机、`tailscale0`）能连，且必须带 Cloudflare 的客户端证书，直接扫 IP 拿不到证书也拿不到页面；其它 SNI 直接拒绝握手。

注意事项：

- 客户端真实 IP 取自 `CF-Connecting-IP`，登录失败限流依赖它。
- Cloudflare 默认不缓存 `/s/…`、`/api/…` 这类无扩展名路径，订阅响应也带 `Cache-Control: no-store`。
- 不要对订阅路径开 Bot Fight Mode 或 JS 挑战，否则客户端拉不到订阅。
- Cloudflare 偶尔调整 IP 段，重新跑一次 `cloudflare-origin.sh` 即可。

#### 方案 B：直连 + Let's Encrypt

域名直接解析到服务器，80/443 可用：

```bash
apt-get install -y certbot
certbot certonly --standalone -d sub.example.com
install -m 755 /opt/subhub/deploy/certbot-deploy-hook.sh /etc/letsencrypt/renewal-hooks/deploy/subhub-reload.sh
cp /opt/subhub/deploy/nginx-subhub.conf /etc/nginx/sites-enabled/subhub.conf   # 改成你的域名
nginx -t && systemctl reload nginx
```

`nginx-subhub.conf` 里第二个 `server` 块是把同机 S-UI 的订阅转发到 `proxy.example.com/sub/` 的示例，`certbot-deploy-hook.sh` 里重启 s-ui 的那行同理，不需要就删掉。

若需要用另一台 VPS 发起节点测速（比如放在国内，测出中国到节点的延迟），参见[远程测速部署](deploy/remote-checker/README.md)。它通过 SSH 隧道连接 mihomo 控制 API。

## 使用

1. 管理员登录 `/app`，在「节点来源」添加机场订阅或节点链接。
2. 「系统设置」：
   - 调整检测间隔、失败阈值、单次超时；
   - 填写 SMTP 和收件邮箱，点「发送测试邮件」确认（QQ / 163 邮箱要用授权码，不是登录密码）；
   - 按需修改「普通用户的默认分流规则」和「管理员的默认分流规则」（后者留空则和普通用户相同）。
3. 「用户管理」添加用户，可设为管理员、重置密码、重置订阅链接或恢复默认规则。
4. 也可以在「用户管理 → 邀请码」生成邀请码（可设可注册人数、有效期和备注），把注册链接 `https://你的域名/app#register=邀请码` 发给对方。对方必须先通过邀请码校验才能获取邮箱验证码；验证码和管理员的「新用户注册」通知都走「系统设置 → 邮件发信」里的 SMTP，所以要先配好发信。注册出来的账号一律是普通用户，生成邀请码的管理员被删除、停用或取消管理员后，这个管理员生成的邀请码自动失效。
5. 每个用户在「我的订阅」复制自己的链接导入客户端。
6. 在「分流规则」编辑覆写，保存后客户端更新订阅即生效。

## 客户端

Babel Host 客户端（Android / Windows / macOS，基于 FlClash，代码在单独的私有仓库）用账号密码登录，登录后自动导入并同步该用户的订阅。用户可以在「我的订阅 → 我的设备」查看和下线登录过的设备；修改密码会让所有设备下线。管理员可以在「系统设置 → 客户端公告」写一段显示在客户端里的公告。

接口（`Authorization: Bearer <token>`，令牌只存 sha256）：

| 接口 | 作用 |
|---|---|
| `POST /api/client/login` | `{username, password, device, platform}` → `{token, username, is_admin}`，和网页登录共用失败限流 |
| `GET /api/client/profile` | `{username, sub_url, update_interval_hours, node_count, notice}` |
| `POST /api/client/logout` | 注销当前设备 |
| `GET /api/client/version` | 不需要登录，返回下载目录里的 `manifest.json`，文件名换成完整下载地址；没有时返回 `{"version": null, "files": {}}` |
| `GET /download/<文件名>` | 下载安装包 |

发布新版本：把安装包和 `manifest.json` 放进 `SUBHUB_DOWNLOAD_DIR`（默认 `/opt/subhub/downloads`，`subhub` 用户要能读），首页「客户端」一节会自动显示下载按钮：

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

`files` 的键以 `android` / `windows` / `macos` 开头决定放在哪个系统下面，文件名只能包含字母、数字和 `. _ -`。客户端里看到的下载地址形如 `https://sub.example.com/download/babel-host-1.0.0-android-arm64-v8a.apk`。

## 覆写语法

覆写是一段 YAML，会合并到生成的配置里：

| 键 | 作用 |
|---|---|
| `rules` | 整体替换规则列表 |
| `prepend-rules` / `append-rules` | 插到规则最前 / 追加到末尾 |
| `rule-providers` | 与默认规则集合并，支持 `type: http` 和 `type: inline` |
| `prepend-proxy-groups` / `append-proxy-groups` | 添加自定义代理组 |
| `keep-proxy-groups` | 只保留列出的代理组，其余自动生成的组隐藏（组内节点仍自动更新） |
| `prepend-proxies` / `append-proxies` | 追加自定义节点 |
| 其它顶层键（`dns`、`mode` 等） | 字典深度合并，其余直接覆盖 |

自动生成的代理组：`节点选择`、`自动选择`、`故障转移`，以及每个节点来源一个组；有「经前置中转」的来源时还会生成 `✈️ 前置中转`（手动选择，默认是排序第一的节点）。给这样的来源指定了第一跳时，再为它生成一个 `🔗 <来源名> 前置`（故障转移：按指定顺序尝试，最后退回 `✈️ 前置中转`），这个来源的节点改为经它连接。用 `keep-proxy-groups` 时，节点要经过的组会自动保留。有链式来源时还会生成 `🌐 出口`（手动选择）：第一项是 `✈️ 前置中转`（默认），后面是勾了链式代理、没勾专用的节点（落地机）。规则把普通流量指向 `🌐 出口`，就能在客户端里切换从中转节点出去还是经第一跳到落地机再出去；落地机不能放进 `✈️ 前置中转`，因为它自己就经前置中转连接。

规则从上往下匹配，命中第一条就停止。

### 普通用户的默认规则

内置默认规则在 `app/default_override.yaml`（「系统设置」里没有保存默认规则时使用）：

- 局域网、Tailscale、国内网站、国内 IP、国内 AI（智谱、豆包、通义、Kimi、DeepSeek 等）直连；
- 国外 AI（ChatGPT / Claude / Gemini 等，域名名单和管理员示例相同）及 AI 客户端进程走 `🤖 AI`；
- 国外网站和其余流量走 `节点选择`，STUN / TURN 和泄露检测站点也走代理，防止 WebRTC 泄露；
- B 站 App（安卓，按程序名匹配）整个直连，排在 STUN 规则前面：它的 P2P 加速要用 STUN，走代理会卡顿、多耗代理流量；
- `🤖 AI` 默认跟随 `节点选择`，可以在客户端里单独切到某个节点（例如不用香港节点跑 AI）。

不经住宅 IP，也不依赖链式代理，适合所有普通用户。

### 示例：AI 走住宅 IP + 防 WebRTC 泄露

`examples/ai-residential-override.yaml` 是一份完整示例：

- 国外 AI（ChatGPT / Claude / Gemini 等）及 AI 客户端进程走住宅 IP；
- 国内网站和国内 AI 直连；
- B 站 App 整个直连（同普通用户的默认规则）；
- STUN / TURN、其余 UDP 和其余流量统一走 `🌐 出口`（默认就是前置中转），网页和 WebRTC 看到同一个出口 IP；
- 落地机（勾选「经前置中转连接」、不勾「专用节点」的来源）可以在「🌐 出口」里手动选。

使用前先添加一个名为 `🏠 静态住宅IP`、勾选「经前置中转连接」和「专用节点」的节点来源，并把示例里的服务器 IP 换成自己的。可以把它设为「管理员的默认分流规则」，让所有管理员默认使用。

## 开发与发布

- 改动走 Pull Request。CI 会跑语法检查、`pytest -q tests` 和敏感信息扫描（`SENSITIVE_STRINGS` 里的字符串出现在仓库里就失败）。
- 合并到 `main` 后，`.github/workflows/deploy.yml` 以受限的 `deploy` 用户通过 SSH 发布：快照当前版本 → 上传 `app/` → 安装依赖、编译检查、重启、健康检查，任何一步失败自动回滚。只有 `app/**`、`requirements.txt`、`deploy/remote-deploy.sh`、`deploy.yml` 变动时触发，也可以手动运行。
- 发布只覆盖代码和依赖；nginx、systemd、证书、防火墙、mihomo 和数据库需要在服务器上手动维护。
- 改了 `app.js` / `style.css` 要把 `index.html` 里的 `?v=N` 加一；改了 `home.css` / `home.js` 同样改 `home.html`。

Actions secrets：

| 名称 | 内容 |
|---|---|
| `DEPLOY_HOST` | 服务器地址 |
| `DEPLOY_SSH_KEY` | `deploy` 用户的私钥 |
| `DEPLOY_KNOWN_HOSTS` | 服务器 host key |
| `SENSITIVE_STRINGS` | 可选，每行一个禁止出现在仓库里的私有字符串 |

服务器上的 `deploy` 用户需要能写 `/opt/subhub/app`、`/opt/subhub/venv`、`/opt/subhub/requirements.txt`，以及 sudoers 规则：

```
deploy ALL=(root) NOPASSWD: /usr/bin/systemctl restart subhub, /usr/bin/systemctl is-active subhub
```

### 本地调试

```bash
cd app
SUBHUB_DB=/tmp/subhub-dev.db SUBHUB_NO_LOOP=1 SUBHUB_MIHOMO_API=http://127.0.0.1:1 \
  python -m uvicorn main:app --host 127.0.0.1 --port 8101
```

先 `pip install -r requirements.txt`。会话 Cookie 带 `Secure`，浏览器只在 HTTPS 或 `localhost` 下才会保存。密码哈希用 `hashlib.scrypt`，macOS 自带的 Python（LibreSSL）没有它，登录相关功能和测试请用 Homebrew / python.org 的 Python 或在服务器上跑。

## 环境变量

| 变量 | 默认值 / 作用 |
|---|---|
| `SUBHUB_DB` | `/opt/subhub/data/subhub.db` |
| `SUBHUB_MIHOMO_API` | `http://127.0.0.1:9097` |
| `SUBHUB_MIHOMO_DIR` | `/opt/subhub/data/mihomo` |
| `SUBHUB_MIHOMO_LABEL` | `服务器`，测速点名称，显示在节点页和日志里 |
| `SUBHUB_MIHOMO_API_BACKUP` | 不设置。备用测速点的 mihomo 控制 API；主测速点连不上、或本轮所有节点都失败时改用它测，网站同步节点时也会给它下发配置 |
| `SUBHUB_MIHOMO_BACKUP_LABEL` | `备用测速点`，备用测速点名称 |
| `SUBHUB_NO_LOOP` | 设置后不启动后台检测循环（调试、演示用） |
| `SUBHUB_DOWNLOAD_DIR` | `/opt/subhub/downloads`，客户端安装包和 `manifest.json` |

## 安全

- 订阅链接等同于账号凭证，泄露后在「我的订阅」重置即可。
- 密码用 scrypt 加盐哈希；登录失败次数过多会限流 10 分钟；会话 Cookie 为 `Secure` + `SameSite=Strict`。
- 数据库（含节点凭据和 SMTP 授权码）以 `600` 权限放在 `/opt/subhub/data`，服务以无登录权限的 `subhub` 用户运行。
- 不要在仓库、页面、订阅内容或邮件里写出源站 IP。
- 测速延迟是服务器到节点的结果，不代表你本地到节点的延迟。

## 许可

本项目的代码以 [MIT 协议](LICENSE) 开源。随仓库分发的第三方文件保留各自的授权，不受 MIT 协议覆盖：

- `app/static/vendor/gsap.min.js`、`ScrollTrigger.min.js`：GSAP 3.12.5，按 GreenSock 的 [Standard License](https://gsap.com/community/standard-license/) 免费使用和分发。
- `app/static/fonts/noto-serif-sc-black.woff2`：思源宋体（Noto Serif SC）的子集，SIL Open Font License 1.1，全文见 `app/static/fonts/OFL.txt`。
