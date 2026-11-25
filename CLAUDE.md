# proxy-holder（SubHub 订阅中心）

节点聚合 + mihomo 测速告警 + 多用户在线覆写规则的订阅网站。对外品牌名是 **Babel Host**（图标是巴别塔，`app/static/favicon.svg`）；代码、服务名、路径里的 `subhub` 是内部名，不改。功能、部署和覆写语法见 README.md。
真实域名、服务器、账号等私有信息在 **CLAUDE.local.md**（不进仓库）。

## 工作流（必须遵守）

- **改代码一律走 PR**：从最新 `main` 开分支（`feat/…`、`fix/…`、`chore/…`）→ 提交 → `gh pr create` → CI 通过后由用户合并。不要直接推 `main`。
- **发布只走 GitHub Actions**：合并到 `main` 后，`.github/workflows/deploy.yml` 自动跑测试并通过 SSH 发布到服务器（只在 `app/**`、`requirements.txt`、`deploy/remote-deploy.sh`、`deploy.yml` 变动时触发；也可在 Actions 页手动 `workflow_dispatch`）。
  不要再手动 rsync 代码到服务器，除非线上故障需要紧急处理且用户同意。
- 发布流程：`remote-deploy.sh prepare` 快照当前版本 → rsync `app/` → `activate` 装依赖、`py_compile`、重启 `subhub`、健康检查；失败自动回滚到快照。
- 发布只覆盖 `/opt/subhub/app` 和 `requirements.txt`。nginx、systemd 单元、证书、防火墙、mihomo 二进制、数据库不在发布范围，需要改时在 PR 描述里写清楚手动步骤并征得用户同意后用管理员 SSH 处理。
- 线上站点在 Cloudflare 后面，用来隐藏源站 IP（做法见 README「放在 Cloudflare 后面」）。不要在仓库、页面、订阅内容或邮件里写出源站 IP，也不要让订阅站和节点共用服务器或域名。应用拿到的 Host 由 nginx 固定，客户端 IP 来自 `CF-Connecting-IP`。

## 脱敏规则（仓库是私有的，但仍按可公开的标准维护）

- 仓库里不能出现真实域名、服务器 IP、节点凭据、订阅 token、邮箱、SMTP 授权码。用 `example.com`、`203.0.113.x` / `198.51.100.x` 之类的占位符。
- 真实配置放在 `local/`（已 gitignore）：`local/admin-rules.yaml` 是管理员账号线上规则的副本，`local/nginx-subhub.live.conf` 是线上 nginx 配置。
- CI 会用 `SENSITIVE_STRINGS` secret 扫描私有字符串，命中即失败。

## 目录

- `app/main.py` 路由与 API（FastAPI）；`app/engine.py` 订阅拉取、测速循环、告警；`app/subgen.py` 订阅生成与覆写合并；`app/links.py` 分享链接解析；`app/db.py` SQLite（含简单迁移）；`app/mailer.py` SMTP；`app/manage.py` 创建管理员。
- `app/static/` 原生 JS 前端，无构建步骤。`/` 是展示首页（`home.html/css/js`，动效用 `vendor/` 里固定版本的 GSAP + ScrollTrigger），控制台在 `/app`（`index.html` + `app.js`）。改了 `app.js` / `style.css` 要同步把 `index.html` 里的 `?v=N` 加一，改了 `home.css` / `home.js` 同样要把 `home.html` 里的 `?v=N` 加一，避免浏览器缓存。
- 首页配色、字体、圆角沿用控制台 `style.css` 的 `:root` token，两边改色要一起改。
- 首页大标题（`.hero-title` / `.sec-title` / `.cta-title`）用思源宋体 Black，`app/static/fonts/` 里只放了这些标题用到的字。改了标题文案要跑 `python3 scripts/build_display_font.py`，再把 `home.css` 和 `home.html` 里字体 URL 的 `?v=N` 一起加一（`tests/test_display_font.py` 会检查）。正文和控制台继续用系统字体。
- `app/agent/babel.sh` 是服务器代理的安装脚本兼 `babel` 命令（`/install.sh` 返回它，`__BABEL_BASE__` 换成站点地址）。改它要过 `shellcheck`，用 `tests/agent/e2e.sh <镜像>` 在容器里实测（CI 在 PR 上对 8 个发行版跑一遍）；行为变了就把 `AGENT_VERSION` 加一，已装的服务器 `sudo babel update` 才会提示更新。服务器版配置只能监听 127.0.0.1。
- `deploy/agent-assets.py` 把 mihomo、geo 数据、zashboard 放进下载目录（国内服务器连不上 GitHub）。不在自动发布范围内，升级 mihomo 版本时征得用户同意后在服务器上手动运行。
- `deploy/` 部署文件；`examples/` 覆写示例；`scripts/` 开发用脚本；`tests/` pytest。

## 开发与验证

- 本机 Python 是 3.9 且缺 `hashlib.scrypt`，测试在服务器的 venv（Python 3.13）或 CI 里跑：`pytest -q tests`。
- 改订阅生成 / 规则相关逻辑时，除了单测，用 `mihomo -t` 校验生成的配置；需要验证实际分流时，在服务器上起一个临时 mihomo（mixed-port 17890）走代理发请求，看日志里的 `match ... using ...`，测完杀掉进程、删临时目录。
- 看 UI 时不要碰线上数据：把数据库 `.backup` 到临时目录，起一个 `SUBHUB_NO_LOOP=1`、`SUBHUB_MIHOMO_API` 指向无效地址、`SUBHUB_MIHOMO_DIR` 指向临时目录的演示实例（127.0.0.1:8101），通过 SSH 隧道在本机 localhost 打开，测完清理。
- 界面文案用中文；设计 token 在 `style.css` 的 `:root`，深色模式跟随系统，注意对比度（WCAG AA）。

## 产品约定（用户已确认）

- 管理员账号的规则是「AI 走住宅 IP + WebRTC 防泄露」那套（见 `local/admin-rules.yaml`），其他用户保持默认规则，不要把住宅规则设为全局默认。
- 「✈️ 前置中转」是 `select`（手动选），默认是排序第一的节点。
- 管理员订阅用 `keep-proxy-groups` 只保留「✈️ 前置中转」「🏠 静态住宅IP」两个组。
- 新用户默认没有节点：管理员按来源或单个节点分配（`node_grants`），用户也能在「我的节点」添加自己的订阅（`sources.owner_id`，只进自己的订阅，服务器不测速，拉取时禁止内网地址）。
- 住宅 IP 只给管理员：来源标「仅管理员」（`admin_only`），生成订阅时强制排除，不能分配给普通用户。
- 生成订阅时给支持 UDP 的协议默认 `udp: true`（否则 mihomo 会让 UDP 静默直连，造成 WebRTC 泄露）。
