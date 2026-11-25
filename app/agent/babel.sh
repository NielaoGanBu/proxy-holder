#!/usr/bin/env bash
# Babel Host 服务器代理（babel 命令）
#
# 在 Linux 服务器上跑 mihomo，用你账号的订阅和分流规则，代理端口只监听 127.0.0.1。
# 每 5 分钟向 Babel Host 报一次状态，每小时同步一次订阅。
#
# 安装（安装码在网页「我的服务器」里生成，15 分钟内有效）：
#   curl -fsSL https://<站点>/install.sh | sudo bash -s -- --code XXXX-XXXX
#
# 支持用 systemd 的发行版：Debian / Ubuntu / RHEL 系（Rocky、Alma、CentOS Stream）/ Fedora / Arch / openSUSE，
# CPU 架构 x86_64、arm64、armv7。
set -euo pipefail

AGENT_VERSION="0.1.0"
SERVED_BASE="__BABEL_BASE__"   # /install.sh 返回时替换成站点地址

ETC=/etc/babel
CONF=$ETC/agent.conf           # 644：站点地址、端口（不含密钥）
AUTH_FILE=$ETC/auth            # 600：给 Babel Host 的服务器令牌（curl -H @file 的格式）
CTL_FILE=$ETC/ctl              # 600：本机 mihomo 控制口的密钥
STATE=/var/lib/babel           # mihomo 的工作目录（配置、规则集、geo 数据、面板）
LIB=/usr/local/lib/babel
CORE=$LIB/mihomo
BIN=/usr/local/bin/babel
PROFILE=/etc/profile.d/babel-proxy.sh
UNITS=/etc/systemd/system
RUN_USER=babel
SYNC_EVERY=3600
NO_PROXY_LIST="localhost,127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10,.local,.internal"
DELAY_URL="https%3A%2F%2Fwww.gstatic.com%2Fgenerate_204"

PORT="" CTL_PORT="" GROUP_ENC="" BABEL_BASE="${BABEL_BASE:-}" ARCH="" HTTP_CODE=""
NODE="" DELAY=""

# ---------- output ----------

if [ -t 1 ]; then B=$'\e[1m' G=$'\e[32m' Y=$'\e[33m' R=$'\e[31m' D=$'\e[2m' N=$'\e[0m'; else B="" G="" Y="" R="" D="" N=""; fi
say() { printf '%s\n' "$*"; }
ok() { printf '%s✓%s %s\n' "$G" "$N" "$*"; }
warn() { printf '%s!%s %s\n' "$Y" "$N" "$*" >&2; }
die() { printf '%s✗%s %s\n' "$R" "$N" "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }
need_root() { [ "$(id -u)" = 0 ] || die "需要 root 权限，请在命令前加 sudo"; }

TMPD=$(mktemp -d)
trap 'rm -rf "$TMPD"' EXIT

# ---------- small helpers ----------

json_str() {
  local s=$1
  s=${s//\\/\\\\}; s=${s//\"/\\\"}; s=${s//$'\n'/ }; s=${s//$'\r'/}; s=${s//$'\t'/ }
  printf '"%s"' "$s"
}

json_unescape() { sed -e 's/\\"/"/g' -e 's#\\/#/#g' -e 's/\\\\/\\/g'; }

# json_get KEY FILE：取扁平 JSON 里 KEY 的字符串 / 数字 / 布尔值
json_get() {
  sed -nE 's/.*"'"$1"'"[[:space:]]*:[[:space:]]*("(([^"\\]|\\.)*)"|([^,}[:space:]]*)).*/\2\4/p' "$2" \
    | head -n1 | json_unescape || true
}

urlencode() { printf '%s' "$1" | od -An -v -tx1 | tr -s ' \n' ' ' | sed -e 's/ \([0-9a-f][0-9a-f]\)/%\1/g' -e 's/ //g'; }
urldecode() { local s=${1//+/ }; printf '%b' "${s//%/\\x}"; }

# fetch URL OUT [curl 参数...]：成功（2xx）返回 0，HTTP_CODE 是状态码（连不上时为 000）
fetch() {
  local url=$1 out=$2; shift 2
  HTTP_CODE=$(curl -sS -L --noproxy '*' --connect-timeout 15 --max-time 600 --retry 2 --retry-delay 2 \
    -o "$out" -w '%{http_code}' "$@" "$url" 2>"$TMPD/curl.err") || HTTP_CODE=${HTTP_CODE:-000}
  [[ $HTTP_CODE == 2* ]]
}

# api METHOD PATH [JSON]：调用 Babel Host，响应在 $TMPD/resp
api() {
  local args=(-X "$1" -H "Accept: application/json")
  [ -r "$AUTH_FILE" ] && args+=(-H "@$AUTH_FILE")
  if [ -n "${3-}" ]; then
    printf '%s' "$3" > "$TMPD/body"
    args+=(-H "Content-Type: application/json" --data-binary "@$TMPD/body")
  fi
  fetch "$BABEL_BASE$2" "$TMPD/resp" "${args[@]}"
}

api_error() {
  local d=""
  [ -s "$TMPD/resp" ] && d=$(json_get detail "$TMPD/resp")
  if [ -n "$d" ]; then printf '%s' "$d"
  elif [ "$HTTP_CODE" = 000 ]; then printf '连不上 %s：%s' "$BABEL_BASE" "$(tail -n1 "$TMPD/curl.err" 2>/dev/null)"
  else printf 'HTTP %s' "$HTTP_CODE"; fi
}

# ctl METHOD PATH [JSON]：调用本机 mihomo 控制口，响应在 $TMPD/ctl
ctl() {
  local args=(-X "$1" -H "@$CTL_FILE")
  if [ -n "${3-}" ]; then
    printf '%s' "$3" > "$TMPD/ctlbody"
    args+=(-H "Content-Type: application/json" --data-binary "@$TMPD/ctlbody")
  fi
  HTTP_CODE=$(curl -sS --noproxy '*' --max-time "${CTL_TIMEOUT:-20}" -o "$TMPD/ctl" -w '%{http_code}' "${args[@]}" \
    "http://127.0.0.1:$CTL_PORT$2" 2>/dev/null) || HTTP_CODE=${HTTP_CODE:-000}
  [[ $HTTP_CODE == 2* ]]
}

secret() { sed -n 's/^Authorization: Bearer //p' "$CTL_FILE"; }
core_active() { systemctl is-active --quiet babel-core.service; }
core_version() { "$CORE" -v 2>/dev/null | head -n1 | awk '{print $3}' || true; }
# shellcheck source=/dev/null
os_name() { (. /etc/os-release 2>/dev/null && printf '%s' "${PRETTY_NAME:-$ID}") || uname -s; }
port_busy() { have ss && ss -ltn 2>/dev/null | awk '{print $4}' | grep -Eq "[:.]$1\$"; }
ago() {
  local s=$(( $(date +%s) - $1 ))
  if [ "$s" -lt 60 ]; then printf '刚刚'
  elif [ "$s" -lt 3600 ]; then printf '%d 分钟前' $((s / 60))
  elif [ "$s" -lt 86400 ]; then printf '%d 小时前' $((s / 3600))
  else printf '%d 天前' $((s / 86400)); fi
}

load() {
  local want=$BABEL_BASE
  # shellcheck source=/dev/null
  [ -r "$CONF" ] && . "$CONF"
  [ -n "$want" ] && BABEL_BASE=$want
  [ -n "$BABEL_BASE" ] || BABEL_BASE=$SERVED_BASE
  BABEL_BASE=${BABEL_BASE%/}
  case $BABEL_BASE in http://*|https://*) ;; *) die "不知道站点地址，请用网页「我的服务器」里给的命令安装" ;; esac
  PORT=${PORT:-7890} CTL_PORT=${CTL_PORT:-9090}
}

installed() { [ -s "$AUTH_FILE" ] && [ -x "$CORE" ]; }
need_installed() { installed || die "还没有安装，安装命令在网页「我的服务器」里"; }

write_conf() {
  {
    printf '# Babel Host 服务器代理的设置，由 babel 生成。改端口请重新运行 sudo babel install --port N\n'
    printf 'BABEL_BASE=%q\nPORT=%q\nCTL_PORT=%q\nGROUP_ENC=%q\n' "$BABEL_BASE" "$PORT" "$CTL_PORT" "$GROUP_ENC"
  } > "$CONF.tmp"
  chmod 644 "$CONF.tmp"
  mv -f "$CONF.tmp" "$CONF"
}

detect_arch() {
  case $(uname -m) in
    x86_64|amd64) ARCH=amd64 ;;
    aarch64|arm64) ARCH=arm64 ;;
    armv7l|armv7*) ARCH=armv7 ;;
    *) die "暂不支持这个 CPU 架构：$(uname -m)（支持 x86_64、arm64、armv7）" ;;
  esac
}

ensure_deps() {
  local need=() pm=""
  have apt-get && pm=apt; [ -z "$pm" ] && have dnf && pm=dnf; [ -z "$pm" ] && have yum && pm=yum
  [ -z "$pm" ] && have pacman && pm=pacman; [ -z "$pm" ] && have zypper && pm=zypper
  have curl || need+=(curl ca-certificates)
  have gzip || need+=(gzip)
  have setpriv || need+=(util-linux)
  if ! have useradd; then
    case $pm in apt) need+=(passwd) ;; dnf|yum) need+=(shadow-utils) ;; *) need+=(shadow) ;; esac
  fi
  [ ${#need[@]} -eq 0 ] && return 0
  say "安装依赖：${need[*]}"
  case $pm in
    apt) DEBIAN_FRONTEND=noninteractive apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${need[@]}" >/dev/null ;;
    dnf) dnf install -y -q "${need[@]}" ;;
    yum) yum install -y -q "${need[@]}" ;;
    pacman) pacman -S --noconfirm --needed "${need[@]}" >/dev/null ;;   # 不加 -y：Arch 上只同步数据库会造成部分升级
    zypper) zypper -n -q install "${need[@]}" ;;
    *) die "找不到包管理器，请先手动安装：${need[*]}" ;;
  esac
}

write_units() {
  cat > "$UNITS/babel-core.service" <<EOF
[Unit]
Description=Babel Host proxy core (mihomo)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$RUN_USER
Group=$RUN_USER
ExecStart=$CORE -d $STATE -f $STATE/config.yaml
Restart=on-failure
RestartSec=5
LimitNOFILE=65535
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$STATE
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
LockPersonality=yes

[Install]
WantedBy=multi-user.target
EOF
  cat > "$UNITS/babel-agent.service" <<EOF
[Unit]
Description=Babel Host agent: sync the subscription and report status
After=network-online.target babel-core.service
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=$BIN tick
EOF
  cat > "$UNITS/babel-agent.timer" <<EOF
[Unit]
Description=Run the Babel Host agent every 5 minutes

[Timer]
OnBootSec=1min
OnUnitActiveSec=5min
RandomizedDelaySec=30

[Install]
WantedBy=timers.target
EOF
  systemctl daemon-reload
}

# 拿到 401 说明网页上移除了这台服务器或账号被停用：停掉代理，不再同步
revoked() {
  systemctl disable --now babel-agent.timer babel-core.service >/dev/null 2>&1 || true
  rm -f "$PROFILE"
  die "这台服务器已在网页上被移除（或账号已停用），代理已停止。要重新使用，在「我的服务器」里生成安装码再装一次。"
}

reload_core() {
  core_active || return 0
  ctl PUT "/configs?force=true" "{\"path\":$(json_str "$STATE/config.yaml")}" || systemctl restart babel-core.service
}

wait_core() {
  local i
  for i in $(seq 1 30); do
    ctl GET /version && return 0
    sleep 1
  done
  return 1
}

# mihomo 第一次启动、面板目录为空时会自己下载面板；它的控制口比配置先起来，
# 这时调 /upgrade/ui 拿到的是还没有地址的默认下载器，所以先等它自己下完，不行再手动触发
ensure_ui() {
  local i
  for i in $(seq 1 45); do
    [ -f "$STATE/ui/index.html" ] && return 0
    sleep 1
  done
  CTL_TIMEOUT=180 ctl POST /upgrade/ui && [ -f "$STATE/ui/index.html" ] && return 0
  warn "面板文件下载失败（$(json_get message "$TMPD/ctl")），之后运行 sudo babel update 再试"
}

current_node() {
  local name i now
  NODE="" DELAY=""
  [ -n "$GROUP_ENC" ] && core_active || return 0
  name=$(urldecode "$GROUP_ENC")
  for i in 1 2 3 4 5; do
    ctl GET "/proxies/$(urlencode "$name")" || return 0
    now=$(json_get now "$TMPD/ctl")
    [ -n "$now" ] || break
    name=$now
  done
  NODE=$name
  if ctl GET "/proxies/$GROUP_ENC/delay?timeout=5000&url=$DELAY_URL"; then DELAY=$(json_get delay "$TMPD/ctl"); fi
}

# ---------- commands ----------

cmd_sync() {
  need_root; load; need_installed
  local new=$STATE/config.new out group
  if ! fetch "$BABEL_BASE/api/agent/config?port=$PORT" "$TMPD/config" -H "@$AUTH_FILE" -D "$TMPD/hdr"; then
    [ "$HTTP_CODE" = 401 ] && revoked
    cp -f "$TMPD/config" "$TMPD/resp" 2>/dev/null || true
    die "拉取配置失败：$(api_error)"
  fi
  group=$(sed -n 's/^[Xx]-[Bb]abel-[Gg]roup:[[:space:]]*//p' "$TMPD/hdr" | tr -d '\r' | tail -n1)
  {
    cat "$TMPD/config"
    printf '\n# 以下两行由本机 babel 追加，密钥不会上传\nexternal-controller: 127.0.0.1:%s\nsecret: %s\n' \
      "$CTL_PORT" "$(json_str "$(secret)")"
  } > "$new"
  chown "$RUN_USER:$RUN_USER" "$new"
  chmod 600 "$new"
  # setpriv 只换身份不走 PAM：runuser 会在一些发行版上给 babel 开一个 systemd --user 会话，之后删不掉用户
  if ! out=$(cd "$STATE" && setpriv --reuid="$RUN_USER" --regid="$RUN_USER" --init-groups -- \
      "$CORE" -t -d "$STATE" -f "$new" 2>&1); then
    rm -f "$new"
    die "新配置没通过 mihomo 校验，继续用旧配置：$(printf '%s' "$out" | tail -n3)"
  fi
  if cmp -s "$new" "$STATE/config.yaml"; then
    rm -f "$new"
  else
    mv -f "$new" "$STATE/config.yaml"
    reload_core
  fi
  if [ "$group" != "$GROUP_ENC" ]; then GROUP_ENC=$group; write_conf; fi
  date +%s > "$STATE/last_sync"
}

cmd_beat() {
  need_root; load; need_installed
  local active=false env=false delay=null body
  core_active && active=true
  [ -f "$PROFILE" ] && env=true
  current_node
  [[ $DELAY =~ ^[0-9]+$ ]] && delay=$DELAY
  body=$(printf '{"hostname":%s,"os":%s,"arch":%s,"kernel":%s,"agent":%s,"core":%s,"group":%s,"node":%s,"core_active":%s,"proxy_env":%s,"port":%s,"delay":%s}' \
    "$(json_str "$(uname -n)")" "$(json_str "$(os_name)")" "$(json_str "$(uname -m)")" "$(json_str "$(uname -r)")" \
    "$(json_str "$AGENT_VERSION")" "$(json_str "$(core_version)")" "$(json_str "$(urldecode "$GROUP_ENC")")" \
    "$(json_str "$NODE")" "$active" "$env" "$PORT" "$delay")
  if ! api POST /api/agent/beat "$body"; then
    [ "$HTTP_CODE" = 401 ] && revoked
    die "上报状态失败：$(api_error)"
  fi
  json_get agent_latest "$TMPD/resp" > "$STATE/agent_latest" || true
}

cmd_tick() {
  need_root; load; need_installed
  local last
  last=$(cat "$STATE/last_sync" 2>/dev/null || echo 0)
  if [ $(( $(date +%s) - last )) -ge "$SYNC_EVERY" ]; then (cmd_sync) || warn "同步订阅失败，稍后重试"; fi
  cmd_beat
}

cmd_install() {
  local code="" port="" ctl_port="" turn_on=0
  while [ $# -gt 0 ]; do
    case $1 in
      --code) code=${2-}; shift 2 ;;
      --code=*) code=${1#*=}; shift ;;
      --port) port=${2-}; shift 2 ;;
      --port=*) port=${1#*=}; shift ;;
      --ctl-port) ctl_port=${2-}; shift 2 ;;
      --ctl-port=*) ctl_port=${1#*=}; shift ;;
      --on) turn_on=1; shift ;;
      *) die "不认识的参数：$1（可用：--code、--port、--ctl-port、--on）" ;;
    esac
  done
  need_root
  [ -d /run/systemd/system ] || die "这台机器不是用 systemd 启动的。目前只支持 systemd 的发行版：Debian、Ubuntu、RHEL 系、Fedora、Arch、openSUSE。"
  detect_arch
  ensure_deps
  load
  local was_installed=0 was_active=0
  installed && was_installed=1
  core_active && was_active=1
  PORT=${port:-$PORT} CTL_PORT=${ctl_port:-$CTL_PORT}
  for p in "$PORT" "$CTL_PORT"; do
    [[ $p =~ ^[0-9]+$ ]] && [ "$p" -ge 1024 ] && [ "$p" -le 65535 ] || die "端口要在 1024 到 65535 之间：$p"
  done
  [ "$PORT" != "$CTL_PORT" ] || die "代理端口和控制端口不能相同"
  if [ "$was_active" = 0 ]; then
    port_busy "$PORT" && die "端口 $PORT 已被占用，换一个：加上 --port 17890"
    port_busy "$CTL_PORT" && die "端口 $CTL_PORT 已被占用，换一个：加上 --ctl-port 19090"
  fi
  if [ "$was_installed" = 0 ] && [ -z "$code" ]; then
    die "缺少安装码。在网页「我的服务器」点「添加服务器」，复制那里给的整条命令。"
  fi

  say "${B}Babel Host 服务器代理 v$AGENT_VERSION${N} ${D}· $(os_name) · $ARCH${N}"
  api GET "/api/agent/assets?arch=$ARCH" || die "获取内核信息失败：$(api_error)"
  local core_url core_sha core_ver
  core_url=$(json_get core_url "$TMPD/resp") core_sha=$(json_get core_sha256 "$TMPD/resp")
  core_ver=$(json_get core_version "$TMPD/resp")
  [ -n "$core_url" ] || die "站点还没有准备 $ARCH 架构的 mihomo，请联系管理员（在服务器上运行 deploy/agent-assets.py）"

  install -d -m 755 "$ETC" "$LIB"
  if ! id "$RUN_USER" >/dev/null 2>&1; then
    local grp=(--user-group)
    getent group "$RUN_USER" >/dev/null 2>&1 && grp=(-g "$RUN_USER")
    useradd --system "${grp[@]}" --home-dir "$STATE" --no-create-home \
      --shell "$(command -v nologin || echo /usr/sbin/nologin)" "$RUN_USER"
  fi
  install -d -m 750 -o "$RUN_USER" -g "$RUN_USER" "$STATE"

  if [ ! -x "$CORE" ] || [ "$(core_version)" != "$core_ver" ]; then
    say "下载 mihomo $core_ver …"
    fetch "$core_url" "$TMPD/core.gz" || die "下载 mihomo 失败：$(api_error)"
    [ "$(sha256sum "$TMPD/core.gz" | awk '{print $1}')" = "$core_sha" ] || die "mihomo 文件校验失败（sha256 不一致），已停止"
    gzip -dc "$TMPD/core.gz" > "$TMPD/core" || die "解压 mihomo 失败"
    install -m 755 "$TMPD/core" "$CORE.new"
    "$CORE.new" -v >/dev/null 2>&1 || { rm -f "$CORE.new"; die "下载的 mihomo 在这台机器上跑不起来"; }
    mv -f "$CORE.new" "$CORE"
    ok "mihomo $(core_version)"
  fi

  # 自己也装一份到 /usr/local/bin/babel（先写临时文件再改名，正在运行的旧脚本不受影响）
  fetch "$BABEL_BASE/install.sh" "$TMPD/babel.sh" || die "下载 babel 命令失败：$(api_error)"
  bash -n "$TMPD/babel.sh" || die "下载的 babel 命令不完整，请重试"
  install -m 755 "$TMPD/babel.sh" "$BIN.new"
  mv -f "$BIN.new" "$BIN"

  if [ ! -s "$CTL_FILE" ]; then
    (umask 077; printf 'Authorization: Bearer %s\n' "$(od -An -tx1 -N16 /dev/urandom | tr -d ' \n')" > "$CTL_FILE")
  fi
  # 给了安装码就重新登记（比如网页上移除后重装），否则沿用已有的令牌
  if [ -n "$code" ]; then
    local body token
    body=$(printf '{"code":%s,"hostname":%s,"os":%s,"arch":%s,"kernel":%s,"agent":%s,"port":%s}' \
      "$(json_str "$code")" "$(json_str "$(uname -n)")" "$(json_str "$(os_name)")" "$(json_str "$(uname -m)")" \
      "$(json_str "$(uname -r)")" "$(json_str "$AGENT_VERSION")" "$PORT")
    api POST /api/agent/enroll "$body" || die "$(api_error)"
    token=$(json_get token "$TMPD/resp")
    [ -n "$token" ] || die "站点没有返回令牌，请重试"
    (umask 077; printf 'Authorization: Bearer %s\n' "$token" > "$AUTH_FILE")
    ok "已登记到账号，名称：$(json_get name "$TMPD/resp")"
  fi
  write_conf
  write_units

  say "同步订阅并校验配置（第一次要下载 geo 数据，稍等）…"
  (cmd_sync) || die "同步失败。修好问题后重新运行 sudo babel install 即可，不需要新的安装码。"
  load
  if [ "$was_active" = 1 ]; then systemctl restart babel-core.service; fi
  systemctl enable --now babel-core.service babel-agent.timer >/dev/null 2>&1
  wait_core || die "mihomo 没有启动，查看日志：journalctl -u babel-core -n 50"
  ok "代理已启动：127.0.0.1:$PORT（HTTP 和 SOCKS5 共用）"
  ensure_ui
  cmd_beat >/dev/null 2>&1 || warn "上报状态失败，5 分钟后会自动重试"
  [ "$turn_on" = 1 ] && cmd_on

  say ""
  say "${B}常用命令${N}"
  [ "$turn_on" = 1 ] || say "  sudo babel on          让之后登录的 shell 都走代理"
  say "  curl -x http://127.0.0.1:$PORT https://example.com   只让一条命令走代理"
  say "  babel status           查看状态"
  say "  sudo babel use         查看 / 切换节点"
  say "  sudo babel panel       打开网页面板的方法"
  say "  babel help             全部命令"
  say "网页「我的服务器」里能看到这台机器。"
}

cmd_on() {
  need_root; load; need_installed
  cat > "$PROFILE" <<EOF
# Babel Host：让登录 shell 走本机代理。关闭：sudo babel off
export http_proxy=http://127.0.0.1:$PORT https_proxy=http://127.0.0.1:$PORT all_proxy=socks5h://127.0.0.1:$PORT
export HTTP_PROXY=\$http_proxy HTTPS_PROXY=\$https_proxy ALL_PROXY=\$all_proxy
export no_proxy=$NO_PROXY_LIST NO_PROXY=$NO_PROXY_LIST
EOF
  chmod 644 "$PROFILE"
  ok "已开启：之后登录的 shell 都会走代理（按你的分流规则，国内站点仍然直连）。"
  say "  当前这个 shell 也要生效：source $PROFILE"
  say "  sudo 会清掉代理变量，需要时用 sudo -E，例如 sudo -E apt update"
}

cmd_off() {
  need_root
  rm -f "$PROFILE"
  ok "已关闭，之后登录的 shell 不再走代理。"
  say "  当前这个 shell 里还留着代理变量，清掉：unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY no_proxy NO_PROXY"
}

cmd_status() {
  load; need_installed
  local state ver
  state=$(systemctl is-active babel-core.service 2>/dev/null || true)
  ver=$(core_version)
  say "${B}Babel Host 服务器代理${N} v$AGENT_VERSION ${D}· $BABEL_BASE${N}"
  if [ "$state" = active ]; then say "  内核      ${G}运行中${N}（mihomo $ver）"; else say "  内核      ${R}${state:-未运行}${N}（查看日志：babel logs）"; fi
  say "  代理端口  127.0.0.1:$PORT（HTTP 和 SOCKS5 共用）"
  if [ -f "$PROFILE" ]; then say "  系统代理  ${G}已开启${N}（登录 shell 自动走代理）"; else say "  系统代理  未开启（sudo babel on 开启）"; fi
  if [ "$(id -u)" != 0 ]; then say "  ${D}用 sudo babel status 可以看到当前节点和同步时间${N}"; return 0; fi
  current_node
  [ -n "$NODE" ] && say "  当前节点  $(urldecode "$GROUP_ENC") → $NODE${DELAY:+，延迟 $DELAY ms}"
  [ -s "$STATE/last_sync" ] && say "  上次同步  $(ago "$(cat "$STATE/last_sync")")（每小时一次，立即同步：sudo babel sync）"
  local latest
  latest=$(cat "$STATE/agent_latest" 2>/dev/null || true)
  if [ -n "$latest" ] && [ "$latest" != "$AGENT_VERSION" ]; then say "  ${Y}有新版本 $latest${N}，更新：sudo babel update"; fi
}

cmd_use() {
  need_root; load; need_installed
  core_active || die "内核没有运行，先看看 babel logs"
  [ -n "$GROUP_ENC" ] || die "还不知道要切换哪个代理组，先运行 sudo babel sync"
  local group cur list target
  group=$(urldecode "$GROUP_ENC")
  ctl GET "/proxies/$GROUP_ENC" || die "读取代理组「$group」失败"
  cur=$(json_get now "$TMPD/ctl")
  list=$(sed -nE 's/.*"all":\[([^]]*)\].*/\1/p' "$TMPD/ctl" | sed -e 's/^"//' -e 's/"$//' -e 's/","/\n/g' | json_unescape)
  if [ $# -eq 0 ]; then
    say "${B}$group${N}（* 是当前选择）"
    local i=0 n
    while IFS= read -r n; do
      i=$((i + 1))
      if [ "$n" = "$cur" ]; then printf '  %s%3d *%s %s\n' "$G" "$i" "$N" "$n"; else printf '  %3d   %s\n' "$i" "$n"; fi
    done <<< "$list"
    say "切换：sudo babel use <序号或名称>"
    return 0
  fi
  target=$*
  if [[ $target =~ ^[0-9]+$ ]]; then target=$(sed -n "${target}p" <<< "$list"); fi
  grep -Fxq -- "$target" <<< "$list" || die "「$group」里没有：$*"
  ctl PUT "/proxies/$GROUP_ENC" "{\"name\":$(json_str "$target")}" || die "切换失败：$(json_get message "$TMPD/ctl")"
  ok "「$group」已切换到 $target"
}

cmd_test() {
  load; need_installed
  local r ip
  r=$(curl -sS --noproxy '' -x "http://127.0.0.1:$PORT" --max-time 15 -o /dev/null -w '%{http_code} %{time_total}' \
    https://www.gstatic.com/generate_204 2>&1) || die "通过代理访问失败：$r"
  ip=$(curl -sS --noproxy '' -x "http://127.0.0.1:$PORT" --max-time 15 https://api.ipify.org 2>/dev/null || true)
  ok "代理可用：HTTP ${r% *}，耗时 $(awk '{printf "%.2f", $2}' <<< "$r") 秒${ip:+，出口 IP $ip}"
}

cmd_panel() {
  need_root; load; need_installed
  local host=${SSH_CONNECTION:-} user=${SUDO_USER:-root}
  host=$(awk '{print $3}' <<< "$host")
  say "${B}本机面板${N}只监听 127.0.0.1:$CTL_PORT，不对公网开放，用 SSH 隧道打开："
  say "  1. 在你自己的电脑上运行（窗口保持开着）："
  say "     ssh -N -L 19090:127.0.0.1:$CTL_PORT $user@${host:-这台服务器}"
  say "  2. 浏览器打开："
  say "     http://127.0.0.1:19090/ui/#/setup?hostname=127.0.0.1&port=19090&secret=$(secret)&disableUpgradeCore=1&disableTunMode=1"
  say "  面板密钥（Secret）：$(secret)"
  [ -f "$STATE/ui/index.html" ] || warn "面板文件还没下载好，运行 sudo babel update 再试"
}

cmd_logs() {
  local args=(-u babel-core.service -u babel-agent.service --no-pager -n 100)
  [ "${1-}" = "-f" ] && args+=(-f)
  journalctl "${args[@]}"
}

cmd_restart() { need_root; systemctl restart babel-core.service; ok "已重启"; }

cmd_update() {
  need_root; load; need_installed
  fetch "$BABEL_BASE/install.sh" "$TMPD/babel.sh" || die "下载新版本失败：$(api_error)"
  bash -n "$TMPD/babel.sh" || die "下载的脚本不完整，请重试"
  install -m 755 "$TMPD/babel.sh" "$BIN.new"
  mv -f "$BIN.new" "$BIN"
  rm -rf "$TMPD"
  exec "$BIN" install
}

cmd_uninstall() {
  need_root; load
  if [ "${1-}" != "-y" ]; then
    local ans=""
    printf '卸载后这台服务器不再走代理，网页上的记录也会删除。继续？[y/N] '
    read -r ans < /dev/tty || true
    [[ $ans =~ ^[Yy] ]] || { say "已取消"; return 0; }
  fi
  systemctl disable --now babel-agent.timer babel-core.service >/dev/null 2>&1 || true
  if [ -s "$AUTH_FILE" ]; then api POST /api/agent/leave >/dev/null 2>&1 || warn "没能通知站点，去网页上手动移除这台服务器"; fi
  rm -f "$UNITS/babel-core.service" "$UNITS/babel-agent.service" "$UNITS/babel-agent.timer" "$PROFILE"
  systemctl daemon-reload
  rm -rf "$ETC" "$STATE" "$LIB"
  if id "$RUN_USER" >/dev/null 2>&1; then
    local err
    err=$(userdel "$RUN_USER" 2>&1) || warn "没能删除用户 $RUN_USER：$err"
  fi
  rm -f "$BIN"
  ok "已卸载。当前 shell 里如果还有代理变量：unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY"
}

cmd_help() {
  cat <<EOF
Babel Host 服务器代理 v$AGENT_VERSION

用法：babel <命令>

  status            查看状态（加 sudo 能看到当前节点）
  on / off          让之后登录的 shell 走 / 不走代理（需要 sudo）
  use [序号|名称]   查看 / 切换节点（需要 sudo）
  test              通过代理访问一次，看出口 IP
  panel             打开网页面板的方法（需要 sudo）
  sync              立即同步订阅（需要 sudo，平时每小时自动一次）
  logs [-f]         查看日志
  restart           重启内核（需要 sudo）
  update            更新 babel 和 mihomo（需要 sudo）
  install           重新安装 / 修复，可加 --port N --ctl-port N（需要 sudo）
  uninstall [-y]    卸载（需要 sudo）

代理端口 127.0.0.1:${PORT:-7890}，HTTP 和 SOCKS5 共用。只让一条命令走代理：
  curl -x http://127.0.0.1:${PORT:-7890} https://example.com
EOF
}

main() {
  local cmd=${1-help}
  case $cmd in
    -h|--help|-v|--version) shift ;;
    -*) cmd=install ;;   # curl … | sudo bash -s -- --code XXXX：没写命令时就是安装
    *) if [ $# -gt 0 ]; then shift; fi ;;
  esac
  case $cmd in
    install) cmd_install "$@" ;;
    status|st) cmd_status ;;
    on) cmd_on ;;
    off) cmd_off ;;
    use|node) cmd_use "$@" ;;
    test) cmd_test ;;
    panel|ui) cmd_panel ;;
    sync) cmd_sync && ok "已同步" ;;
    tick) cmd_tick ;;
    beat) cmd_beat ;;
    logs|log) cmd_logs "$@" ;;
    restart) cmd_restart ;;
    update|upgrade) cmd_update ;;
    uninstall|remove) cmd_uninstall "$@" ;;
    help|-h|--help)
      # shellcheck source=/dev/null
      if [ -r "$CONF" ]; then . "$CONF"; fi
      cmd_help ;;
    version|-v|--version) say "$AGENT_VERSION" ;;
    *) die "不认识的命令：$cmd（babel help 查看全部命令）" ;;
  esac
}

main "$@"; exit $?
