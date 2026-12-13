#!/bin/bash
# Run as the restricted deploy user. Actions uploads an archive under $HOME,
# then streams this script via ssh: bash -s -- publish RUN-ATTEMPT SHA256
# Legacy manual entry points: prepare, upload code yourself, then activate.
set -euo pipefail
# If the SSH session drops, writes fail with EPIPE instead of killing the
# script mid-rollback; set -e still stops a deploy that cannot report.
trap '' PIPE

ROOT=/opt/subhub
PREV="$HOME/release-prev"
EXCLUDES=(--exclude=__pycache__ --exclude=.env --exclude='.env.*')

health() {
  for _ in $(seq 1 20); do
    sleep 1
    if [ "$(curl --max-time 3 -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8100/)" = 200 ]; then
      return 0
    fi
  done
  return 1
}

install_deps() {
  "$ROOT/venv/bin/pip" install -q --disable-pip-version-check -r "$ROOT/requirements.txt"
}

snapshot() {
  # Don't replace the last snapshot until the new copy is complete.
  mkdir "$work/previous"
  rsync -a "${EXCLUDES[@]}" "$ROOT/app/" "$work/previous/app/"
  cp -p "$ROOT/requirements.txt" "$work/previous/requirements.txt"
  rm -rf -- "$PREV"
  mv -- "$work/previous" "$PREV"
}

rollback() {
  echo "deploy failed, rolling back to the previous release" >&2
  local failed=0
  # Like the publish copy: no -a, so directory times and modes are left alone
  # (only their owner may change them). Keep going on errors so dependencies
  # and the service are still restored.
  (umask 022; rsync -rlc --delete "${EXCLUDES[@]}" "$PREV/app/" "$ROOT/app/") || failed=1
  # Keep the original requirements file's owner/mode: its parent isn't writable.
  cat "$PREV/requirements.txt" > "$ROOT/requirements.txt" || failed=1
  install_deps || failed=1
  sudo -n systemctl restart subhub || failed=1
  health || failed=1
  return "$failed"
}

finish() {
  local status=$?
  set +e
  trap - EXIT
  trap '' HUP INT TERM
  if (( status != 0 && changed )); then
    if rollback; then
      echo "rolled back, site is up on the previous release" >&2
    else
      echo "ROLLBACK FAILED: check service, files and dependencies" >&2
    fi
  fi
  rm -rf -- "$work"
  exit "$status"
}

exec 9>"$HOME/.subhub-deploy.lock"
flock -n 9 || { echo "another deployment is active" >&2; exit 1; }
work=$(mktemp -d "$HOME/.subhub-stage.XXXXXXXX")
changed=0
trap finish EXIT
trap 'exit 1' HUP INT TERM

case "${1:-}" in
  publish)
    [[ ${2:-} =~ ^[0-9]+-[0-9]+$ && ${3:-} =~ ^[0-9a-f]{64}$ ]] || exit 2
    mv -- "$HOME/.subhub-$2.tar.gz" "$work/release.tar.gz"
    [[ -f "$work/release.tar.gz" && ! -L "$work/release.tar.gz" ]] || exit 1
    (cd "$work" && printf '%s  release.tar.gz\n' "$3" | sha256sum --check --strict)
    mkdir "$work/new"
    tar --no-same-owner -xzf "$work/release.tar.gz" -C "$work/new"
    [[ -f "$work/new/app/main.py" && -f "$work/new/requirements.txt" ]] || exit 1
    [[ -z "$(find "$work/new" -type l -print -quit)" ]] || exit 1
    "$ROOT/venv/bin/python" -m py_compile "$work"/new/app/*.py
    snapshot
    # We cannot rename /opt/subhub/app. Defer replacements and deletions until
    # the end of the local copy, and arm rollback before the first live write.
    changed=1
    # Keep existing permissions (in particular group write on app/).
    (umask 022; rsync -rc --delete-delay --delay-updates --chmod=D755,F644 "${EXCLUDES[@]}" \
      "$work/new/app/" "$ROOT/app/")
    cat "$work/new/requirements.txt" > "$ROOT/requirements.txt"
    ;;
  prepare)
    snapshot
    echo "snapshot saved"
    exit 0
    ;;
  activate)
    [[ -d "$PREV/app" && -f "$PREV/requirements.txt" ]] || { echo "run prepare first" >&2; exit 1; }
    changed=1
    "$ROOT/venv/bin/python" -m py_compile "$ROOT"/app/*.py
    ;;
  *)
    echo "usage: remote-deploy.sh publish RUN-ATTEMPT SHA256 | prepare | activate" >&2
    exit 2
    ;;
esac

install_deps
sudo -n systemctl restart subhub
health
sudo -n systemctl is-active subhub >/dev/null
changed=0
echo "deploy ok"
