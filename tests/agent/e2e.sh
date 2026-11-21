#!/usr/bin/env bash
# End-to-end test of the server agent on one Linux distribution.
#
# Starts SubHub with a throwaway database, boots IMAGE with systemd in a privileged container, installs
# app/agent/babel.sh in it with a one-time code, checks the proxy, the heartbeat and the local panel, then
# uninstalls. Used by CI (see .github/workflows/ci.yml); runs on a laptop with Docker too:
#
#   E2E_ARCH=arm64 E2E_HOST_IP=192.168.65.254 E2E_BIND=127.0.0.1 bash tests/agent/e2e.sh fedora:latest
#
# E2E_HOST_IP is the host address as seen from containers (docker0 on Linux, 192.168.65.254 on Docker Desktop),
# E2E_BIND where SubHub listens. E2E_PYTHON defaults to python3 and needs requirements.txt installed.
set -euo pipefail

IMAGE=${1:?usage: e2e.sh IMAGE}
ARCH=${E2E_ARCH:-amd64}
HOST_IP=${E2E_HOST_IP:-172.17.0.1}
BIND=${E2E_BIND:-$HOST_IP}
PORT=${E2E_PORT:-8101}
PY=${E2E_PYTHON:-python3}
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
WORK=${E2E_WORK:-$(mktemp -d)}
NAME=babel-e2e-$$
BASE=http://$HOST_IP:$PORT
APP_PID=""

step() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
fail() { printf '\033[31mFAIL: %s\033[0m\n' "$*" >&2; exit 1; }
in_box() { docker exec "$NAME" bash -c "$1"; }
sql() { "$PY" -c 'import sqlite3, sys; print("\n".join("|".join("" if v is None else str(v) for v in r) for r in sqlite3.connect(sys.argv[1]).execute(sys.argv[2])))' "$WORK/subhub.db" "$1"; }

cleanup() {
  local rc=$?
  if [ $rc -ne 0 ] && docker inspect "$NAME" >/dev/null 2>&1; then
    echo "---- container journal (babel) ----"
    docker exec "$NAME" journalctl -u babel-core -u babel-agent --no-pager -n 80 2>/dev/null || true
    echo "---- subhub log ----"
    tail -n 40 "$WORK/app.log" 2>/dev/null || true
  fi
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  [ -n "$APP_PID" ] && kill "$APP_PID" 2>/dev/null || true
  exit $rc
}
trap cleanup EXIT

step "agent assets ($ARCH)"
"$PY" "$ROOT/deploy/agent-assets.py" "$WORK/dl" --arch "$ARCH"

step "start SubHub on $BIND:$PORT"
rm -f "$WORK"/subhub.db*
export SUBHUB_DB=$WORK/subhub.db SUBHUB_NO_LOOP=1 SUBHUB_DOWNLOAD_DIR=$WORK/dl SUBHUB_BASE_URL=$BASE \
  SUBHUB_MIHOMO_API=http://127.0.0.1:1 SUBHUB_MIHOMO_DIR=$WORK/mihomo
(cd "$ROOT/app" && exec "$PY" -m uvicorn main:app --host "$BIND" --port "$PORT" --log-level warning) > "$WORK/app.log" 2>&1 &
APP_PID=$!
for _ in $(seq 1 30); do curl -fsS "http://$BIND:$PORT/api/agent/assets" >/dev/null 2>&1 && break; sleep 1; done
CODE=$(cd "$ROOT/app" && "$PY" - <<'EOF'
import time, db, main
now = int(time.time())
uid = db.x("insert into users(username,pw_hash,is_admin,enabled,token,created_at) values('e2e','x',0,1,?,?)", (db.new_token(), now))
code = main._server_code()
db.x("insert into server_codes(user_id,code_hash,expires_at,created_at) values(?,?,?,?)",
     (uid, main._code_hash("server", code), now + 900, now))
print(main.fmt_invite(code))
EOF
)

step "boot $IMAGE with systemd"
# pacman 7 downloads in a seccomp sandbox that docker build cannot set up, hence --disable-sandbox
docker build --progress=plain -t "$NAME" - > "$WORK/build.log" 2>&1 <<EOF || { tail -n 60 "$WORK/build.log"; fail "building the $IMAGE image failed"; }
FROM $IMAGE
RUN if command -v apt-get >/dev/null; then apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq systemd iproute2 >/dev/null; \
    elif command -v dnf >/dev/null; then dnf install -y -q systemd iproute procps-ng; \
    elif command -v pacman >/dev/null; then pacman --disable-sandbox -Syu --noconfirm --needed systemd iproute2 >/dev/null; \
    elif command -v zypper >/dev/null; then zypper -n -q install systemd iproute2; fi
CMD ["/usr/lib/systemd/systemd"]
EOF
docker run -d --name "$NAME" --privileged --cgroupns=host -v /sys/fs/cgroup:/sys/fs/cgroup:rw "$NAME" > /dev/null
for _ in $(seq 1 60); do
  state=$(docker exec "$NAME" systemctl is-system-running 2>/dev/null || true)
  case $state in running|degraded) break ;; esac
  sleep 2
done
echo "systemd: $state"
docker cp "$ROOT/app/agent/babel.sh" "$NAME:/root/babel.sh"

step "install"
in_box "BABEL_BASE=$BASE bash /root/babel.sh --code $CODE --on" 2>&1 | tee "$WORK/install.log"
if grep -q '^!' "$WORK/install.log"; then fail "the installer printed warnings"; fi

step "checks"
in_box "babel status"
in_box "babel test"
nodes=$(in_box "babel use")
echo "$nodes"
grep -q '节点选择' <<< "$nodes" || fail "babel use does not list the main group"
[ "$(in_box "bash -lc 'curl -sS -o /dev/null -w %{http_code} https://www.gstatic.com/generate_204'")" = 204 ] \
  || fail "a login shell does not get through the proxy"
listeners=$(in_box "ss -ltnH 2>/dev/null || ss -ltn" | awk '{print $4}' | grep -E ':(7890|9090)$' || true)
echo "listeners: $(echo "$listeners" | tr '\n' ' ')"
[ "$(echo "$listeners" | grep -c .)" -ge 2 ] || fail "proxy or controller not listening"
if echo "$listeners" | grep -v '^127\.0\.0\.1:' | grep -q .; then fail "something listens beyond 127.0.0.1"; fi
in_box "stat -c '%a %U' /var/lib/babel/config.yaml /etc/babel/auth /etc/babel/ctl"
[ "$(in_box "stat -c %a /var/lib/babel/config.yaml")" = 600 ] || fail "config.yaml is readable by others"
in_box "test -f /var/lib/babel/ui/index.html" || fail "the panel was not downloaded"
in_box "babel update" > "$WORK/update.log" 2>&1 || { cat "$WORK/update.log"; fail "babel update failed"; }
in_box "echo 0 > /var/lib/babel/last_sync && systemctl start babel-agent.service" || fail "the timer job failed"
row=$(sql "select json_extract(info,'\$.core_active'), json_extract(info,'\$.proxy_env'), json_extract(info,'\$.agent'), json_extract(info,'\$.node') from servers")
echo "heartbeat: $row"
case $row in 1\|1\|*\|?*) ;; *) fail "heartbeat not recorded: $row" ;; esac
[ "$(sql "select last_sync_at > 0 from servers")" = 1 ] || fail "no config sync recorded"

step "uninstall"
in_box "babel uninstall -y"
in_box "test ! -e /etc/babel && test ! -e /var/lib/babel && test ! -e /usr/local/bin/babel && ! id babel 2>/dev/null" \
  || fail "uninstall left files behind"
[ "$(sql "select count(*) from servers")" = 0 ] || fail "the server was not removed from the site"

printf '\n\033[32mPASS %s\033[0m\n' "$IMAGE"
