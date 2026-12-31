"""deploy/release.sh against a throwaway repository, with stand-ins for the commands that touch the server."""
import getpass
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux" or not shutil.which("flock"), reason="VPS deployment uses Linux and flock")

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "release.sh"
FAKES = {
    "id": 'if [ "$*" = -u ]; then echo 0; else exec /usr/bin/id "$@"; fi',
    "sudo": 'shift 2; [ "$1" != -H ] || shift; exec "$@"',
    "nice": 'shift 2; exec "$@"',
    "pgrep": "exit 1",
    "date": 'if [ "$1" = +%H%M ]; then echo "${FAKE_TIME:-1200}"; else exec /usr/bin/date "$@"; fi',
    "systemctl": 'echo "systemctl $*" >> "$CALLS"; [ "$1" != show ] || echo "${FAKE_STATE:-inactive}"',
    "npm": 'echo "npm $*" >> "$CALLS"; case "$*" in *"run build"*) echo new > web/.next/BUILD_ID; [ -z "${FAKE_BUILD_FAILS:-}" ];; esac',
    "npx": "true", "gzip": "true", "brotli": "true", "sleep": "/usr/bin/sleep 0.05",
    # the site answers unless the live version is a broken one
    "curl": '[ ! -f "$BOUGHT_ROOT/broken" ]',
}


@pytest.fixture
def vps(tmp_path):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", **{f"GIT_{w}_{k}": "t@x.test" for w in ("AUTHOR", "COMMITTER") for k in ("NAME", "EMAIL")}}

    def git(where, *a):
        return subprocess.run(["git", "-C", str(where), *a], env=env, check=True, capture_output=True, text=True).stdout.strip()
    dev, root, bin_ = tmp_path / "dev", tmp_path / "srv", tmp_path / "bin"
    dev.mkdir()
    git(dev, "init", "-q", "-b", "main")

    def push(files):
        for name, text in files.items():
            (dev / name).parent.mkdir(parents=True, exist_ok=True)
            (dev / name).write_text(text)
        git(dev, "add", "-A")
        git(dev, "commit", "-qm", "change")
        return git(dev, "rev-parse", "HEAD")
    first = push({"app.py": "1", "web/page.tsx": "1", "deploy/setup.sh": "1", "public/styles.css": "a", "public/js/a.js": "a", "public/fonts/f.css": "a", ".gitignore": "backups/\nweb/.next/\n"})
    subprocess.run(["git", "clone", "-q", str(dev), str(root)], env=env, check=True)
    (root / "backups").mkdir()
    (root / "web" / ".next").mkdir()
    (root / "web" / ".next" / "BUILD_ID").write_text("old\n")
    bin_.mkdir()
    for name, body in FAKES.items():
        (bin_ / name).write_text("#!/bin/bash\n" + body + "\n")
        (bin_ / name).chmod(0o755)
    calls = tmp_path / "calls"
    calls.write_text("")

    def deploy(commit, **extra):
        r = subprocess.run(["bash", str(SCRIPT), commit], capture_output=True, text=True, timeout=60, env={
            **env, "PATH": f"{bin_}:{env['PATH']}", "CALLS": str(calls), "BOUGHT_ROOT": str(root), "BOUGHT_USER": getpass.getuser(),
            "BOUGHT_DEPLOY_LOG": str(tmp_path / "log"), "BOUGHT_DEPLOY_LOCK": str(tmp_path / "lock"), "BOUGHT_DEPLOY_WAIT": "0", "BOUGHT_DEPLOY_TRIES": "2", **extra})
        return SimpleNamespace(code=r.returncode, said=r.stdout, calls=calls.read_text())
    return SimpleNamespace(root=root, first=first, push=push, deploy=deploy, head=lambda: git(root, "rev-parse", "HEAD"),
                           build=lambda: (root / "web" / ".next" / "BUILD_ID").read_text().strip())


def test_a_new_commit_goes_live_and_the_timers_come_back(vps):
    new = vps.push({"app.py": "2"})
    r = vps.deploy(new)
    assert r.code == 0 and f"live: {new[:7]}" in r.said and vps.head() == new
    lines = r.calls.splitlines()
    timers = "bought-prepare.timer bought-production.timer bought-mail.timer bought-social.timer bought-backup.timer"
    assert lines.index("systemctl stop bought-mail.timer") < lines.index("systemctl restart bought.service") < lines.index(f"systemctl start {timers}")
    assert "npm" not in r.calls, "nothing to install or build"
    assert "already live" in vps.deploy(new).said and "already live" in vps.deploy(vps.first).said and vps.head() == new
    assert not (vps.root / ".deploying").exists()


def test_a_version_that_does_not_answer_is_rolled_back(vps):
    r = vps.deploy(vps.push({"broken": "x", "web/page.tsx": "2"}))
    assert r.code == 1 and f"{vps.first[:7]} is live again" in r.said
    assert vps.head() == vps.first and vps.build() == "old" and r.calls.splitlines()[-1].startswith("systemctl start bought-prepare.timer")


def test_a_failed_build_is_rolled_back(vps):
    r = vps.deploy(vps.push({"web/page.tsx": "2"}), FAKE_BUILD_FAILS="1")
    assert r.code == 1 and r.said.count("putting") == 1 and vps.head() == vps.first and vps.build() == "old"


def test_a_web_change_is_built(vps):
    new = vps.push({"web/page.tsx": "2"})
    assert vps.deploy(new).code == 0 and vps.head() == new and vps.build() == "new"


@pytest.mark.parametrize("extra,why", [({"FAKE_TIME": "0855"}, "the daily release is due"), ({"FAKE_STATE": "activating"}, "bought-prepare.service is working")])
def test_it_never_interrupts_the_paper(vps, extra, why):
    r = vps.deploy(vps.push({"app.py": "2"}), **extra)
    assert r.code == 1 and why in r.said and vps.head() == vps.first and "restart" not in r.calls


def test_it_refuses_what_it_should_not_touch(vps):
    new = vps.push({"app.py": "2"})
    (vps.root / "app.py").write_text("edited on the server")
    r = vps.deploy(new)
    assert r.code == 1 and "not in Git" in r.said and "app.py" not in r.said and (vps.root / "app.py").read_text() == "edited on the server"
    (vps.root / "app.py").write_text("1")
    assert "ready" in vps.deploy("check").said and vps.head() == vps.first
    for bad in ("", "main", "x; reboot", "0" * 40):
        assert vps.deploy(bad).code == 1, bad
    r = vps.deploy(vps.push({"deploy/setup.sh": "2"}))
    assert r.code == 1 and "by hand" in r.said and vps.head() == vps.first and "restart" not in r.calls


def test_an_untracked_file_is_preserved(vps):
    new = vps.push({"new-file": "tracked"})
    (vps.root / "new-file").write_text("private server work")
    r = vps.deploy(new)
    assert r.code == 1 and "already exists" in r.said and vps.head() == vps.first
    assert (vps.root / "new-file").read_text() == "private server work"


def test_a_previous_maintenance_marker_is_preserved(vps):
    new = vps.push({"app.py": "2"})
    (vps.root / ".deploying").write_text("previous deployment")
    r = vps.deploy(new)
    assert r.code == 1 and "maintenance marker" in r.said
    assert (vps.root / ".deploying").read_text() == "previous deployment"
