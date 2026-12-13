"""Exercise the actual deploy step in a throwaway checkout. No network or systemd."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml


REPO = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(
    sys.platform != "linux" or not shutil.which("rsync"),
    reason="requires Linux and rsync (available on the Actions runner)",
)


def script(path, body):
    path.write_text("#!/bin/bash\nset -eu\n" + body + "\n")
    path.chmod(0o755)


@pytest.fixture
def deploy(tmp_path):
    # Keep the production script's ROOT constant; patch just the test copy.
    root, home, tools = (tmp_path / name for name in ("opt", "home", "tools"))
    for path in (root / "app", root / "data", root / "venv/bin", home, tools,
                 tmp_path / "deploy", tmp_path / "app"):
        path.mkdir(parents=True)
    (root / "app").chmod(0o775)
    (root / "app/main.py").write_text("OLD = 1\n")
    (root / "app/old.txt").write_text("old")
    (root / "app/.env").write_text("keep")
    (root / "data/test.db").write_text("keep")
    (root / "requirements.txt").write_text("old\n")
    (root / "requirements.txt").chmod(0o640)
    (tmp_path / "app/main.py").write_text("NEW = 1\n")
    (tmp_path / "app/new.txt").write_text("new")
    (tmp_path / "requirements.txt").write_text("new\n")
    src = (REPO / "deploy/remote-deploy.sh").read_text()
    assert src.count("ROOT=/opt/subhub") == 1
    (tmp_path / "deploy/remote-deploy.sh").write_text(src.replace("ROOT=/opt/subhub", 'ROOT="$TEST_ROOT"'))
    (root / "venv/bin/python").symlink_to(sys.executable)
    script(root / "venv/bin/pip", '''
version=$(cat "$TEST_ROOT/requirements.txt")
echo "pip $version" >> "$HOME/events"
[[ "$FAIL" != pip || "$version" != new ]]
''')
    script(tools / "ssh", '''
[[ "$1" == deploy@fixture && "$2" == "bash -s" ]]
shift 2
if [[ "$FAIL" == hangup ]]; then
  # Stand in for a dropped session: sudo closes the reading end at restart.
  fifo="$HOME/ssh-out"; mkfifo "$fifo"
  cat "$fifo" > /dev/null & echo $! > "$HOME/reader.pid"
  bash -s "$@" > "$fifo" 2>&1
  status=$?
  rm -f "$fifo" "$HOME/reader.pid"
  exit "$status"
fi
exec bash -s "$@"
''')
    script(tools / "rsync", '''
case "${!#}" in
  deploy@fixture:*)
    [[ "$FAIL" != upload ]] || exit 23
    file="$HOME/${4#deploy@fixture:}"
    "$REAL_RSYNC" "$1" "$2" "$3" "$file"
    [[ "$FAIL" != checksum ]] || echo "truncated" > "$file"
    ;;
  *)
    if [[ "$FAIL" == copy && "$*" == *"/new/app/"* ]]; then
      echo "partial" > "$TEST_ROOT/app/main.py"
      exit 23
    fi
    if [[ "$FAIL" == rollback_copy && "$*" == *"/release-prev/app/"* ]]; then
      # e.g. "failed to set times" on a directory the deploy user doesn't own
      "$REAL_RSYNC" "$@"
      exit 23
    fi
    exec "$REAL_RSYNC" "$@"
    ;;
esac
''')
    script(tools / "sudo", '''
[[ "$1 $2" == "-n systemctl" && "$4" == subhub ]]
echo "$3 $(cat "$TEST_ROOT/app/main.py")" >> "$HOME/events"
if [[ "$FAIL" == hangup && "$3" == restart && -f "$HOME/reader.pid" ]]; then
  kill "$(cat "$HOME/reader.pid")" 2>/dev/null || true
  rm -f "$HOME/reader.pid"
fi
[[ "$FAIL" != restart || "$3" != restart || -f "$TEST_ROOT/app/old.txt" ]]
''')
    script(tools / "curl", '''
if [[ "$FAIL" =~ ^(health|rollback_copy|hangup)$ && ! -f "$TEST_ROOT/app/old.txt" ]]; then echo 503; else echo 200; fi
''')
    script(tools / "sleep", ":")
    (home / "events").touch()
    env = dict(os.environ, PATH=f"{tools}:{os.environ['PATH']}", REAL_RSYNC=shutil.which("rsync"),
               TEST_ROOT=str(root), HOME=str(home), GITHUB_RUN_ID="42", GITHUB_RUN_ATTEMPT="1",
               RUNNER_TEMP=str(tmp_path), TARGET="deploy@fixture", GITHUB_SHA="HEAD", FAIL="")
    workflow = yaml.safe_load((REPO / ".github/workflows/deploy.yml").read_text())
    step, = [s["run"] for s in workflow["jobs"]["deploy"]["steps"] if "git archive" in s.get("run", "")]

    def run(fail="", manual=""):
        if manual:
            cmd = ["bash", "deploy/remote-deploy.sh", manual]
        else:
            if fail == "compile":
                (tmp_path / "app/main.py").write_text("not valid !")
            for args in (["init", "-q"], ["add", "app", "requirements.txt"],
                         ["-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "fixture"]):
                subprocess.run(["git", *args], cwd=tmp_path, env=env, check=True)
            cmd = ["bash", "-c", step]
        result = subprocess.run(cmd, cwd=tmp_path, env={**env, "FAIL": fail},
                                text=True, capture_output=True, timeout=15)
        assert (result.returncode != 0) == bool(fail), result
        assert not list(home.glob(".subhub-stage.*"))
        assert (root / "app/.env").read_text() == "keep"
        assert (root / "data/test.db").read_text() == "keep"
        assert (root / "app").stat().st_mode & 0o777 == 0o775
        assert (root / "requirements.txt").stat().st_mode & 0o777 == 0o640
        return (home / "events").read_text()

    return root, home, run


@pytest.mark.parametrize("fail", ["upload", "checksum", "compile", "copy", "pip", "restart", "health",
                                  "rollback_copy", "hangup"])
def test_failed_deploy_preserves_old_release(deploy, fail):
    root, home, run = deploy
    events = run(fail)
    assert (root / "app/main.py").read_text() == "OLD = 1\n"
    assert (root / "app/old.txt").exists() and not (root / "app/new.txt").exists()
    assert (root / "requirements.txt").read_text() == "old\n"
    if fail in ("upload", "checksum", "compile"):
        assert events == ""
        assert not (home / "release-prev").exists()
    else:
        assert events.endswith("pip old\nrestart OLD = 1\n")


def test_successful_deploy(deploy):
    root, home, run = deploy
    assert run() == "pip new\nrestart NEW = 1\nis-active NEW = 1\n"
    assert (root / "app/new.txt").exists() and not (root / "app/old.txt").exists()
    assert (home / "release-prev/app/main.py").read_text() == "OLD = 1\n"
    assert (home / "release-prev/requirements.txt").read_text() == "old\n"


def test_manual_prepare_activate(deploy):
    root, _, run = deploy
    run(manual="prepare")
    (root / "app/main.py").write_text("NEW = 1\n")
    (root / "requirements.txt").write_text("new\n")
    assert run(manual="activate") == "pip new\nrestart NEW = 1\nis-active NEW = 1\n"


def test_rollback_copy_leaves_directory_times_and_modes(deploy):
    # Only the owner may set a directory's times or mode; with group write the
    # rollback copy must not try, or it stops before restoring the service.
    src = (REPO / "deploy/remote-deploy.sh").read_text()
    rollback = src[src.index("rollback() {"):src.index("finish() {")]
    calls = [line for line in rollback.splitlines() if "rsync " in line]
    assert len(calls) == 1
    short = "".join(arg[1:] for arg in calls[0].split("rsync ", 1)[1].split()
                    if arg.startswith("-") and not arg.startswith("--"))
    assert not set(short) & set("atpogD"), short
