"""A full private run on this server: real intake, real films, in copies that cannot publish or mail anything.

  python -m pipeline.production rehearse        asks for one. The systemd timer starts it; nobody has to stay signed in.

The copy has no subscribers and no mail log, its public folder is private, and the process has no mail, storage or social keys.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import daily_prepare, daily_release, desk as dk
from . import films, timing
from .films import ROOT, load, write

GIVE_UP_HOURS = 24
ON_TIME_HOURS = 9          # from the start of collection to three hours before the release


def request_file():
    return dk.data_dir() / "rehearsal.json"


def next_start(now, settings):
    """The next edition that has not started yet, and when it does: 12 hours before its release, like the real one."""
    day = now.date() - timedelta(days=1)
    while True:
        start = dk.due_at(day.isoformat(), settings).astimezone(timezone.utc) - timedelta(hours=12)
        if start > now - timedelta(minutes=30):
            return day.isoformat(), start
        day += timedelta(days=1)


def request(at_once=False):
    """at_once: start on the next timer pass with the edition of the moment, to try things out. Otherwise at the real hour."""
    now, settings = datetime.now(timezone.utc), dk.get_settings(dk.connect())
    current = load(request_file())
    if current and current["status"] == "running":
        raise SystemExit(f"A private run for {current['issue']} is already going.")
    date, start = (daily_prepare.target_date(now, settings), now) if at_once else next_start(now, settings)
    ident = now.strftime("%Y%m%dT%H%M%SZ")
    write(request_file(), dict(id=ident, issue=date, status="running", requested_at=dk.stamp(now), start_at=dk.stamp(start), home=str(dk.data_dir() / "rehearsals" / ident)))
    return load(request_file())


def make_copy(ask):
    """Private copies of the desk and the news. The rehearsed date starts empty."""
    home = Path(ask["home"])
    if (home / "copied").exists():
        return home
    shutil.rmtree(home, ignore_errors=True)
    for name in ("data", "out", "public/issues"):
        (home / name).mkdir(parents=True)
    for name in ("desk.db", "news.db"):
        with sqlite3.connect(f"file:{dk.data_dir() / name}?mode=ro", uri=True) as src, sqlite3.connect(home / "data" / name) as dst:
            src.backup(dst)
        src.close()
        dst.close()
    desk = sqlite3.connect(home / "data/desk.db")
    with desk:
        for table in ("subscribers", "email_log", "mail_out", "jobs"):
            desk.execute(f"DELETE FROM {table}")
        desk.execute("DELETE FROM issues WHERE date>=?", (ask["issue"],))
        desk.execute("DELETE FROM decisions WHERE issue>=?", (ask["issue"],))
    desk.execute("VACUUM")
    desk.close()
    for page in sorted((dk.public_dir() / "issues").glob("*/issue.json")):
        if page.parent.name < ask["issue"]:                 # so that no story of an earlier paper is used again
            target = home / "public/issues" / page.parent.name
            target.mkdir()
            shutil.copyfile(page, target / "issue.json")
    (home / "copied").touch()
    return home


def private_env(home, env=None):
    """Only what the pipeline needs. Every key that could send, store or publish something stays behind."""
    env = os.environ if env is None else env
    keep = {k: v for k, v in env.items() if k in ("PATH", "HOME", "LANG", "LC_ALL", "TZ", "TMPDIR", "PYTHONUNBUFFERED", "INVOCATION_ID", "PLAYWRIGHT_BROWSERS_PATH", "HF_HOME",
                                                  "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE")
            or k.startswith(("BOUGHT_FW", "BOUGHT_SOUND", "BOUGHT_CHROMIUM", "BOUGHT_STUDIO")) or k == "BOUGHT_HOME"}
    return dict(keep, BOUGHT_DATA=str(home / "data"), BOUGHT_OUT=str(home / "out"), BOUGHT_PUBLIC=str(home / "public"), BOUGHT_REHEARSAL="1")


def advance():
    """One timer pass of a requested private run, in its own process with its own folders."""
    ask = load(request_file())
    if not ask or ask["status"] != "running":
        return None
    now, start = datetime.now(timezone.utc), datetime.fromisoformat(ask["start_at"].replace("Z", "+00:00"))
    if now < start:
        return dict(issue=ask["issue"], status="starts " + ask["start_at"])
    if now > start + timedelta(hours=GIVE_UP_HOURS):
        write(request_file(), dict(ask, status="failed", finished_at=dk.stamp(now), why=f"Not finished within {GIVE_UP_HOURS} hours"))
        return dict(issue=ask["issue"], status="failed")
    home = make_copy(ask)
    done = subprocess.run([sys.executable, "-m", "pipeline.production", "rehearsal-pass", ask["issue"]], cwd=ROOT, env=private_env(home))
    result = load(home / "result.json")
    if result:
        took = (datetime.fromisoformat(result["at"].replace("Z", "+00:00")) - start).total_seconds()
        status = "failed" if not result["passed"] else "passed" if took <= ON_TIME_HOURS * 3600 else "late"
        write(request_file(), dict(ask, status=status, finished_at=result["at"], took_seconds=round(took), result=str(home / "result.json")))
        if status == "passed":
            write(dk.data_dir() / "rehearsal-passed.json", dict(id=ask["id"], issue=ask["issue"], at=result["at"], unit=result["checks"]["unit"], result=str(home / "result.json")))
    return dict(issue=ask["issue"], status=load(request_file())["status"], code=done.returncode)


def inside(args, given=None):
    """Run brief or hand-in in the private copy of the run that is going."""
    ask = load(request_file())
    if not ask or ask["status"] != "running" or not (Path(ask["home"]) / "copied").exists():
        raise SystemExit("No private run has started.")
    return subprocess.run([sys.executable, "-m", "pipeline.production", *args, "--issue", ask["issue"]], cwd=ROOT, env=private_env(Path(ask["home"])),
                          input=given, text=True).returncode


def one_pass(date, **kw):
    """Inside the private copy: the same two programs as a real edition, then the final check."""
    from . import worker
    if os.environ.get("BOUGHT_REHEARSAL") != "1":
        raise SystemExit("This command only runs inside a private copy.")
    try:
        state = daily_prepare.run(date)
    except Exception as exc:                                # saved for Admin by daily_prepare; the next pass tries again
        print(f"preparation: {exc}", flush=True)
        state = dict(status="blocked")
    if state["status"] not in ("ready", "collecting", "busy"):
        state = worker.run(date, **kw)
    if state["status"] == "ready" or daily_release.pending(date):
        checks, wrong = verify(date)
        home = dk.data_dir().parent
        write(home / "result.json", dict(passed=not wrong, wrong=wrong, at=dk.stamp(datetime.now(timezone.utc)), issue=date, checks=checks,
                                         timeline=timing.report(timing.read(daily_release.root_for(date)))))
    return state


def verify(date):
    """Look at the finished files themselves, not at what the steps said about them."""
    base, wrong, checks = daily_release.root_for(date), [], {}
    manifest = load(base / "edition-ready.json") or {}
    root = base / "ready-public"
    page = load(root / "issues" / date / "issue.json") or {}
    need = lambda ok, text: None if ok else wrong.append(text)
    need(manifest.get("state") == "ready" and manifest.get("issue") == date, "no ready manifest")
    changed = [n for n, d in manifest.get("files", {}).items() if not (root / n).is_file() or daily_release.digest(root / n) != d]
    need(manifest.get("files") and not changed, f"files differ from the manifest: {changed[:3]}")
    stories = page.get("stories", [])
    checks["articles"] = len({s["uid"] for s in stories})
    need(checks["articles"] >= 50 and len({s["src"][1] for s in stories}) == len(stories), "fewer than 50 distinct articles")
    chapters = [c["id"] for v in page.get("videos", []) for c in v["chapters"]]
    checks["film_stories"] = len(set(chapters))
    need(len(page.get("videos", [])) == 3 and len(chapters) == len(set(chapters)) == 30, "not three films of ten stories")
    for v in page.get("videos", []):
        try:
            films.check_film(root / v["video"], v["duration_s"])
            for name in (v["playback"], v["preview"], v["hls"]):
                subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", str(root / name), "-f", "null", "-"], check=True, capture_output=True, timeout=1800)
        except Exception as exc:
            wrong.append(f"{v['title']}: {str(exc)[:200]}")
    checks["films"] = [dict(title=v["title"], seconds=v["duration_s"], playback_bytes=v["playback_bytes"], hls_assets=v["hls_assets"]) for v in page.get("videos", []) if "hls_assets" in v]
    listen = page.get("podcast") or {}
    need({c["id"] for c in listen.get("chapters", [])} == {s["uid"] for s in stories}, "Listen does not read every story")
    if listen.get("audio_url"):
        length = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(root / listen["audio_url"])],
                                      capture_output=True, text=True).stdout or 0)
        checks["listen_seconds"] = length
        need(abs(length - listen["duration_s"]) < 3, "Listen has the wrong length")
    need(not (dk.public_dir() / "issues" / date).exists(), "the private run reached its public folder")
    events = timing.read(base)
    units = sorted({e.get("unit") or "" for e in events if e["event"] == "worker"})
    checks.update(unit=", ".join(units), prepared_at=manifest.get("prepared_at"), ready_by=manifest.get("ready_by"), deadline_met=manifest.get("deadline_met"))
    need(units == ["bought-production.service"], "some work was not started by the server's own timer")
    return checks, wrong


def clean(keep=2):
    """Private runs are large. Keep the newest two."""
    folder = dk.data_dir() / "rehearsals"
    if folder.is_dir():
        for old in sorted((p for p in folder.iterdir() if (p / "copied").exists()), reverse=True)[keep:]:
            shutil.rmtree(old)
