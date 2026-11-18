#!/bin/bash
# Server-side half of the GitHub Actions deploy, run as the restricted `deploy` user:
#   ssh deploy@HOST 'bash -s' -- prepare  < deploy/remote-deploy.sh   # snapshot running release
#   (Actions rsyncs app/ and requirements.txt in between)
#   ssh deploy@HOST 'bash -s' -- activate < deploy/remote-deploy.sh   # install, restart, health-check
# A failed activate restores the snapshot and restarts, so the site stays on the last good release.
set -euo pipefail

ROOT=/opt/subhub
PREV="$HOME/release-prev"

health() {
  for _ in $(seq 1 20); do
    sleep 1
    [ "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8100/)" = "200" ] && return 0
  done
  return 1
}

case "${1:-}" in
  prepare)
    rm -rf "$PREV" && mkdir -p "$PREV"
    rsync -a --exclude __pycache__ "$ROOT/app/" "$PREV/app/"
    cp -a "$ROOT/requirements.txt" "$PREV/requirements.txt"
    echo "snapshot saved"
    ;;
  activate)
    if "$ROOT/venv/bin/pip" install -q --disable-pip-version-check -r "$ROOT/requirements.txt" \
       && "$ROOT/venv/bin/python" -m py_compile "$ROOT"/app/*.py \
       && sudo -n systemctl restart subhub \
       && health; then
      echo "deploy ok: subhub $(sudo -n systemctl is-active subhub)"
    else
      echo "deploy failed, rolling back to the previous release" >&2
      rsync -a --delete "$PREV/app/" "$ROOT/app/"
      cp -a "$PREV/requirements.txt" "$ROOT/requirements.txt"
      "$ROOT/venv/bin/pip" install -q --disable-pip-version-check -r "$ROOT/requirements.txt" || true
      sudo -n systemctl restart subhub || true
      if health; then echo "rolled back, site is up on the previous release" >&2; else echo "ROLLBACK ALSO UNHEALTHY" >&2; fi
      exit 1
    fi
    ;;
  *)
    echo "usage: remote-deploy.sh prepare|activate" >&2
    exit 2
    ;;
esac
