"""One process for the VPS: the site, the admin page at /admin (password), subscribing, and the clock that publishes.

  python -m pipeline serve --port 8000

Password: BOUGHT_ADMIN_PASSWORD, or the file data/admin_password.txt, which is created with a random one on first start.
Listens on 127.0.0.1 only; put a TLS proxy (nginx, Caddy) in front of it on the VPS.
"""
from __future__ import annotations

import atexit
import csv
import email.utils
import gzip
import hashlib
import hmac
import http.client
import io
import json
import logging
import os
import re
import secrets
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from functools import partial
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer
from pathlib import Path
import urllib.request
from urllib.parse import parse_qs, urlparse

from . import admin_pages as pages
from . import analytics, copies, readers, subscriber_file, supabase_backup, dashboard as dash, dash_pages, interest_data, interest_page, paper_map
from . import db, desk as dk, discussion, geo, mailer, daily_release, reader_activity
from . import keys, security as sec, story_videos
from .config import load_config, load_sources
from .adapters import x as x_source
from .funnel import publish as fp
from . import r2
from .production import panel as production_panel
from .social import run as social_run, status as social_status, store as social_store
from . import social_pages
from . import fates
from . import source_pages as spages, sourcelist, tips as tipbox

ROOT = dk.ROOT
sys.path.insert(0, str(ROOT))
from serve_local import RangeHandler  # noqa: E402

log = logging.getLogger(__name__)
SESSION_HOURS = 12
BACK = {"structure": "/structure", "algorithm": "/algorithm"}      # the page a settings form was sent from, and goes back to
BACKEND = ROOT / "backend"
BACKEND_PORT = int(os.environ.get("BOUGHT_BACKEND_PORT", "8787"))
WEB = ROOT / "web"                  # the page itself, server-rendered by Next.js (web/); public/index.html when it is down
WEB_PORT = int(os.environ.get("BOUGHT_WEB_PORT", "3000"))
WEB_PAGES = ("/", "/index.html")
PROXY_HEADERS = ("Content-Type", "Origin", "Authorization", "Stripe-Signature", "X-Razorpay-Signature")
PROXY_MAX_BODY = 2 * 1024 * 1024
GZIP_TYPES = ("text/", "application/javascript", "application/json", "image/svg+xml", "application/wasm")
GZIP_CACHE_BYTES = 96 * 1024 * 1024
SITE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "SAMEORIGIN",
    "Permissions-Policy": "camera=(self), microphone=(self), geolocation=(), payment=(self \"https://api.razorpay.com\"), interest-cohort=()",
    "Cross-Origin-Opener-Policy": "same-origin-allow-popups",
}
DESK_CSP = sec.desk_csp([sec.script_hash(pages.LOGIN_JS), sec.script_hash(pages.CLOCK_JS), sec.script_hash(pages.SWAP_JS), sec.script_hash(dash_pages.TIP_JS), sec.script_hash(dash_pages.COPY_JS), sec.script_hash(paper_map.JS), sec.script_hash(pages.LIST_JS), sec.script_hash(pages.READERS_JS), sec.script_hash(social_pages.SELECT_JS)])
DESK_PORT = int(os.environ.get("BOUGHT_DESK_PORT", "8100"))


def cache_policy(path: str, query: str) -> str:
    """How long a browser may keep a file. HTML and JSON are always checked (a cheap 304 when unchanged), so a new
    issue shows at once; CSS and JS carry ?v= and the bundle's chunks a content hash, so they never need checking."""
    if re.search(r"(^|&)v=", query) or re.match(r"/(js/live/c-[\w-]+\.js|fonts/)", path):
        return "public, max-age=31536000, immutable"
    if path.startswith('/issues/') and re.search(r'-hls-v\d+-', path):
        return "public, max-age=31536000, immutable"
    if path.startswith("/issues/") and not path.endswith(".json"):
        return "public, max-age=3600"          # an issue's pictures, videos and audio; a recut keeps the name, so not forever
    return "no-cache"


class GzipCache:
    """Compressed copies of text files, keyed by path, size and mtime, so each file is compressed once per change."""

    def __init__(self, limit: int = GZIP_CACHE_BYTES):
        self.limit, self.items, self.size, self.lock = limit, {}, 0, threading.Lock()

    def get(self, path: str, st) -> bytes:
        key = (path, st.st_size, st.st_mtime_ns)
        with self.lock:
            hit = self.items.pop(key, None)
            if hit is not None:
                self.items[key] = hit          # most recently used last
                return hit
        with open(path, "rb") as f:
            data = gzip.compress(f.read(), compresslevel=6, mtime=0)
        with self.lock:
            for old in [k for k in self.items if k[0] == path]:
                self.size -= len(self.items.pop(old))
            self.items[key] = data
            self.size += len(data)
            while self.size > self.limit and len(self.items) > 1:
                self.size -= len(self.items.pop(next(iter(self.items))))
        return data


GZ = GzipCache()


def read_secret(name: str, make) -> str:
    path = dk.data_dir() / name
    if path.exists():
        return path.read_text().strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    value = make()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(value + "\n")
    return value


DELETE_PASSWORD = "delete_password.txt"


def _delete_hash(value: str, salt: bytes) -> bytes:
    return hashlib.scrypt(value.encode(), salt=salt, n=2 ** 15, r=8, p=1, maxmem=64 * 1024 * 1024)


class Throttle:
    """At most `limit` tries per key in `window` seconds."""

    def __init__(self, limit: int, window: float):
        self.limit, self.window, self.hits, self.lock = limit, window, {}, threading.Lock()

    def allow(self, key: str, now: float = None) -> bool:
        now = time.time() if now is None else now
        with self.lock:
            hits = [t for t in self.hits.get(key, []) if t > now - self.window]
            if len(hits) >= self.limit:
                self.hits[key] = hits
                return False
            self.hits[key] = hits + [now]
            return True


class App:
    """Everything the handler and the clock share. `runner` starts a funnel step; tests pass their own."""

    def __init__(self, config=None, sources=None, runner=None, box=None, clock=None, fast_runner=None):
        self.config_path, self.sources_path = config, sources or dk.PKG / "sources.live.yaml"
        self.runner = runner or self._spawn
        # the fast lane (funnel fast): its own light process, beside the one-at-a-time jobs. Tests that bring their own
        # runner get no fast lane unless they pass one.
        self.fast_runner = fast_runner or (self._spawn_fast if runner is None else None)
        self.fast, self.fast_started = None, 0.0
        self.remove_videos = runner is None                           # tests with their own runner get no extra job
        self.delete_tries, self.delete_lock = [], threading.Lock()    # wrong delete passwords, last 15 minutes
        self.tips = Throttle(5, 3600)                                 # reader tips: a few an hour from one (hashed) address
        self._tip_salt = ("", b"")
        self.box = box
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.password = os.environ.get("BOUGHT_ADMIN_PASSWORD") or read_secret("admin_password.txt", lambda: secrets.token_urlsafe(12))
        self.key = read_secret("admin_session_key", lambda: secrets.token_hex(32)).encode()
        self.logins = Throttle(5, 900)
        totp = os.environ.get("BOUGHT_ADMIN_TOTP", "").strip()
        if os.environ.get("BOUGHT_ADMIN_AUTH_MODE") == "password":
            totp = ""
        self.codes = sec.CodeCheck(totp) if totp else None          # set on the server by deploy/setup.sh
        self._supabase = (0.0, None)
        self.signups = Throttle(5, 3600)
        self.comment_actions = Throttle(60, 60)
        self.comment_posts = Throttle(3, 20)
        self.reader_updates = Throttle(240, 60)
        self.hits = Throttle(300, 60)                                 # reader counts: generous for a person, a wall for a script
        self._stats = None
        self._newsroom_totals = (0.0, None)
        self._newsroom_lock = threading.Lock()
        self.job_lock = threading.Lock()
        self.process = None
        self.web = None                           # web/ (Next.js), started by serve()
        self.web_started = 0.0
        self.web_lock = threading.Lock()
        self.tick_lock = threading.Lock()
        self.social_at = datetime.fromtimestamp(0, timezone.utc)
        self.copy_lock = threading.Lock()         # one copy made or put back at a time
        self.fail_old_jobs()

    def cfg(self):
        return load_config(self.config_path)

    def x_fetcher(self):
        from .ingest import LiveFetcher
        return LiveFetcher(self.cfg())

    # ---------- the backend (backend/: ad video on R2, Supabase and payments) ----------
    def backend_secret(self) -> str:
        secret = os.environ.get("CRON_SECRET", "")
        path = BACKEND / ".env"
        if not secret and path.exists():
            for line in path.read_text().splitlines():
                if line.startswith("CRON_SECRET="):
                    secret = line.split("=", 1)[1].strip()
        return secret

    def start_backend(self):
        """Runs alongside the site so one command starts everything. No install, no backend: the page stays on its simulation."""
        if not (BACKEND / "node_modules").exists():
            log.warning("backend is not installed: run npm install in backend/")
            return None
        env = dict(os.environ, BOUGHT_BACKEND_PORT=str(BACKEND_PORT))
        env["BOUGHT_BACKEND_PARENT"] = "1"
        # the backend exits when this pipe closes, so however this process dies it can't leave one behind holding the port
        self.backend = subprocess.Popen(["node", "--env-file-if-exists=.env", "--import", "tsx", "server.ts"], cwd=BACKEND, env=env, stdin=subprocess.PIPE)
        return self.backend

    def start_web(self):
        """The newspaper page from web/ (Next.js), when it is built. Not built or not running: public/index.html as before."""
        nxt = WEB / "node_modules" / "next" / "dist" / "bin" / "next"
        if os.environ.get("BOUGHT_WEB") == "off":             # the switch back to public/index.html, no rebuild needed
            log.warning("BOUGHT_WEB=off: serving public/index.html")
            return None
        if not (WEB / ".next" / "BUILD_ID").exists() or not nxt.exists():
            log.warning("web is not built: run npm --prefix web ci && npm --prefix web run build (serving public/index.html)")
            return None
        env = dict(os.environ, NODE_ENV="production", BOUGHT_WEB_PARENT="1", NEXT_TELEMETRY_DISABLED="1",
                   BOUGHT_PUBLIC=str(dk.public_dir()), BOUGHT_BACKEND_PORT=str(BACKEND_PORT))
        env.pop("NODE_OPTIONS", None)             # the backend's preloads (its test rig's fake services) are not the page's
        self.web_started = time.monotonic()
        try:
            self.web = subprocess.Popen(["node", "--import", "./parent.mjs", str(nxt), "start", "-H", "127.0.0.1", "-p", str(WEB_PORT)],
                                        cwd=WEB, env=env, stdin=subprocess.PIPE)
        except OSError:
            log.exception("web could not start (serving public/index.html)")
        return self.web

    def web_alive(self) -> bool:
        """True while web/ is running. One that stopped is started again, at most once a minute; until it answers,
        readers get public/index.html."""
        web = self.web
        if web is None:
            return False
        if web.poll() is None:
            return True
        with self.web_lock:
            if self.web is web and time.monotonic() - self.web_started > 60:
                log.warning("web stopped (exit %s): starting it again", web.returncode)
                self.start_web()
        return False

    def backend_call(self, method: str, path: str, body: dict | None = None):
        """/admin talking to the backend. Returns (status, data); status 0 means it is not running."""
        headers = {"Authorization": f"Bearer {self.backend_secret()}"}
        payload = None
        if body is not None:
            payload, headers["Content-Type"] = json.dumps(body), "application/json"
        conn = http.client.HTTPConnection("127.0.0.1", BACKEND_PORT, timeout=30)
        try:
            conn.request(method, f"/api/bought/{path}", payload, headers)
            r = conn.getresponse()
            return r.status, json.loads(r.read() or b"{}")
        except (OSError, ValueError, http.client.HTTPException):
            return 0, {}
        finally:
            conn.close()

    def supabase_url(self):
        """For the site's CSP: the advertiser sign-in address, asked of the backend at most once a minute."""
        at, url = self._supabase
        if time.time() - at > 60:
            code, cfg = self.backend_call("GET", "config")
            url = cfg.get("supabaseUrl") if code == 200 else None
            self._supabase = (time.time(), url)
        return url

    def sources(self):
        """The sources file plus the edits stored in desk.db."""
        return load_sources(self.sources_path, sourcelist.edits(self.desk()))

    def tip_salt(self) -> bytes:
        """A random salt for the day: the tip rate limit keys on a hash of it and the address, so no address is kept."""
        day = self.clock().strftime("%Y-%m-%d")
        if self._tip_salt[0] != day:
            self._tip_salt = (day, secrets.token_bytes(16))
            self.tips = Throttle(5, 3600)
        return self._tip_salt[1]

    @property
    def stats(self) -> analytics.Collector:
        if self._stats is None:
            site = os.environ.get("SITE_URL") or dk.get_settings(self.desk())["site_url"]
            self._stats = analytics.Collector(dk.data_dir() / "stats.db", urlparse(site).hostname or "")
        return self._stats

    def news(self):
        return db.connect(dk.data_dir() / "news.db")

    def newsroom_totals(self):
        from .newsroom_stats import totals
        with self._newsroom_lock:
            stamp, result = self._newsroom_totals
            if result is None or time.monotonic()-stamp >= 60:
                news = self.news()
                try:result = totals(news, dk.public_dir(), self.clock())
                finally:news.close()
                self._newsroom_totals = (time.monotonic(), result)
            return result

    def desk(self):
        return dk.connect()

    # ---------- sessions ----------
    def session(self, now=None) -> str:
        exp = int((now or time.time()) + SESSION_HOURS * 3600)
        return f"{exp}.{hmac.new(self.key, str(exp).encode(), hashlib.sha256).hexdigest()}"

    def valid(self, value: str, now=None) -> bool:
        try:
            exp, sig = (value or "").split(".")
            ok = hmac.compare_digest(sig, hmac.new(self.key, exp.encode(), hashlib.sha256).hexdigest())
            return ok and int(exp) > (now or time.time())
        except ValueError:
            return False

    # ---------- the delete password (Readers): chosen by the owner on first use, stored only as a salted hash on this server ----------
    def has_delete_password(self) -> bool:
        return (dk.data_dir() / DELETE_PASSWORD).exists()

    def check_delete_password(self, value: str, again: str | None = None) -> str:
        """"" when the address may be deleted, else what is wrong. The first use sets the password (typed twice)."""
        with self.delete_lock:
            path, now = dk.data_dir() / DELETE_PASSWORD, time.time()
            self.delete_tries = [t for t in self.delete_tries if t > now - 900]
            if len(self.delete_tries) >= 5:
                return "Too many wrong delete passwords. Wait 15 minutes. Nothing was deleted."
            if not path.exists():
                if len(value) < 8:
                    return "Choose a delete password of at least 8 characters. Nothing was deleted."
                if value != again:
                    return "The two delete passwords are not the same. Nothing was deleted."
                salt = secrets.token_bytes(16)
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w") as f:
                    f.write(f"{salt.hex()}${_delete_hash(value, salt).hex()}\n")
                return ""
            salt, want = path.read_text().strip().split("$")
            if hmac.compare_digest(_delete_hash(value, bytes.fromhex(salt)), bytes.fromhex(want)):
                return ""
            self.delete_tries.append(now)
            return "The delete password is wrong. Nothing was deleted."

    def password_ok(self, value: str) -> bool:
        return hmac.compare_digest(hashlib.sha256((value or "").encode()).digest(), hashlib.sha256(self.password.encode()).digest())

    # ---------- jobs: funnel steps, one at a time, in their own process ----------
    def fail_old_jobs(self):
        """A job can't outlive the server's knowledge of it: after a restart it shows as stopped, with Retry on the page."""
        desk = self.desk()
        desk.execute("UPDATE jobs SET status='stopped', ended_at=? WHERE status='running'", (dk.stamp(self.clock()),))
        desk.execute("UPDATE issues SET state='failed', error='The server restarted during this step. Retry carries on where it stopped.' WHERE state='building'")

    def _spawn(self, kind: str, issue, log_path: Path):
        if kind == story_videos.KIND:                 # once: delete the old per-story videos everywhere
            args = ["remove-story-videos"]
        else:
            args = ["funnel", *{"intake": ["intake"], "prepare": ["prepare", "--issue", issue], "languages": ["languages", "--issue", issue], "context": ["context", "--issue", issue]}[kind]]
        out = open(log_path, "ab")
        cmd = [sys.executable, "-m", "pipeline", *args]
        if self.config_path:
            cmd += ["--config", str(self.config_path)]
        # readers come first: the job and everything it starts (ffmpeg, Chromium, the voice) get only the CPU and disk readers leave over
        if shutil.which("ionice"):
            cmd = ["ionice", "-c", "3", *cmd]
        return subprocess.Popen(cmd, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT, preexec_fn=lambda: os.nice(19))

    def _spawn_fast(self):
        """funnel fast at the lowest priority, its output appended to logs/fast.log (kept under 5 MB)."""
        folder = dk.data_dir() / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        log_path = folder / "fast.log"
        if log_path.exists() and log_path.stat().st_size > 5 * 1024 * 1024:
            log_path.replace(folder / "fast.log.1")
        out = open(log_path, "ab")
        cmd = [sys.executable, "-m", "pipeline", "funnel", "fast"] + (["--config", str(self.config_path)] if self.config_path else [])
        if shutil.which("ionice"):
            cmd = ["ionice", "-c", "3", *cmd]
        return subprocess.Popen(cmd, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT, preexec_fn=lambda: os.nice(19))

    def fast_tick(self, now, settings) -> bool:
        """Start the fast lane when it is due: on, not already running, every fast_lane_minutes, quiet machine, and outside
        the reader hours unless the owner allowed them. Returns True when it started one."""
        if (ROOT / ".deploying").exists() or not self.fast_runner or settings.get("fast_lane", "1") != "1":
            return False
        if self.fast is not None and self.fast.poll() is None:
            return False
        if dk.in_reader_hours(now, settings) and settings.get("fast_lane_in_reader_hours") != "1":
            return False
        if self.copy_lock.locked() or self.busy():
            return False
        if self.fast_started and time.monotonic() - self.fast_started < self.cfg().fast_lane_minutes * 60:
            return False
        self.fast, self.fast_started = self.fast_runner(), time.monotonic()
        return True

    def busy(self) -> bool:
        """The machine is busy serving (or already working) when the 1-minute load passes 70% of its cores."""
        try:
            return os.getloadavg()[0] > 0.7 * (os.cpu_count() or 1)
        except OSError:
            return False

    def may_start_background(self, settings) -> bool:
        """Work nobody clicked for waits for the reader hours after publishing and for a quiet machine."""
        return not dk.in_reader_hours(self.clock(), settings) and not self.busy()

    def running_job(self, desk):
        return desk.execute("SELECT * FROM jobs WHERE status='running' ORDER BY id DESC LIMIT 1").fetchone()

    def start_job(self, kind: str, issue=None) -> bool:
        with self.job_lock:
            if (ROOT / ".deploying").exists():
                return False
            desk = self.desk()
            if self.running_job(desk):
                return False
            folder = dk.data_dir() / "logs"
            folder.mkdir(parents=True, exist_ok=True)
            at = dk.stamp(self.clock())
            path = folder / f"{at.replace(':', '')}-{kind}.log"
            cur = desk.execute("INSERT INTO jobs (kind, issue, status, started_at, log) VALUES (?,?,?,?,?)", (kind, issue, "running", at, str(path)))
            self.process = (cur.lastrowid, kind, issue, self.runner(kind, issue, path))
            return True

    def check_job(self, desk):
        """Move an issue on when its job ends."""
        if not self.process:
            return
        job_id, kind, issue, proc = self.process
        code = proc.poll()
        if code is None:
            return
        self.process = None
        desk.execute("UPDATE jobs SET status=?, ended_at=?, exit_code=? WHERE id=?", ("done" if code == 0 else "failed", dk.stamp(self.clock()), code, job_id))
        if kind == "prepare":
            if code == 0:
                dk.set_issue(desk, issue, state="ready", ready_at=dk.stamp(self.clock()), error=None)
                dk.set_issue(desk, issue, languages="waiting")
            else:
                dk.set_issue(desk, issue, state="failed", error="Making the videos failed. See the log.")
        if kind == "languages":
            dk.set_issue(desk, issue, languages="done" if code == 0 else "failed")
            if code == 0 and dk.stage(desk, issue) == "live":
                self.put_live(desk, issue)                 # languages that finish after the issue went out join it now

    # ---------- going live ----------
    def put_live(self, desk, date: str) -> dict:
        prepared = daily_release.pending(date)
        manifest_path = daily_release.root_for(date) / 'edition-ready.json'
        resumed = (not prepared and manifest_path.is_file()
                   and json.loads(manifest_path.read_text()).get('state') == 'released'
                   and (dk.public_dir()/'issues'/date/'issue.json').is_file())
        if prepared or resumed:
            row = desk.execute("SELECT go_now FROM issues WHERE date=?", (date,)).fetchone()
            return daily_release.release(date, now=self.clock(), allow_early=bool(row and row["go_now"]))
        settings = dk.get_settings(desk)
        return fp.publish(self.cfg(), date, self.news(), len(self.sources()), out_root=dk.out_dir(), public_root=dk.public_dir(), site=settings["site_url"] or None,
                          media=r2.store())

    def go_live(self, desk, date: str) -> None:
        try:
            prepared = daily_release.pending(date)
            self.put_live(desk, date)
        except Exception as e:
            log.exception("publish failed")
            dk.set_issue(desk, date, state="failed", error=f"Publishing failed: {type(e).__name__}: {e}"[:300])
            return
        dk.set_issue(desk, date, state="live", live_at=dk.stamp(self.clock()), go_now=0)
        self.write_label(desk)
        self.backend_call("POST", "admin/live", {"issue": date})  # the ads that won this issue go public with it
        if not prepared or self.issue_page(date).get('subscriber_email_authorized') is True:
            self.send_emails(desk, date)

    def issue_page(self, date: str) -> dict:
        return json.loads((dk.public_dir() / "issues" / date / "issue.json").read_text())

    def send_emails(self, desk, date: str) -> dict:
        """Skips quietly, with the reason on the dashboard, until mail and the site address are set. In morning mode (the default) going live
        sends nothing: the timer on the server (`python -m pipeline mail-morning`) sends to each reader in their own morning. The desk's
        Send button (manual) still sends to everyone who has not had this issue."""
        settings = dk.get_settings(desk)
        if settings["mail_mode"] == "morning":
            return {"sent": 0, "failed": 0, "deferred": True}
        if not (self.box or mailer.can_send()) or not settings["site_url"]:
            return {"sent": 0, "failed": 0, "skipped": True}
        res = mailer.send_issue(desk, self.issue_page(date), settings["site_url"], self.clock(), box=self.box, address=settings["mail_address"])
        dk.set_issue(desk, date, emailed_at=dk.stamp(self.clock()))
        return res

    def write_label(self, desk) -> None:
        """The site shows the publish time; keep it in the file it already reads."""
        path = dk.public_dir() / "issues" / "index.json"
        if path.exists():
            data = json.loads(path.read_text())
            data["publish_label"] = dk.publish_label(dk.get_settings(desk))
            fp.write_json(path, data)

    # ---------- the clock ----------
    def tick(self) -> None:
        if not self.tick_lock.acquire(blocking=False):
            return
        try:
            desk = self.desk()
            self.check_job(desk)
            if (ROOT / ".deploying").exists():
                return
            now = self.clock()
            settings = dk.get_settings(desk)
            for row in desk.execute("SELECT * FROM issues WHERE state='ready' ORDER BY date").fetchall():
                if row["go_now"] or (not row["held"] and now >= dk.due_at(row["date"], settings)):
                    self.go_live(desk, row["date"])
            # a job at a time: languages first, because a waiting issue should be complete when it goes out
            quiet = self.may_start_background(settings)
            if not self.running_job(desk):
                wait = desk.execute("SELECT date FROM issues WHERE languages='waiting' ORDER BY date LIMIT 1").fetchone()
                if wait and self.cfg().translate_languages and not quiet:
                    pass                                    # translating waits for the readers; the issue is already out in English
                elif wait and self.cfg().translate_languages:
                    dk.set_issue(desk, wait["date"], languages="running")
                    self.start_job("languages", wait["date"])
                elif wait:
                    dk.set_issue(desk, wait["date"], languages="none")
            if self.remove_videos and quiet and not self.running_job(desk):
                if story_videos.wanted(desk, dk.stamp(now - timedelta(hours=2))):
                    self.start_job(story_videos.KIND)
            every = int(settings["auto_fetch_minutes"])
            if every and quiet and not self.running_job(desk):
                last = desk.execute("SELECT MAX(started_at) m FROM jobs WHERE kind='intake'").fetchone()["m"]
                if not last or now - datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) >= timedelta(minutes=every):
                    self.start_job("intake")
            self.fast_tick(now, settings)
            if os.environ.get('BOUGHT_SOCIAL_EXTERNAL_WORKER')!='1' and (now - self.social_at).total_seconds() >= 60:
                self.social_at = now
                social_run.tick(desk, now, settings["site_url"], dk.public_dir())
            tipbox.forget_emails(desk, now)
        finally:
            self.tick_lock.release()


class Handler(RangeHandler):
    """The desk: the site plus admin. Listens only inside the server (see serve); PublicHandler is what the internet gets."""
    app: App = None
    desk = True
    timeout = 60                    # a client that stops sending mid-request can't hold a thread forever

    def version_string(self) -> str:
        return "Bought"             # no software or version names for anyone to look up
    _static = False
    _ctype = ""
    _inline = ()

    def send_header(self, keyword, value):
        if keyword.lower() == "content-type":
            self._ctype = value
        super().send_header(keyword, value)

    def _host_ok(self) -> bool:
        """The desk answers only to its own names: a site that points its domain at this machine (DNS rebinding) is refused."""
        if not self.desk:
            return True
        return (self.headers.get("Host") or "").strip().lower() in sec.desk_hosts(self.server.server_address[1])

    # ---------- the site's files ----------
    def cache_control(self) -> str:
        if not self._static:
            return "no-store"
        url = urlparse(self.path)
        return cache_policy(url.path, url.query)

    def end_headers(self):
        if self._static:
            for k, v in SITE_HEADERS.items():
                self.send_header(k, v)
            if self._ctype.startswith("text/html"):
                https = self.headers.get("X-Forwarded-Proto") == "https"
                self.send_header("Content-Security-Policy", sec.site_csp(self.app.supabase_url() if self.app else None, https, self._inline))
        super().end_headers()

    def list_directory(self, path):
        self.send_error(404, "File not found")       # never list a folder of the site
        return None

    def send_head(self):
        """Text files go out gzipped when the browser accepts it; everything else (ranges, video) as before."""
        html = self.translate_path(self.path)
        html = os.path.join(html, "index.html") if os.path.isdir(html) else html
        if html.endswith(".html") and os.path.isfile(html) and os.path.getsize(html) < 1_000_000:
            with open(html, encoding="utf-8", errors="replace") as f:
                self._inline = sec.allowed_inline(f.read())
        if self.headers.get("Range") or "gzip" not in (self.headers.get("Accept-Encoding") or ""):
            return super().send_head()
        path = self.translate_path(self.path)
        if os.path.isdir(path):
            if not urlparse(self.path).path.endswith("/"):
                return super().send_head()           # its redirect to the slash
            path = os.path.join(path, "index.html")
        ctype = self.guess_type(path)
        if not ctype.startswith(GZIP_TYPES) or not os.path.isfile(path):
            return super().send_head()
        st = os.stat(path)
        if st.st_size < 1024:
            return super().send_head()
        etag = f'W/"{st.st_mtime_ns:x}-{st.st_size:x}"'
        if self._not_modified(etag, st):
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Vary", "Accept-Encoding")
            self.end_headers()
            return None
        body = GZ.get(path, st)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Last-Modified", self.date_time_string(int(st.st_mtime)))
        self.send_header("ETag", etag)
        self.end_headers()
        return io.BytesIO(body)

    def _not_modified(self, etag: str, st) -> bool:
        match = self.headers.get("If-None-Match")
        if match:
            return etag in [m.strip() for m in match.split(",")] or match.strip() == "*"
        since = self.headers.get("If-Modified-Since")
        if since:
            try:
                return int(st.st_mtime) <= email.utils.parsedate_to_datetime(since).timestamp()
            except (TypeError, ValueError, IndexError, OverflowError):
                return False
        return False

    def do_HEAD(self):
        if not self._host_ok():
            return self._send("", 421, "text/plain")
        url = urlparse(self.path)
        if url.path.startswith(("/api/", "/admin")) or url.path in ("/confirm", "/unsubscribe", "/healthz"):
            return self._send("", 405, "text/plain")
        self._static = True
        if url.path in WEB_PAGES and self._web_page(head=True):
            return None
        return super().do_HEAD()

    def _web_page(self, head=False) -> bool:
        """The newspaper from web/ (Next.js), with this server's headers, CSP and cache rule. False (serve
        public/index.html instead) when web/ is not running or answers anything but the page."""
        if not self.app or not self.app.web_alive():
            return False
        headers = {"Accept-Encoding": "identity", "X-Forwarded-Proto": self.headers.get("X-Forwarded-Proto") or "http"}
        if self.headers.get("If-None-Match"):
            headers["If-None-Match"] = self.headers["If-None-Match"]
        conn = http.client.HTTPConnection("127.0.0.1", WEB_PORT, timeout=10)
        try:
            conn.request("GET", "/", headers=headers)
            r = conn.getresponse()
            body = r.read()
            etag = r.getheader("ETag")
        except (OSError, http.client.HTTPException):
            return False
        finally:
            conn.close()
        etag = etag if not etag or etag.startswith("W/") else "W/" + etag     # the same page whether gzipped or not
        if r.status == 304:
            self.send_response(304)
            if etag:
                self.send_header("ETag", etag)
            self.send_header("Vary", "Accept-Encoding")
            self.end_headers()
            return True
        if r.status != 200 or not (r.getheader("Content-Type") or "").startswith("text/html"):
            log.warning("web answered %s for the page; serving public/index.html", r.status)
            return False
        self._inline = sec.allowed_inline(body.decode("utf-8", "replace"))
        gz = "gzip" in (self.headers.get("Accept-Encoding") or "") and len(body) >= 1024
        if gz:
            body = gzip.compress(body, 6)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if gz:
            self.send_header("Content-Encoding", "gzip")
        if etag:
            self.send_header("ETag", etag)
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head:
            self.wfile.write(body)
        return True

    def _cookie(self, name):
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        morsel = SimpleCookie(raw).get(name)
        return morsel.value if morsel else None

    def _ip(self) -> str:
        # the proxy on the VPS sets this; straight connections only ever come from this machine
        return (self.headers.get("X-Real-IP") or self.client_address[0]).strip()

    def _send(self, body: str, code=200, ctype="text/html; charset=utf-8", cookies=()):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Robots-Tag", "noindex")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")   # browsers send Origin only with this; outside links stay private
        self.send_header("X-Content-Type-Options", "nosniff")
        if ctype.startswith("text/html"):
            self.send_header("Content-Security-Policy", DESK_CSP)
        for c in cookies:
            self.send_header("Set-Cookie", c)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, data, code=200):
        self._send(json.dumps(data), code, "application/json")

    def _redirect(self, to: str, cookies=()):
        self.send_response(303)
        self.send_header("Location", to)
        for c in cookies:
            self.send_header("Set-Cookie", c)
        self.end_headers()

    def _body(self, limit=65536) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(min(n, limit)) if n else b""

    def _form(self) -> dict:
        body = self._body()
        if (self.headers.get("Content-Type") or "").startswith("application/json"):
            try:
                data = json.loads(body or b"{}")
                return data if isinstance(data, dict) else {}
            except ValueError:
                return {}
        return {k: v[0] for k, v in parse_qs(body.decode(errors="replace")).items()}

    def _same_origin(self) -> bool:
        origin = self.headers.get("Origin") or self.headers.get("Referer")
        if not origin:
            return False
        host = self.headers.get("Host") if self.desk else (self.headers.get("X-Forwarded-Host") or self.headers.get("Host"))
        return urlparse(origin).netloc == host

    def _signed_in(self) -> bool:
        return self.app.valid(self._cookie("bought_admin"))

    def _session_cookie(self, value: str, age: int) -> str:
        secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
        return f"bought_admin={value}; Path=/admin; Max-Age={age}; HttpOnly; SameSite=Strict{secure}"

    # ---------- GET ----------
    def do_GET(self):
        if not self._host_ok():
            return self._send("Misdirected request", 421, "text/plain")
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path.startswith("/api/bought/"):
            return self._proxy()
        if url.path in ("/confirm", "/unsubscribe"):
            return self._send(pages.mail_page(url.path[1:], q.get("t", "")))
        if url.path.startswith("/go/"):
            return self._go(url.path[4:].strip("/"))
        m = re.fullmatch(r"/oauth/([a-z]{1,12})/callback", url.path)
        if m:
            return self._oauth_callback(m.group(1), q)
        if url.path == "/api/discussion":
            return self._discussion(q)
        if url.path == "/api/engagement":
            return self._reader_activity("engagement", q)
        if url.path == "/api/newsroom/stats":
            try:return self._json(self.app.newsroom_totals())
            except (OSError, ValueError, KeyError, sqlite3.Error):
                log.exception('Public newsroom totals unavailable')
                return self._json({'error':'Newsroom totals temporarily unavailable'},503)
        if url.path == "/api/geo":
            # a guess for the sign-up form: the address first, the browser's time zone when the address says nothing; the address itself is not kept
            return self._json({"country": geo.country(self._ip()) or geo.zone_country(q.get("tz", ""))})
        if url.path == "/healthz":
            if not self.desk:
                return self._json({"ok": True})                         # the public learns only that the site is up
            code, cfg = self.app.backend_call("GET", "config")
            return self._json({"ok": True, "ads": "down" if code != 200 else "live" if cfg.get("live") else "simulated"})
        if not self.desk or not (url.path == "/admin" or url.path.startswith("/admin/")):
            self._static = True
            if url.path in WEB_PAGES and self._web_page():
                return None
            return super().do_GET()
        if url.path == "/admin/login":
            return self._send(pages.login(code=bool(self.app.codes)))
        if not self._signed_in():
            return self._redirect("/admin/login")
        return self._admin_get(url.path, q)

    BOTS = re.compile(r"bot|crawl|spider|preview|facebookexternalhit|slack|whatsapp|telegram|discord|linkedin|twitter|bsky|embed|curl|python|go-http|java|okhttp", re.I)

    def _go(self, token):
        """The short link in every post: count the visit (people and link-preview robots apart), then on to the story page."""
        human = not self.BOTS.search(self.headers.get("User-Agent") or "")
        try:
            target = social_store.count_click(self.app.desk(), token, human, self.app.clock()) if re.fullmatch(r"[\w-]{1,16}", token) else None
        except Exception:
            log.exception("social click failed")
            target = None
        return self._redirect(target or "/")

    def _oauth_callback(self, login, q):
        """A network sends the owner back here after the sign-in. Needs a state we issued in the last 15 minutes; says nothing about why it refused."""
        from html import escape
        from .social import accounts as sacc, oauth as soauth
        from .social.platforms import PostError
        def page(text, code=200):
            return self._send(f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Bought</title>'
                              f'<body style="font:16px/1.5 Georgia,serif;max-width:30em;margin:12vh auto;padding:0 1em"><h1>Bought.</h1><p>{escape(text)}</p>', code)
        desk, now = self.app.desk(), self.app.clock()
        if login not in soauth.LOGINS:
            return self._send("Not found", 404, "text/plain")
        st = sacc.take_state(desk, now, q.get("state", ""))
        if not st or st[0] != login:
            return page("That sign-in link has expired. Start again from the desk.", 400)
        if q.get("error") or not q.get("code"):
            return page("The sign-in was cancelled. Nothing was connected.")
        try:
            nets = soauth.connect(desk, now, login, dk.get_settings(desk)["site_url"], q["code"], st[1])
        except PostError as e:
            if login == "instagram":
                # Cloudflare replaces a 502 with its gateway error page. Only show
                # our own permission diagnostics, never an OAuth response.
                detail = str(e) if isinstance(e, soauth.InstagramConnectionError) else "Check the Instagram app and publishing permissions."
                log.warning("Instagram connection failed. %s", detail)
                return page(f"Could not connect Instagram. {detail} The previous connection is unchanged.", 400)
            log.warning("social sign-in %s failed: %s", login, str(e)[:200])
            return page(f"Could not connect: {e}", 502)
        return page("Connected: " + ", ".join(nets) + ". You can close this tab and go back to the desk.")

    def _date(self, q, desk) -> str:
        d = q.get("date") or dk.working_date(desk, self.app.clock())
        datetime.strptime(d, "%Y-%m-%d")
        return d

    def _admin_get(self, path, q):
        app, desk = self.app, self.app.desk()
        try:
            date = self._date(q, desk)
        except ValueError:
            return self._send("Bad date", 400, "text/plain")
        now = app.clock()
        news = app.news() if path in ("/admin/dashboard", "/admin/structure", "/admin/news", "/admin/news.csv", "/admin/reports", "/admin/reports.csv", "/admin/algorithm") else None      # the other pages do not read the stories
        if news is not None:
            dk.mark_published(news, desk)               # the papers that are online say which stories were published
            fates.mark(news)                            # and each paper's own records say what its checks decided, and why
        s = dk.get_settings(desk)
        common = dict(date=date, stage=dk.stage(desk, date), settings=s, row=dk.issue_row(desk, date), job=app.running_job(desk), now=now, message=q.get("m", ""), error=q.get("e", ""))
        if path in ("/admin", "/admin/"):
            return self._redirect("/admin/dashboard")
        if path == "/admin/readers":
            lst = readers.listing(desk, q.get("status", ""), q.get("country", ""), q.get("q", ""), q.get("page") or 1)
            ready = mailer.can_send()
            return self._send(pages.readers_page(over=readers.overview(desk), lst=lst, mail_ready=ready,
                              delivery=mailer.delivery_summary(desk, now) if ready else None,
                              delete_ready=app.has_delete_password(), **common))
        if path in ("/admin/readers/subscribers.csv", "/admin/readers/send-log.csv"):
            return self._mail_csv(desk, path)
        if path == "/admin/settings":
            return self._send(pages.settings_page(**common))
        if path == "/admin/ads":
            code, status = app.backend_call("GET", "admin/status")
            data = app.backend_call("GET", "admin/money")[1] if code == 200 and status.get("live") else {}
            return self._send(pages.ads_page(running=code != 0, status=status, data=data, **common))
        if path == "/admin/log":
            return self._log_page(desk, q, common)
        if path == "/admin/dashboard":
            return self._dashboard(desk, news, q, common)
        if path == "/admin/structure":
            from . import structure_page
            try:
                found = structure_page.gather(desk, news, app.stats.connect(), s, date, now)
            except OverflowError:                            # a date at the very edge of the calendar
                return self._send("Bad date", 400, "text/plain")
            return self._send(structure_page.page(found, common["message"], common["error"]))
        if path in ("/admin/reports", "/admin/reports.csv"):
            from . import reports
            days = int(q["days"]) if q.get("days") in ("1", "7", "30", "90") else 30
            found = reports.gather(desk, news, app.stats.connect(), now, days)
            if path.endswith(".csv"):
                return self._download(reports.as_csv(found).encode(), f'bought-report-{found["first"]}-{days}-days-UTC.csv')
            return self._send(reports.page(found, date, common["message"], common["error"]))
        if path == "/admin/algorithm":
            from . import algorithm_page
            return self._send(algorithm_page.page(algorithm_page.gather(desk, news, date, now, sum(1 for x in app.sources() if getattr(x, "enabled", True))), common["message"], common["error"]))
        if path == "/admin/sops":
            from . import sops
            return self._send(sops.page(date))
        if path == "/admin/interest":                                # part of Home since the tabs were merged
            return self._redirect("/admin/dashboard#interest")
        if path == "/admin/backup":
            return self._send(dash_pages.backup_page({"last": s.get("copy_downloaded_at"), "point": copies.restore_point(), "supa": supabase_backup.status(now)}, date, common["message"], common["error"]))
        if path == "/admin/news":
            return self._send(dash_pages.news_page(dash.all_news(news, app.stats.connect(), q, picked=dk.picked_for(desk, dash.ist_day(now))), date))
        if path == "/admin/news.csv":
            return self._news_csv(news, q)
        if path == "/admin/copy/export":
            return self._copy_export(desk, q)
        if path == "/admin/sources":
            from . import watchlists
            on = [x for x in app.sources() if x.enabled]
            names = lambda x: ["@" + a for a in x_source.accounts()] if x.type == "x" else [name for name, _ in watchlists.feeds(x, desk)] if x.watch else []
            return self._send(spages.sources_page([(x, names(x)) for x in on], self._x_state(app, on, s, now), common["message"], common["error"]))
        if path == "/admin/social":
            return self._social_get(desk, common)
        if path == "/admin/social/instagram-setup":
            from .social import instagram_relay
            if not instagram_relay.setup_open(now):
                return self._send("Not found", 404, "text/plain")
            return self._send(social_pages.instagram_setup((instagram_relay.STAGE / "key").exists()))
        if path == "/admin/social/instagram-check":
            from .social import instagram_service
            if not instagram_service.operator_id():
                return self._send("Not found", 404, "text/plain")
            return self._send(social_pages.instagram_check())
        if path.startswith("/admin/social/connect/"):
            from .social import oauth as soauth
            from .social.platforms import PostError
            login = path.rsplit("/", 1)[-1]
            if login not in soauth.LOGINS:
                return self._send("Not found", 404, "text/plain")
            try:
                return self._redirect(soauth.start(desk, now, login, s["site_url"]))
            except PostError as e:
                return self._redirect(f"/admin/social?e={pages.quote(str(e))}")
        return self._send("Not found", 404, "text/plain")

    def _social_get(self, desk, common):
        from .social import learn as slearn, platforms as spf, schedule, status as sstat, store as sst
        sst.migrate(desk)
        now = common["now"]
        rows = [{"p": p, "m": sst.latest_metrics(desk, p["id"]), "clicks": sst.clicks(desk, p["id"])} for p in sst.posts(desk, limit=160) if p["platform"] in sst.PLATFORMS]
        totals = {}
        for r in rows:
            if r["p"]["status"] == "posted":
                t = totals.setdefault(r["p"]["platform"], {"posts": 0, "likes": 0, "clicks": 0})
                t["posts"] += 1
                t["likes"] += (r["m"]["likes"] or 0) if r["m"] else 0
                t["clicks"] += r["clicks"][0]
        conns = sstat.rows(desk, now, common["settings"]["site_url"], spf.all_platforms(desk=desk, now=now))
        analysis = slearn.analyse(desk, now)
        from .social import accounts as social_accounts
        community = social_accounts.get(desk,'discord_bot')
        latest = desk.execute("SELECT date FROM issues WHERE state='live' ORDER BY live_at DESC LIMIT 1").fetchone()
        return self._send(social_pages.page(rows, conns, sst.settings(desk), analysis, totals, common["message"], common["error"],
                                           community=community, latest=latest["date"] if latest else None,
                                           release=schedule.next_release(desk, now)))

    # ---------- X as a source (adapters/x.py): paid, so off until the owner adds a key and a budget ----------
    def _x_state(self, app, on, settings, now) -> dict:
        state = {"on": any(x.type == "x" for x in on), "accounts": x_source.accounts(), "budget": settings["x_monthly_budget_usd"]}
        if state["on"]:
            news = app.news()
            row = news.execute("SELECT last_error FROM fetch_state WHERE source='X'").fetchone()
            state |= {"spent": x_source.spent(news, now), "error": row["last_error"] if row else ""}
        return state

    def _x_post(self, form, desk, now):
        app, do = self.app, form.get("do")
        go = lambda m: self._redirect("/admin/sources?m=" + pages.quote(m))
        if do == "off":
            for x in [x for x in sourcelist.effective(desk, app.sources_path) if x.type == "x"]:
                sourcelist.toggle(desk, x.name, False, dk.stamp(now), app.sources_path)
            keys.clear("X_BEARER_TOKEN")
            dk.save_settings(desk, {"x_monthly_budget_usd": "0"})
            return go("X is off and its key is removed.")
        if do not in ("on", "budget"):
            raise ValueError("Unknown action.")
        budget = form.get("budget", "").strip()
        if not re.fullmatch(r"\d{1,5}(\.\d{1,2})?", budget) or not 1 <= float(budget) <= 10000:
            raise ValueError("Set a monthly limit between 1 and 10000 dollars.")
        if do == "on":
            key = form.get("key", "").strip().removeprefix("Bearer ").strip()
            if not re.fullmatch(r"[\x21-\x7e]{20,4096}", key):
                raise ValueError("That does not look like an X bearer token. Nothing was saved.")
            if not any(x.type == "x" for x in sourcelist.effective(desk, app.sources_path)):
                sourcelist.reset(desk, "X")                         # it was removed on the desk once: back to the file's entry
            fetcher, src = app.x_fetcher(), next(x for x in sourcelist.effective(desk, app.sources_path) if x.type == "x")
            try:
                x_source.check(app.news(), fetcher, app.cfg(), src.url, key, now)
            except PermissionError as ex:
                raise ValueError(f"X is still off: {ex}.") from None
            finally:
                fetcher.close()
            keys.put("X_BEARER_TOKEN", key)
        dk.save_settings(desk, {"x_monthly_budget_usd": budget})
        if do == "on":
            sourcelist.toggle(desk, src.name, True, dk.stamp(now), app.sources_path)
        return go("X is on. New posts are read within a few minutes, outside the busy reader hours." if do == "on" else "The X limit is saved.")

    def _dashboard(self, desk, news, q, common):
        app, now, s = self.app, common["now"], common["settings"]
        days = int(q["days"]) if q.get("days") in ("7", "30", "90") else 30
        stats = app.stats.connect()
        today = dash.ist_day(now)
        flow = dash.news_flow(news, today, days)
        code, status = app.backend_call("GET", "admin/status")
        ads = {"live": False, "why": "The ads backend is not running." if code == 0 else "Ads are not connected yet."}
        if code == 200 and status.get("live"):
            c, data = app.backend_call("GET", f"admin/stats?days={days}")
            ads = {**data, "live": True} if c == 200 else {"live": False, "why": "The ads numbers could not be read just now."}
        server = dash.server(desk, now)
        warnings = []
        instagram_problem = social_status.instagram_alert(desk, now)
        if instagram_problem:
            warnings.append(("serious", f'{pages.e(instagram_problem)} <a href="/admin/social#social-readiness">Check Instagram delivery</a>.'))
        failing = flow["failing"]
        if failing:
            warnings.append(("warning", f"{len(failing)} source{'s' if len(failing) > 1 else ''} failed on the last fetch: {pages.e(', '.join(failing[:6]))}{'…' if len(failing) > 6 else ''}."))
        if server["failed_week"]:
            warnings.append(("serious", f"{server['failed_week']} job{'s' if server['failed_week'] > 1 else ''} failed or stopped in the last 7 days. <a href=\"/admin/log?job={server['failed_last']}\">See the latest log</a>."))
        due = dk.due_at(common["date"], s)
        left = (due - now).total_seconds()
        if common["stage"] in ("review", "finalized", "failed") and 0 < left < dk.READY_BEFORE.total_seconds():      # before that, the "Next paper" card says how far it is
            warnings.append(("serious", f'The paper of {pages.day(common["date"])} goes online in {int(left // 3600)}h {int(left % 3600 // 60)}m and is not ready yet.'))
        state_file = daily_release.root_for(common["date"]) / "preparation.json"
        prep = json.loads(state_file.read_text()) if state_file.exists() and common["stage"] != "live" else {}
        if prep and (prep.get("release_missed") or prep.get("deadline_missed") or str(prep.get("status", "")).startswith(("blocked", "held"))):
            missed = "missed its release time" if prep.get("release_missed") else "missed its ready-by time" if prep.get("deadline_missed") else "is not moving"
            warnings.append(("serious", f'The paper of {pages.day(common["date"])} {missed}: <b>{pages.e(str(prep.get("status", "")))}</b>. {pages.e(str(prep.get("detail") or ""))}'))
        if not mailer.can_send():
            warnings.append(("warning", 'Mail is not set up, so the paper can\'t be emailed.'))
        if not s["site_url"]:
            warnings.append(("warning", 'The site address is not set. See <a href="/admin/settings">Settings</a>.'))
        if ads.get("live") and int(ads.get("owed_minor") or 0) > 0:
            warnings.append(("warning", f'${int(ads["owed_minor"]) // 100:,} of withdrawals to pay. See <a href="/admin/ads">Ads</a>.'))
        if server["disk_total"] and server["disk_used"] / server["disk_total"] > 0.85:
            warnings.append(("serious", f"The disk is {server['disk_used'] / server['disk_total']:.0%} full."))
        if not server["backup_at"] or (now - server["backup_at"]).total_seconds() > 2 * 86400:
            warnings.append(("warning", "The server has not made its daily backup for 2 days."))
        stop = news.execute("SELECT at FROM usage_events WHERE platform='x' AND event LIKE 'stopped at the cap%' AND at>=? ORDER BY at DESC LIMIT 1", (dk.stamp(now - timedelta(days=1)),)).fetchone()
        if stop:
            warnings.append(("warning", f'X reads stopped at the budget cap ({pages.utc(stop["at"])}).'))
        supa = supabase_backup.status(now)
        if supa and (supa["error"] or supa["stale"]):
            warnings.append(("warning", 'Ads and sign-in accounts are not safely saved. See <a href="/admin/backup">Backup</a>.'))
        body = dash_pages.dashboard(
            r=dash.readers(stats, today, days), flow=flow, subs=dash.subscribers(desk, today, days), ads=ads, warnings=warnings, days=days,
            publish_hour=due.astimezone(timezone.utc).hour, now=now, date=common["date"], paper=dash_pages.paper_card(common["date"], common["stage"], prep, s, now),
            paper_map=paper_map.card(interest_data.paper(days, now)), interest=interest_page.section(interest_data.story_facts(days, now), interest_data.depth(days, now)), production=production_panel.card(common["date"]),
            message=common["message"], error=common["error"])
        return self._send(body)

    def _readers_post(self, action, form, desk, now):
        keep = "&".join(f"{k}={pages.quote(str(form[k]))}" for k in ("status", "country", "q", "page") if form.get(k))
        go = lambda m="", e="": self._redirect("/admin/readers" + ("?" + keep if keep else "") + ("&" if keep else "?") + (f"m={pages.quote(m)}" if m else f"e={pages.quote(e)}"))
        try:
            email = mailer.clean_email(form.get("email", ""))
        except ValueError as ex:
            return go(e=str(ex))
        if action == "delete":
            wrong = self.app.check_delete_password(form.get("password", ""), form.get("again"))
            if wrong:
                return go(e=wrong)
            return go(m=f"{email} is deleted from the list." if mailer.delete(desk, email) else f"{email} was not on the list.")
        if action == "block":
            how = mailer.block(desk, email, now)
            return go(m=f"{email} is blocked: it will never be emailed and cannot sign up again." if how == "blocked" else f"{email} was not on the list. It is blocked in advance now.")
        if action == "unblock":
            return go(m=f"{email} is unblocked. They are marked unsubscribed and must sign up again." if mailer.unblock(desk, email) else f"{email} was not blocked.")
        return go(e="Unknown action.")

    def _mail_csv(self, desk, path):
        """The mailing list or the send log as a CSV file (pipeline/subscriber_file.py)."""
        subs = path.endswith("subscribers.csv")
        data = (subscriber_file.export_subscribers if subs else subscriber_file.export_log)(desk).encode()
        stamp = self.app.clock().astimezone(timezone.utc).strftime("%Y-%m-%d-%H%M")
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="bought-{"subscribers" if subs else "send-log"}-{stamp}-UTC.csv"')
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _mail_import(self):
        """The body is the whole CSV file (up to 64 MB), so it is read here and not by _form."""
        n = int(self.headers.get("Content-Length") or 0)
        if n > 64 << 20:
            return self._json({"error": "That file is too large (64 MB at most)."}, 413)
        body = self.rfile.read(n) if n else b""
        try:
            res = subscriber_file.import_file(self.app.desk(), body.decode("utf-8-sig"), self.app.clock())
        except UnicodeDecodeError:
            return self._json({"error": "That file is not text (UTF-8 CSV)."}, 400)
        except ValueError as e:
            return self._json({"error": str(e)}, 400)
        return self._json({"ok": True, "message": subscriber_file.summary(res), **res})

    def _news_csv(self, news, q):
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["id", "headline", "section", "source", "link", "published_at", "scraped_at", "tag", "what_happened", "readers", "opens", "avg_seconds", "shares", "to_source"])
        page, stats = 1, self.app.stats.connect()
        picked = dk.picked_for(self.app.desk(), dash.ist_day(self.app.clock()))
        while True:
            d = dash.all_news(news, stats, {**q, "page": str(page)}, every=True, picked=picked)
            for x in d["items"]:
                # a cell starting with = + - @ would run as a formula in a spreadsheet
                safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v
                w.writerow([x["id"], safe(x["title"]), x["section"], safe(x["source"]), x["link"], x["published_at"], x["fetched_at"], x["tag"], x["what"], x["readers"], x["reads"], x["avg_secs"] or "", x["shares"], x["sources"]])
            if page >= d["pages"] or page >= 500:
                break
            page += 1
        self._download(out.getvalue().encode(), "bought-news.csv")

    def _download(self, data: bytes, name: str):
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _log_page(self, desk, q, common):
        row = desk.execute("SELECT * FROM jobs WHERE id=?", (q.get("job", "0"),)).fetchone()
        text = ""
        if row and row["log"] and Path(row["log"]).exists():
            text = Path(row["log"]).read_text(errors="replace")[-20000:]
        return self._send(pages.log_page(job=row, text=text, **common))

    # ---------- keep a copy (pipeline/copies.py) ----------
    def _copy_export(self, desk, q):
        app, now = self.app, self.app.clock()
        if not app.copy_lock.acquire(blocking=False):
            return self._redirect("/admin/backup?e=" + pages.quote("A copy is already being made or put back. Try again in a minute."))
        dest = None
        try:
            copies.clean()
            app.stats.flush()                                   # the last few seconds of reader counts go in too
            if supabase_backup.configured():
                try:
                    supabase_backup.refresh(now)                # the ads database rides along; if it fails the last good one does, and the dashboard says so
                except supabase_backup.BackupError:
                    log.exception("supabase backup failed during a copy")
            dest = copies.home() / f".export-{secrets.token_hex(8)}.zip"
            copies.export(dest, now)
        except (copies.CopyError, OSError, sqlite3.Error) as e:
            if dest:
                dest.unlink(missing_ok=True)
            log.exception("copy export failed")
            return self._redirect("/admin/backup?e=" + pages.quote(f"The copy could not be made: {e}"))
        finally:
            app.copy_lock.release()
        name = f"bought-copy-{now.astimezone(timezone.utc).strftime('%Y-%m-%d-%H%M')}-UTC.zip"
        token = q.get("t", "")
        f = open(dest, "rb")
        size = os.fstat(f.fileno()).st_size
        dest.unlink(missing_ok=True)                            # the open file still reads; the server keeps no copy, even mid-download
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Content-Length", str(size))
            self.send_header("X-Content-Type-Options", "nosniff")
            if re.fullmatch(r"[a-z0-9]{1,16}", token):           # tells the page the download has started
                self.send_header("Set-Cookie", f"bought_copy={token}; Path=/admin; Max-Age=120; SameSite=Strict")
            self.end_headers()
            shutil.copyfileobj(f, self.wfile, 1 << 20)
            desk.execute("INSERT INTO settings (key, value) VALUES ('copy_downloaded_at', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (dk.stamp(now),))
        except (BrokenPipeError, ConnectionResetError):
            log.warning("copy download stopped by the browser")
        finally:
            f.close()

    def _copy_check(self):
        """The browser sends the chosen file as the whole body. Saved, then checked file by file; nothing changes yet."""
        app = self.app
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0:
            return self._json({"error": "No file came with the upload."}, 400)
        if not app.copy_lock.acquire(blocking=False):
            self._drain(n)
            return self._json({"error": "A copy is already being made or put back. Try again in a minute."}, 409)
        path = None
        try:
            base = copies.home()
            copies.clean()
            for old in base.glob(".upload-*.zip"):
                old.unlink(missing_ok=True)                    # only the latest upload waits to be confirmed
            if copies._free(base) < 2 * n + copies.SPARE:
                self._drain(n)
                return self._json({"error": f"Not enough free disk for this copy: it needs about {copies.size(2 * n + copies.SPARE)}, {copies.size(copies._free(base))} is free."}, 507)
            token = secrets.token_hex(16)
            path = base / f".upload-{token}.zip"
            got = 0
            with open(path, "wb") as f:
                while got < n:
                    chunk = self.rfile.read(min(1 << 20, n - got))
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
            if got != n:
                path.unlink(missing_ok=True)
                return self._json({"error": "The upload was cut short. Try again."}, 400)
            info = copies.summary(copies.check(path))
            return self._json({"ok": True, "id": token, "facts": dash_pages.copy_facts(info), "made": dash_pages.copy_facts(info)[0][1]})
        except copies.CopyError as e:
            if path:
                path.unlink(missing_ok=True)
            return self._json({"error": str(e)}, 400)
        except OSError as e:
            if path:
                path.unlink(missing_ok=True)
            return self._json({"error": f"The upload could not be saved: {e}"}, 500)
        finally:
            app.copy_lock.release()

    def _drain(self, n: int) -> None:
        left = n
        while left > 0:
            chunk = self.rfile.read(min(1 << 20, left))
            if not chunk:
                break
            left -= len(chunk)

    def _copy_hold(self, work):
        """Runs `work` with the clock, new jobs and the reader counter paused, so nothing writes while the data is swapped."""
        app = self.app
        if not app.copy_lock.acquire(blocking=False):
            raise copies.CopyError("A copy is already being made or put back. Try again in a minute.")
        try:
            app.stats.flush()
            with app.tick_lock, app.job_lock, app.stats.write_lock:
                desk = app.desk()
                job = app.running_job(desk)
                if job:
                    raise copies.CopyError(f"A job is running ({job['kind']}). Wait for it to finish, then import.")
                if app.fast is not None and app.fast.poll() is None:
                    raise copies.CopyError("The fast lane is fetching. Try again in a minute.")
                result = work()
                app.fail_old_jobs()                         # a copy made mid-build shows that build as stopped, with Retry
                return result
        finally:
            app.copy_lock.release()

    def _copy_import(self, form):
        token = str(form.get("id", ""))
        if not re.fullmatch(r"[0-9a-f]{32}", token):
            return self._json({"error": "Choose the file again."}, 400)
        upload = copies.home() / f".upload-{token}.zip"
        if not upload.exists():
            return self._json({"error": "That upload is gone. Choose the file again."}, 400)
        try:
            info = self._copy_hold(lambda: copies.import_copy(upload, self.app.clock()))
        except copies.CopyError as e:
            return self._json({"error": str(e)}, 400)
        except (OSError, sqlite3.Error) as e:
            log.exception("copy import failed")
            return self._json({"error": f"Importing failed: {type(e).__name__}: {e}"}, 500)
        upload.unlink(missing_ok=True)
        made = dash_pages.copy_facts(info)[0][1]
        return self._json({"ok": True, "message": f"Done. This server now holds the copy made {made}: {info['files']:,} files, all checked. What was here before is kept, so you can undo it from the dashboard."})

    def _copy_undo(self):
        try:
            self._copy_hold(lambda: copies.undo_import(self.app.clock()))
        except copies.CopyError as e:
            return self._redirect("/admin/backup?e=" + pages.quote(str(e)))
        except (OSError, sqlite3.Error) as e:
            log.exception("copy undo failed")
            return self._redirect("/admin/backup?e=" + pages.quote(f"Undo failed: {type(e).__name__}: {e}"))
        return self._redirect("/admin/backup?m=" + pages.quote("Back to how this server was before. (That step can be undone too.)"))

    # ---------- POST ----------
    def do_POST(self):
        if not self._host_ok():
            self._body()
            return self._send("Misdirected request", 421, "text/plain")
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/api/discussion":
            return self._discussion(q, write=True)
        if url.path in ("/api/engagement", "/api/reading-progress"):
            return self._reader_activity(url.path.removeprefix("/api/"), q, write=True)
        if url.path == "/api/subscribe":
            return self._subscribe()
        if url.path == "/api/hit":
            return self._hit()
        if url.path == "/api/tip":
            return self._tip()
        if url.path == "/api/mail-events" or url.path.startswith("/api/mail-events/"):
            return self._mail_events(url.path[len("/api/mail-events/"):])
        if url.path.startswith("/api/bought/"):
            return self._proxy()
        if url.path in ("/confirm", "/unsubscribe"):
            return self._mail_action(url.path[1:], q)
        if not self.desk:
            self._body()
            return self._send("Not found", 404, "text/plain")
        if url.path == "/admin/login":
            return self._login()
        if not url.path.startswith("/admin/"):
            return self._send("Not found", 404, "text/plain")
        if not self._signed_in():
            return self._json({"error": "sign in"}, 401)
        if not self._same_origin():
            self._body()
            return self._json({"error": "refused"}, 403)
        if (ROOT / ".deploying").exists():
            self._body()
            return self._json({"error": "A deployment is in progress. Try again shortly."}, 503)
        if url.path == "/admin/readers/import":
            return self._mail_import()
        if url.path == "/admin/copy/check":
            return self._copy_check()                    # its body is the whole file: read before _form could
        return self._admin_post(url.path)

    def _proxy(self):
        """Readers and providers reach the backend through this one address. /admin/* on it stays private."""
        path = urlparse(self.path).path
        if path.startswith(("/api/bought/admin", "/api/bought/cron")):
            self._body()
            return self._json({"error": "Not found."}, 404)
        size = int(self.headers.get("Content-Length") or 0)
        if size > PROXY_MAX_BODY:
            return self._json({"error": "Request is too large."}, 413)
        body = self.rfile.read(size) if size else None
        headers = {h: self.headers[h] for h in PROXY_HEADERS if self.headers.get(h)}
        headers["X-Forwarded-For"] = self._ip()
        conn = http.client.HTTPConnection("127.0.0.1", BACKEND_PORT, timeout=120)
        try:
            conn.request(self.command, self.path, body, headers)
            r = conn.getresponse()
            data = r.read()
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in ("transfer-encoding", "connection", "date", "keep-alive", "content-length"):
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (OSError, http.client.HTTPException):
            if path == "/api/bought/config":
                return self._json({"live": False})
            return self._json({"error": "Advertising is not connected yet."}, 503)
        finally:
            conn.close()

    def _discussion(self, q, write=False):
        issue, thread = q.get("issue", ""), q.get("thread")
        reader = discussion.reader_key(self.headers.get("Authorization", ""))
        conn = None
        try:
            if write:
                if not self._same_origin() or not reader:
                    raise discussion.DiscussionError("Use Bought to post to this discussion.", 403)
                if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                    raise discussion.DiscussionError("Expected a JSON request.", 415)
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= 8192:
                    raise discussion.DiscussionError("Invalid discussion request size.", 413)
                data = self._form()
                if not thread:
                    raise discussion.DiscussionError("Choose a discussion.")
                if not self.app.comment_actions.allow(self._ip()):
                    raise discussion.DiscussionError("Too many discussion requests. Try again shortly.", 429)
                if data.get("action") == "post" and not self.app.comment_posts.allow(reader):
                    raise discussion.DiscussionError("You’re commenting quickly. Try again in a few seconds.", 429)
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", issue):
                raise discussion.DiscussionError("Edition not found.", 404)
            try:
                page = self.app.issue_page(issue)
            except FileNotFoundError:
                raise discussion.DiscussionError("Edition not found.", 404) from None
            if thread not in (None, "issue") and not any(story.get("uid") == thread for story in page["stories"]):
                raise discussion.DiscussionError("Article not found in this edition.", 404)
            conn = discussion.connect(dk.data_dir() / "discussion.db")
            if write:
                result = discussion.write(conn, issue, thread, reader, data, int(self.app.clock().timestamp() * 1000))
            else:
                result = discussion.snapshot(conn, issue, thread, reader)
            return self._json(result)
        except discussion.DiscussionError as e:
            return self._json({"error": str(e)}, e.status)
        except (OSError, ValueError, sqlite3.Error):
            log.exception("Discussion unavailable")
            return self._json({"error": "Discussion is temporarily unavailable. Please try again."}, 503)
        finally:
            if conn is not None:
                conn.close()

    def _reader_activity(self, kind, q, write=False):
        reader = discussion.reader_key(self.headers.get("Authorization", ""))
        editions = {}

        def edition(date):
            if not isinstance(date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
                raise reader_activity.ActivityError("Edition not found.", 404)
            if date not in editions:
                try:
                    editions[date] = self.app.issue_page(date)
                except FileNotFoundError:
                    raise reader_activity.ActivityError("Edition not found.", 404) from None
            return editions[date]

        conn = None
        try:
            data = None
            if write:
                if not self._same_origin() or not reader:
                    raise reader_activity.ActivityError("Open Bought to continue.", 403)
                if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                    raise reader_activity.ActivityError("Expected a JSON request.", 415)
                if not 0 < int(self.headers.get("Content-Length") or 0) <= 65536:
                    raise reader_activity.ActivityError("Invalid request size.", 413)
                data = self._form()
                if not self.app.reader_updates.allow(self._ip()):
                    raise reader_activity.ActivityError("Too many requests. Try again shortly.", 429)
            conn = reader_activity.connect(dk.data_dir() / "reader_activity.db")
            if kind == "engagement":
                day = q.get("issue")
                result = reader_activity.engagement(conn, day, edition(day), reader, data)
            else:
                result = reader_activity.reading_progress(conn, reader, data, int(self.app.clock().timestamp()), edition)
            return self._json(result)
        except reader_activity.ActivityError as e:
            return self._json({"error": str(e)}, e.status)
        except (OSError, ValueError, sqlite3.Error):
            log.exception("Reader activity unavailable")
            return self._json({"error": "Temporarily unavailable. Please try again."}, 503)
        finally:
            if conn is not None:
                conn.close()

    def _hit(self):
        """A reader count from the page (js/stats.js). Always answers 204 with nothing, counted or not."""
        body = self._body(2048)
        if not (self.headers.get("Origin") and not self._same_origin()) and self.app.hits.allow(self._ip()):
            try:
                hit = json.loads(body or b"{}")
            except ValueError:
                hit = None
            if isinstance(hit, dict):
                self.app.stats.add(hit, self._ip(), self.headers.get("User-Agent") or "", self.app.clock())
        self.send_response(204)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _tip(self):
        """A reader's tip: up to 2 links, a short note, an optional email. Only from our own pages (Origin), a honeypot field,
        a rate limit on a salted hash, a 4 KB cap. The answer never repeats what was sent, and a tip is never shown to readers."""
        app = self.app
        size = int(self.headers.get("Content-Length") or 0)
        if size > tipbox.MAX_BODY:
            return self._json({"error": "That is too long."}, 413)
        form = self._form()
        if not self.headers.get("Origin") or not self._same_origin():
            return self._json({"error": "refused"}, 403)
        thanks = {"ok": True, "message": "Thank you. We read every tip."}
        if form.get("website"):                                   # the honeypot: people never see it, bots fill it in
            return self._json(thanks)
        key = tipbox.limiter_key(self._ip(), app.tip_salt())        # first: a new day's salt also starts a new limiter
        if not app.tips.allow(key):
            return self._json({"error": "Too many tips for now. Please try again later."}, 429)
        try:
            tipbox.submit(app.desk(), form, app.clock())
        except tipbox.TipError as e:
            return self._json({"error": str(e)}, 400)
        return self._json(thanks)

    def _subscribe(self):
        app = self.app
        form = self._form()
        if self.headers.get("Origin") and not self._same_origin():
            return self._json({"error": "refused"}, 403)
        if not app.signups.allow(self._ip()):
            return self._json({"error": "Too many tries. Please try again later."}, 429)
        try:
            tz, country = mailer.clean_timezone(form.get("timezone", "")), mailer.clean_country(form.get("country", ""))
            country = country or geo.country(self._ip()) or geo.zone_country(tz or "")      # the form's box can be empty or hidden: the readers list by country must not depend on it
            reader = mailer.subscribe(app.desk(), form.get("email", ""), app.clock(), country or "", tz or "")
        except ValueError as e:
            return self._json({"error": str(e)}, 400)
        if reader["status"] != "confirmed":
            return self._json({"error": "This address cannot subscribe."}, 403)
        # the answer is the same for a new and a known address, so the form can't be used to check who subscribes
        return self._json({"ok": True, "message": "You're subscribed. The daily issue will reach you in your morning."})

    def _mail_events(self, secret=""):
        """Bounces and spam complaints from the mail service. Amazon SES arrives through SNS at /api/mail-events/<our secret>;
        a service that signs its messages (Resend) arrives at /api/mail-events. Anything else is refused."""
        body = self._body(1 << 20)
        token = os.environ.get("BOUGHT_MAIL_WEBHOOK_SECRET", "")
        app = self.app
        try:
            event = json.loads(body)
        except ValueError:
            event = None
        if not isinstance(event, dict):
            return self._json({"error": "bad body"}, 400)
        if secret:
            ses_token = os.environ.get("BOUGHT_SES_WEBHOOK_SECRET", "") or token
            if not ses_token or not hmac.compare_digest(secret, ses_token):
                return self._json({"error": "not allowed"}, 401)
            topic = os.environ.get("BOUGHT_SES_TOPIC_ARN", "")
            if not mailer.verify_sns(event, topic):
                return self._json({"error": "not signed by the configured SNS topic"}, 401)
            url = mailer.sns_confirm_url(event)
            if url:
                try:
                    urllib.request.urlopen(url, timeout=15).read(1024)
                except Exception:
                    log.exception("could not confirm the SNS topic")
                    return self._json({"error": "could not confirm"}, 502)
                return self._json({"confirmed": True})
            n = mailer.handle_ses(app.desk(), event, app.clock(), topic)
            return self._json({"stopped": n})
        if not mailer.verify_webhook(token, self.headers, body):
            return self._json({"error": "not signed"}, 401)
        return self._json({"stopped": mailer.handle_event(app.desk(), event, app.clock())})

    def _mail_action(self, action, q):
        token = q.get("t", "")
        form = self._form()
        desk, now = self.app.desk(), self.app.clock()
        if action == "confirm":
            tz = mailer.clean_timezone(form.get("timezone", ""))
            done = mailer.confirm(desk, token, now, geo.zone_country(tz or "") or geo.country(self._ip()), tz or "")
        else:
            done = mailer.unsubscribe(desk, token, now)
        return self._send(pages.mail_done(action, done))

    def _login(self):
        form, codes = self._form(), self.app.codes
        if not self.app.logins.allow(self._ip()):
            return self._send(pages.login("Too many tries. Wait 15 minutes.", code=bool(codes)), 429)
        if not self._same_origin():
            return self._send(pages.login("Open the desk again and sign in from there.", code=bool(codes)), 403)
        if not self.app.password_ok(form.get("password", "")):
            return self._send(pages.login("The password is incorrect. Check for extra spaces when pasting.", code=bool(codes)), 401)
        # Do not consume a valid one-time code when the password is wrong.
        if codes and not codes.verify(form.get("code", "")):
            return self._send(pages.login("The authenticator code is incorrect, expired or already used. Enter the current six-digit code for Bought in your authenticator app. If you just tried it, wait for the next code.", code=True), 401)
        return self._redirect("/admin/dashboard", [self._session_cookie(self.app.session(), SESSION_HOURS * 3600)])

    def _admin_post(self, path):
        app, form = self.app, self._form()
        desk, now = app.desk(), app.clock()
        date = form.get("date") or dk.working_date(desk, now)
        # The Structure page always shows the coming paper, so its answer carries no date to stay pinned to
        back = lambda page, **kw: self._redirect(f"/admin{page}?" + "&".join([*([] if page in ("/structure", "/algorithm") else [f"date={pages.quote(date)}"]), *(f"{k}={pages.quote(v)}" for k, v in kw.items())]))
        try:
            datetime.strptime(date, "%Y-%m-%d")
            if path in ("/admin/readers/block", "/admin/readers/unblock", "/admin/readers/delete"):
                return self._readers_post(path.rsplit("/", 1)[1], form, desk, now)
            if path == "/admin/copy/import":
                return self._copy_import(form)
            if path == "/admin/copy/undo":
                return self._copy_undo()
            if path == "/admin/logout":
                return self._redirect("/admin/login", [self._session_cookie("", 0)])
            if path == "/admin/ads/withdrawal":
                code, res = app.backend_call("POST", "admin/withdrawal", {"id": form.get("id", "")})
                return self._redirect("/admin/ads?" + (f"m={pages.quote('Marked as paid.')}" if code == 200 else f"e={pages.quote(res.get('error') or 'That did not save. Try again.')}"))
            if path == "/admin/settings":
                dk.save_settings(desk, form)
                app.write_label(desk)
                return back(BACK.get(form.get("back"), "/settings"), m="Saved.")
            if path == "/admin/money":
                from . import reports
                days = form.get("days") if form.get("days") in ("1", "7", "30", "90") else "30"
                try:
                    reports.save_money(desk, form.get("month", ""), form)
                except ValueError:
                    return self._redirect(f"/admin/reports?days={days}&e={pages.quote('Type amounts as plain numbers, like 12 or 12.50.')}#money")
                return self._redirect(f"/admin/reports?days={days}&m={pages.quote('Saved.')}#money")
            if path == "/admin/sources/x":
                return self._x_post(form, desk, now)
            if path.startswith("/admin/social/"):
                return self._social_post(path, form, desk, now)
        except (ValueError, PermissionError, KeyError, OSError) as e:
            if path.startswith("/admin/social/"):
                return self._redirect(f"/admin/{'structure' if form.get('back') == 'structure' else 'social'}?e={pages.quote(str(e))}")
            target = {"/admin/settings": BACK.get(form.get("back"), "/settings"), "/admin/sources/x": "/sources"}.get(path, "/dashboard")
            return back(target, e=str(e))
        return self._send("Not found", 404, "text/plain")


def _social_post_impl(self, path, form, desk, now):
    from .social import accounts as saccounts, learn as slearn, platforms as spf, run as srun, status as sstat, store as sst
    go = lambda m: self._redirect(f"/admin/{'structure' if form.get('back') == 'structure' else 'social'}?m={pages.quote(m)}")
    if path in ("/admin/social/credentials", "/admin/social/community", "/admin/social/instagram-check",
                "/admin/social/instagram-setup"):
        # Some browsers fill the desk login even when a form asks them not to.
        # Never forward that login to a provider, including for a token check.
        for field in ("system_token", "app_password", "bot_token", "webhook", "relay_key"):
            value = form.get(field, "")
            if value and (self.app.password_ok(value) or self.app.password_ok(value.strip())):
                raise ValueError("Clear autofill and paste the credential issued by the social platform.")
    if path == "/admin/social/instagram-setup":
        from .social import instagram_relay
        if not instagram_relay.setup_open(now):
            return self._send("Not found", 404, "text/plain")
        try:
            if form.get("action") == "connect":
                # A cross-origin redirect after a POST is blocked by form-action 'self'.
                # Keep that protection and let the owner follow a verified HTTPS link.
                return self._send(social_pages.instagram_authorize(instagram_relay.login_url(now)))
            instagram_relay.stage_key(now, form.get("relay_key", "").strip())
        except instagram_relay.RelayError as exc:
            return self._send(social_pages.instagram_setup((instagram_relay.STAGE / "key").exists(), str(exc)), 400)
        except (OSError, KeyError, AttributeError, TypeError, ValueError):
            return self._send("Could not verify the publishing profile.", 400, "text/plain")
        return self._redirect(path)
    if path == "/admin/social/instagram-check":
        from .social import instagram_service
        if not instagram_service.operator_id():
            return self._send("Not found", 404, "text/plain")
        grant = form.get("system_token", "").strip()
        if not grant or len(grant) > 8192:
            raise ValueError("Enter the grant from Bought Media Publisher.")
        return self._send(social_pages.instagram_check(instagram_service.check_integration(grant)))
    if path == '/admin/social/credentials':
        platform=form.get('platform')
        if platform=='discord':
            hook=form.get('webhook','').strip()
            if not re.fullmatch(r'https://(?:discord|discordapp)\.com/api/webhooks/\d+/[\w.-]+',hook):raise ValueError('Use a Discord incoming webhook URL')
            net=spf.Discord();net.hook=lambda:hook
            try:name=net.check()
            except spf.PostError:raise ValueError('Discord webhook could not be verified; check its URL and channel access') from None
            saccounts.save(desk,now,'discord',name=name,access_token=hook)
        elif platform=='bluesky':
            handle=form.get('handle','').strip().removeprefix('@');password=form.get('app_password','').strip()
            if not handle or not password:raise ValueError('Bluesky handle and app password are required')
            net=spf.Bluesky();net.handle=handle;net.password=password
            try:name=net.check()
            except spf.PostError:raise ValueError('Bluesky sign-in could not be verified; check the handle and app password') from None
            saccounts.save(desk,now,'bluesky',name=name,access_token=password,settings={'handle':handle})
        elif platform == 'instagram':
            from .social import instagram_service
            instagram_service.connect(desk, now, form.get('system_token', '').strip())
        else:raise ValueError('Unknown credential connection')
        return go(f'{platform} connected and checked.')
    if path == '/admin/social/community':
        from .social import brand
        from .community import DiscordCommunity
        token=form.get('bot_token','').strip();guild=form.get('guild_id','').strip()
        if guild != brand.DISCORD_SERVER:
            raise ValueError("Only the Bought Media Discord server is allowed.")
        previous=saccounts.get(desk,'discord_bot')
        prior=dict(previous['settings']) if previous and previous['external_id']==guild else {}
        delivery=saccounts.get(desk,'discord')
        if delivery and delivery['settings'].get('guild_id')==guild:
            prior['webhook']=delivery['access_token']
        setup=DiscordCommunity(token,guild).setup(prior)
        hook=setup.pop('webhook')
        saccounts.save(desk,now,'discord_bot',name=setup['guild_name'],external_id=guild,access_token=token,settings=setup)
        saccounts.save(desk,now,'discord',name=setup['guild_name']+' · '+setup['delivery_channel_name'],access_token=hook,settings={'guild_id':guild})
        return go('Discord channels, welcome/rules and daily-video webhook are ready. Assign human moderators in Discord.')
    if path == "/admin/social/settings":
        if "release_at" in form or any(f"video_{i}" in form for i in range(1, 4)):
            from .social import schedule
            slots = schedule.offsets(schedule.next_release(desk, now), form)
            sst.save_settings(desk, {"slots": slots})
            return go("Video times saved for the next release. The existing queue stays unchanged.")
        vals = {k: form[k] for k in ("auto_post", "slots", "explore") if k in form}
        if "explore" in vals:
            vals["explore"] = str(min(max(float(vals["explore"]), 0.0), 1.0))
        if form.get("channels") == "1" or any(f"max_{p}" in form for p in sst.PLATFORMS):
            for p in sst.PLATFORMS:
                vals[f"enabled_{p}"] = "1" if form.get(f"enabled_{p}") == "1" else "0"
                if f"max_{p}" in form:
                    vals[f"max_{p}"] = str(min(max(int(form[f"max_{p}"]), 0), 10))
        sst.save_settings(desk, vals)
        return go("Posting is on." if vals.get("auto_post") == "1" else "Posting is off." if vals.get("auto_post") == "0" else "Saved.")
    if path == "/admin/social/plan":
        n = srun.plan_live(desk, now, dk.get_settings(desk)["site_url"], dk.public_dir())
        return go(f"Planned {n} posts for the current edition." if n else "No new eligible videos to plan.")
    if path in ("/admin/social/post", "/admin/social/skip"):
        p = desk.execute("SELECT * FROM social_posts WHERE id=?", (int(form.get("id", "0")),)).fetchone()
        if not p or p["status"] not in ("planned", "failed"):
            raise ValueError("That post cannot be changed now.")
        if path.endswith("skip"):
            desk.execute("UPDATE social_posts SET status='skipped', error='Skipped on the desk.' WHERE id=?", (p["id"],))
            return go("Skipped.")
        r = srun.post_one(desk, p, now, spf.all_platforms(desk=desk, now=now))
        if r == "waiting":
            state = desk.execute("SELECT status FROM social_posts WHERE id=?", (p["id"],)).fetchone()[0]
            if state in ("sending", "submitted"):
                return go("The upload is awaiting confirmation. No further action is needed.")
            if state == "restricted":
                return go("Check the existing upload on the network before any retry.")
            if state == "skipped":
                return go("This video is outside the current public edition or posting window.")
            return go("Check the channel, account and posting settings. No new post was sent.")
        return go({"posted": "Posted.", "manual": "Use Mark as posted after sharing the Snapchat draft.", "failed": "It failed. The reason is in the Status column."}[r])
    if path == "/admin/social/check":
        net = spf.all_platforms(desk=desk, now=now).get(form.get("platform", ""))
        if not net:
            raise ValueError("Unknown network.")
        try:
            if isinstance(net, (spf.Facebook, spf.Threads)):
                from .social import session
                if not session.meta_ready(net, now, force=True):
                    raise ValueError("Meta could not verify the Bought account. Check developer access and try again.")
                return go(f"{sstat.LABELS[net.name]} verified for Bought Media.")
            return go(f"{net.name}: connected as {spf.check_account(net)}.")
        except (spf.PostError, KeyError, ValueError) as e:
            raise ValueError(str(e)) from None
    if path == "/admin/social/disconnect":
        if form.get("platform") not in sst.PLATFORMS:
            raise ValueError("Unknown network.")
        saccounts.disconnect(desk, form["platform"])
        return go(f"{form['platform']} disconnected.")
    if path == "/admin/social/account":
        plat = form.get("platform", "")
        a = saccounts.get(desk, plat)
        if not a:
            raise ValueError("Connect that network first.")
        patch = {}
        if "choice" in form:
            if form["choice"] not in [c["id"] for c in a["settings"].get("choices", [])]:
                raise ValueError("That choice is not on the account.")
            patch["choice"] = form["choice"]
        if "subreddit" in form:
            sub = form["subreddit"].strip().removeprefix("r/")
            if not re.fullmatch(r"[A-Za-z0-9_]{2,21}", sub):
                raise ValueError("A subreddit is letters, numbers and underscores, like u_yourname or technology.")
            patch["subreddit"] = sub
        if "privacy" in form:
            if form["privacy"] not in sstat.PRIVACY.get(plat, ()):
                raise ValueError("That privacy setting does not exist for this network.")
            patch["privacy"] = form["privacy"]
        from .social import brand
        if not brand.matches(plat, {**a, "settings": {**a["settings"], **patch}}):
            raise ValueError(brand.reason(plat))
        saccounts.set_settings(desk, plat, patch)
        return go("Saved.")
    if path == "/admin/social/mark":
        p = desk.execute("SELECT * FROM social_posts WHERE id=?", (int(form.get("id", "0")),)).fetchone()
        if not p or p["platform"] != "snapchat" or p["status"] != "planned":
            raise ValueError("That post cannot be marked.")
        link = (form.get("url") or "").strip()
        if link and not link.startswith("https://"):
            raise ValueError("The address must start with https://")
        desk.execute("UPDATE social_posts SET status='posted', posted_at=?, url=? WHERE id=?", (sst.stamp(now), link or None, p["id"]))
        return go("Marked as posted.")
    if path == "/admin/social/metrics":
        return go(f"Read {srun.refresh_metrics(desk, now, force=True)} sets of numbers.")
    if path == "/admin/social/learn":
        return go(slearn.write(desk, now) and "Learned from the numbers so far.")
    raise ValueError("Unknown action.")


Handler._social_post = _social_post_impl


class Server(ThreadingHTTPServer):
    """The standard library waits with 5 connections queued and refuses the rest: a page opens dozens at once, and
    06:00 UTC brings everyone together."""
    request_queue_size = 1024
    daemon_threads = True


class PublicHandler(Handler):
    """What the internet reaches (through Caddy): the site, subscribing, mail links, the ads API and its webhooks.
    There is no admin here at all: every admin path is just a missing file."""
    desk = False


def serve(host: str, port: int, config=None, sources=None, desk_host: str = "127.0.0.1", desk_port: int = DESK_PORT) -> int:
    app = App(config=config, sources=sources)
    geo.refresh_in_background()                      # the country list for the sign-up form, when missing or two weeks old
    backend = app.start_backend()
    if backend:
        atexit.register(backend.terminate)
    if app.start_web():
        atexit.register(lambda: app.web and app.web.terminate())     # the one running now, after any restart
    Handler.app = app
    server = Server((host, port), partial(PublicHandler, directory=str(dk.public_dir())))
    desk = Server((desk_host, desk_port), partial(Handler, directory=str(dk.public_dir())))
    threading.Thread(target=desk.serve_forever, daemon=True).start()

    def clock():
        while True:
            try:
                app.tick()
            except Exception:
                log.exception("clock tick failed")
            time.sleep(15)
    threading.Thread(target=clock, daemon=True).start()
    stop = threading.Event()
    threading.Thread(target=app.stats.run, args=(stop,), daemon=True).start()
    atexit.register(app.stats.flush)                                    # the last few seconds of counts survive a restart
    # systemd stops the service with SIGTERM: leave through sys.exit so atexit stops the backend too
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    print(f"Site:  http://{host}:{port}/\nDesk:  http://{desk_host}:{desk_port}/admin  (private: reach it through an SSH tunnel or Tailscale, never the public address)", flush=True)
    if not app.codes:
        print("Desk sign-in is password only: set BOUGHT_ADMIN_TOTP for a code from an authenticator app (deploy/setup.sh does).", flush=True)
    if not os.environ.get("BOUGHT_ADMIN_PASSWORD"):
        print(f"Admin password is in {dk.data_dir() / 'admin_password.txt'}", flush=True)
    server.serve_forever()
    return 0
