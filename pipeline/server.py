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
from . import analytics, copies, readers, subscriber_file, supabase_backup, dashboard as dash, dash_pages
from . import db, desk as dk, discussion, geo, mailer, daily_release, reader_activity
from . import security as sec
from .config import load_config, load_sources
from .funnel import publish as fp
from . import r2
from .social import run as social_run, store as social_store
from . import keys as source_keys, signals as sig, source_pages as spages, sourcelist, tips as tipbox

ROOT = dk.ROOT
sys.path.insert(0, str(ROOT))
from serve_local import RangeHandler  # noqa: E402

log = logging.getLogger(__name__)
SESSION_HOURS = 12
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
from .editorial import desk_pages as ed_pages                                   # noqa: E402
DESK_CSP = sec.desk_csp([sec.script_hash(pages.LOGIN_JS), sec.script_hash(pages.REVIEW_JS), sec.script_hash(dash_pages.TIP_JS), sec.script_hash(dash_pages.COPY_JS), sec.script_hash(pages.LIST_JS), sec.script_hash(pages.READERS_JS), sec.script_hash(ed_pages.COPY_JS)])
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
        """The sources file plus the desk's edits (Sources page)."""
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

    def password_ok(self, value: str) -> bool:
        return hmac.compare_digest(hashlib.sha256((value or "").encode()).digest(), hashlib.sha256(self.password.encode()).digest())

    # ---------- jobs: funnel steps, one at a time, in their own process ----------
    def fail_old_jobs(self):
        """A job can't outlive the server's knowledge of it: after a restart it shows as stopped, with Retry on the page."""
        desk = self.desk()
        desk.execute("UPDATE jobs SET status='stopped', ended_at=? WHERE status='running'", (dk.stamp(self.clock()),))
        desk.execute("UPDATE issues SET state='failed', error='The server restarted during this step. Retry carries on where it stopped.' WHERE state='building'")

    def _spawn(self, kind: str, issue, log_path: Path):
        if kind == "explainer":                       # the desk re-rendering one story: issue carries "date story theme|rules"
            date, story, how = (issue.split(" ") + ["", ""])[:3]
            args = ["explainer", "rerender", "--issue", date, "--story", story] + (["--rules"] if how == "rules" else ["--theme", how] if how else [])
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

    def send_emails(self, desk, date: str, manual: bool = False) -> dict:
        """Skips quietly, with the reason on the dashboard, until mail and the site address are set. In morning mode (the default) going live
        sends nothing: the timer on the server (`python -m pipeline mail-morning`) sends to each reader in their own morning. The desk's
        Send button (manual) still sends to everyone who has not had this issue."""
        settings = dk.get_settings(desk)
        if settings["mail_mode"] == "morning" and not manual:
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
        news = app.news()
        s = dk.get_settings(desk)
        common = dict(date=date, stage=dk.stage(desk, date), settings=s, row=dk.issue_row(desk, date), job=app.running_job(desk), now=now, message=q.get("m", ""), error=q.get("e", ""))
        if path in ("/admin", "/admin/"):
            names = [x.name for x in app.sources()]
            jobs = desk.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT 12").fetchall()
            issues = desk.execute("SELECT * FROM issues ORDER BY date DESC LIMIT 10").fetchall()
            data = dk.overview(news, desk, date, now, names)
            state_file = daily_release.root_for(date)/'preparation.json'
            data['preparation'] = json.loads(state_file.read_text()) if state_file.exists() else None
            return self._send(pages.dashboard(data=data, jobs=jobs, issues=issues, mail_ready=mailer.can_send(), **common))
        if path == "/admin/review":
            if common["stage"] != "review":
                return self._redirect(f"/admin/final?date={date}")
            return self._send(pages.review(board=dk.board(news, desk, date), **common))
        if path == "/admin/final":
            stories = dk.final_stories(news, desk, date)
            return self._send(pages.final(stories=stories, due=dk.due_at(date, s), editorial=self._editorial_block(desk, news, date, stories, common), **common))
        if path in ("/admin/import", "/admin/library-requests", "/admin/entities", "/admin/context", "/admin/editorial/file", "/admin/editorial/thumb", "/admin/picker/zip"):
            return self._editorial_get(path, q, desk, news, date, common)
        if path == "/admin/email":
            delivery = readers.delivery_listing(desk, date, q.get('q', ''), q.get('page', 1))
            subs = delivery['rows']
            sends = desk.execute("SELECT issue, SUM(status='sent') sent, SUM(status='failed') failed FROM email_log GROUP BY issue ORDER BY issue DESC LIMIT 14").fetchall()
            failures = desk.execute("SELECT * FROM email_log WHERE status='failed' ORDER BY at DESC LIMIT 20").fetchall()
            latest = (dk.public_dir() / "issues" / "index.json")
            return self._send(pages.email(subs=subs, sends=sends, failures=failures, delivery=delivery, mail_ready=mailer.can_send(), has_issue=latest.exists(), **common))
        if path == "/admin/readers":
            lst = readers.listing(desk, q.get("status", ""), q.get("country", ""), q.get("q", ""), q.get("page") or 1)
            return self._send(pages.readers_page(over=readers.overview(desk), lst=lst, mail_ready=mailer.can_send(), **common))
        if path in ("/admin/email/subscribers.csv", "/admin/email/send-log.csv"):
            return self._mail_csv(desk, path)
        if path == "/admin/email/preview":
            return self._preview(desk, s)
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
        if path == "/admin/news":
            return self._send(dash_pages.news_page(dash.all_news(news, app.stats.connect(), q), date))
        if path == "/admin/news.csv":
            return self._news_csv(news, q)
        if path == "/admin/copy/export":
            return self._copy_export(desk, q)
        if path.startswith("/admin/explainers"):
            return self._explainers_get(path, q, news, date, common)
        if path in ("/admin/sources", "/admin/sources/edit", "/admin/signals", "/admin/tips"):
            return self._sources_get(path, q, desk, news, common)
        if path == "/admin/social":
            return self._social_get(desk, common)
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
        from . import social_pages
        from .social import learn as slearn, platforms as spf, status as sstat, store as sst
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
        return self._send(social_pages.page(rows, conns, sst.settings(desk), analysis, totals, common["message"], common["error"],community=community))

    # ---------- sources, signals, tips (pipeline/source_pages.py) ----------
    def _source_rows(self, desk, news, now):
        from .adapters import x as xa
        srcs = load_sources(self.app.sources_path, sourcelist.edits(desk))
        day = dash.utc_bounds(dash.ist_day(now))[0]
        week = dk.stamp(now - timedelta(days=7))
        per = {r["source"]: r for r in news.execute("SELECT source, SUM(fetched_at>=?) today, SUM(fetched_at>=?) week FROM articles GROUP BY source", (day, week))}
        states = news.execute("SELECT * FROM fetch_state").fetchall()
        plat = {r["platform"]: r["n"] for r in news.execute("SELECT platform, COUNT(*) n FROM signals GROUP BY platform")}
        changed = sourcelist.changed(desk)
        rows = []
        for s in srcs:
            mine = [st for st in states if st["source"] == s.name or st["source"].startswith(s.name + " · ")]
            ok = max((st["last_ok_at"] for st in mine if st["last_ok_at"]), default=None)
            errs = [f'{st["source"].split(" · ", 1)[-1] + ": " if " · " in st["source"] else ""}{st["last_error"]}' for st in mine if st["last_error"]]
            p = per.get(s.name)
            platform = "bluesky" if s.type == "bluesky" else "mastodon" if s.watch == "mastodon" else s.type if s.type in ("x", "reddit") else None
            rows.append({"src": s, "today": (p["today"] or 0) if p else 0, "week": (p["week"] or 0) if p else 0, "last_ok": ok,
                         "error": (f"{len(errs)} of {len(mine)} feeds: " if len(mine) > 1 and errs else "") + (errs[0] if errs else ""),
                         "signals": plat.get(platform, 0) if platform else 0, "edited": s.name in changed})
        return srcs, rows

    def _sources_get(self, path, q, desk, news, common):
        from . import watchlists
        from .adapters import x as xa
        app, now = self.app, common["now"]
        msg, err = common["message"], common["error"]
        if path == "/admin/sources":
            srcs, rows = self._source_rows(desk, news, now)
            s = common["settings"]
            month, daily = xa.caps(s, now)
            spend = {**xa.spent(news, now), "caps": (month / xa.MICRO, daily / xa.MICRO)}
            events = news.execute("SELECT * FROM usage_events WHERE platform='x' ORDER BY at DESC LIMIT 5").fetchall()
            news.execute(spages_state_sql())
            st = news.execute("SELECT * FROM stream_state WHERE name='bluesky'").fetchone()
            listener = {"heartbeat_at": st["heartbeat_at"], "stats": json.loads(st["stats"] or "{}")} if st else None
            watch = {n: watchlists.text(n, desk) for n in watchlists.FILES}
            return self._send(spages.sources_page(rows, [source_keys.status(k) for k in source_keys.names_for(srcs)], s, spend, events, listener, watch,
                                                  sourcelist.watch_saved(desk), sourcelist.removed(desk, app.sources_path), msg, err))
        if path == "/admin/sources/edit":
            name = q.get("name", "")
            srcs = load_sources(app.sources_path, sourcelist.edits(desk))
            src = next((x for x in srcs if x.name == name), None)
            if name and not src:
                return self._redirect("/admin/sources?e=" + pages.quote("No source by that name."))
            from .funnel.brief import load_brief
            sections = list(load_brief().sections)
            ks = source_keys.status(src.key_env) if src and src.key_env else None
            return self._send(spages.edit_page(src, name, [source_keys.status(k) for k in source_keys.names_for(srcs)], sections, ks, None, msg, err))
        if path == "/admin/signals":
            news.execute("CREATE TABLE IF NOT EXISTS stream_state (name TEXT PRIMARY KEY, cursor INTEGER, heartbeat_at TEXT, stats TEXT)")
            stage_ok = dk.stage(desk, common["date"]) == "review"
            def cl(r):
                c = {k: r[k] for k in r.keys()}
                for k in ("amplifiers", "links", "timeline"):
                    c[k] = json.loads(c[k] or "[]")
                a = news.execute("SELECT confidence, status FROM articles WHERE id=?", (r["article_id"],)).fetchone() if r["article_id"] else None
                c["confidence"] = a["confidence"] if a else None
                c["usable"] = bool(a) and stage_ok and a["status"] not in ("used", "expired")
                return c
            trending = [cl(r) for r in news.execute("SELECT * FROM clusters WHERE trending=1 ORDER BY velocity DESC, authors DESC LIMIT 40")]
            others = [cl(r) for r in news.execute("SELECT * FROM clusters WHERE trending=0 AND authors>1 ORDER BY authors DESC, first_post_at DESC LIMIT 30")]
            developing = news.execute("SELECT * FROM signals WHERE via='allow' AND links='[]' ORDER BY posted_at DESC LIMIT 30").fetchall()
            recent = news.execute("SELECT * FROM signals ORDER BY first_seen_at DESC LIMIT 40").fetchall()
            return self._send(spages.signals_page(trending, others, developing, recent, msg, err))
        status = q.get("status", "new")
        return self._send(spages.tips_page(tipbox.inbox(desk, status), status if status in tipbox.STATUSES else "new", tipbox.counts(desk), msg, err))

    # ---------- the editor file (pipeline/editorial/) ----------
    def _editorial_block(self, desk, news, date, stories, common):
        from .editorial import briefing as bf, paper as ep, store as es
        cfg = self.app.cfg()
        es.migrate(news)
        ids = [x["id"] for x in stories]
        picks = ep.picks(desk, date)
        context = {r["article_id"]: dict(r) for r in news.execute(f"SELECT * FROM story_context WHERE article_id IN ({','.join('?' * len(ids))})", ids)} if ids else {}
        blockers = bf.blockers(news, cfg, date, ids, set(ep.video_ids(desk, date, cfg))) if common["stage"] in ("finalized", "failed") else []
        gate = ep.publish_ok(desk, date)
        info, buttons, table = ed_pages.final_block(date, common["stage"], stories, picks, cfg.funnel_video_count, ep.state(desk, date), gate, blockers, context,
                                                    common["job"], common["settings"].get("video_auto") == "1")
        return info, buttons, table, gate[0]

    def _editorial_get(self, path, q, desk, news, date, common):
        from .editorial import paper as ep, store as es
        es.migrate(news)
        ep.connect(desk)
        if path == "/admin/import":
            b = ep.full_briefing(desk, date)
            st = ep.state(desk, date)
            report = json.loads(st["report_json"]) if st and st["report_json"] else None
            posters = self._recipe_posters(b, st) if report else {}
            return self._send(ed_pages.import_page(date, b, st, report, ep.holds(desk, date), posters, common["message"], common["error"]))
        if path == "/admin/library-requests":
            reqs = []
            for r in desk.execute("SELECT date, paper_json FROM editorial WHERE paper_json IS NOT NULL ORDER BY date DESC"):
                reqs += [dict(x, date=r["date"]) for x in (json.loads(r["paper_json"]).get("library_requests") or []) if isinstance(x, dict)]
            return self._send(ed_pages.library_requests_page(reqs, ed_pages.build_prompt(reqs)))
        if path == "/admin/entities":
            rows = news.execute("SELECT * FROM entities ORDER BY seen DESC, name LIMIT 400").fetchall()
            return self._send(ed_pages.entities_page(rows, common["message"], common["error"]))
        if path == "/admin/context":
            rows = {r["id"]: r for r in news.execute("SELECT * FROM articles WHERE id IN (%s)" % ",".join("?" * len(dk.final_list(desk, date))), dk.final_list(desk, date))} if dk.final_list(desk, date) else {}
            stories = []
            for aid in dk.final_list(desk, date):
                a = rows.get(aid)
                if not a:
                    continue
                ctx = news.execute("SELECT * FROM story_context WHERE article_id=?", (aid,)).fetchone()
                imgs = [dict(r) for r in news.execute("SELECT * FROM story_images WHERE article_id=? ORDER BY id", (aid,))]
                stories.append({"title": a["title"], "source": a["source"], "images": imgs,
                                "text": "article text not fetched yet" if not ctx else ("thin: the page gave little text" if ctx["thin"] else f"{ctx['words']} words of article text")})
            return self._send(ed_pages.context_page(date, stories, common["message"], common["error"]))
        if path == "/admin/editorial/thumb":
            row = news.execute("SELECT thumb_path FROM story_images WHERE id=?", (q.get("id", ""),)).fetchone()
            p = Path(row["thumb_path"]) if row and row["thumb_path"] else None
            if not p or not p.is_file() or dk.data_dir().resolve() not in p.resolve().parents:
                return self._send("Not found", 404, "text/plain")
            return self._file(p.read_bytes(), "image/jpeg")
        if path == "/admin/picker/zip":
            from .editorial import picker
            try:
                name, data = picker.bundle(news, desk, self.app.cfg(), date)
            except ValueError as err:
                return self._redirect(f"/admin/review?date={date}&e=" + pages.quote(str(err)))
            return self._file(data, "application/zip", name)
        if path == "/admin/editorial/file":
            from .editorial import briefing as bf
            base = bf.folder(date)
            name = q.get("name", "")
            if name == "zip":
                zips = sorted(base.glob("bought-briefing-*.zip"), key=lambda p: p.stat().st_mtime)
                if not zips:
                    return self._send("Not found", 404, "text/plain")
                return self._file(zips[-1].read_bytes(), "application/zip", zips[-1].name)
            return self._send("Not found", 404, "text/plain")
        return self._send("Not found", 404, "text/plain")

    def _file(self, body: bytes, ctype: str, download: str = ""):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.end_headers()
        self.wfile.write(body)
        return None

    def _recipe_posters(self, b, st) -> dict:
        """{story id: HTML} the recipe theme of each imported video, drawn on its first scene in both ratios."""
        from .editorial import paper as ep, store as es
        from .explainer import library
        if not b or not st or not st["paper_json"]:
            return {}
        by_id = {s["id"]: s for s in b["stories"]}
        brand = es.brand()
        items = []
        for ps in json.loads(st["paper_json"]).get("stories", []):
            v = ps.get("video") if isinstance(ps, dict) else None
            if not isinstance(v, dict) or ps.get("id") not in by_id or not isinstance(v.get("theme"), dict):
                continue
            plan = ep.engine_plan(v, by_id[ps["id"]], b["catalogue"])
            plan = ep.resolve_pictures(plan, self.app.news(), dk.data_dir() / "editorial" / "preview", mode="data")
            first = next((sc for sc in plan["scenes"] if sc.get("template") != "end_card"), None)
            section = ep.NAMES.get(ps.get("section"), "Technology")
            th = v["theme"]
            items.append({"id": ps["id"], "theme": th, "scene": first, "story": {"section": section, "chip": ep.chip(brand, section)},
                          "label": (th.get("recipe") or {}).get("name") or f"preset {th.get('preset')}", "sub": "poster frame, 9:16 and 16:9"})
        if not items:
            return {}
        out = {}
        try:
            for it in items:
                got = library.posters([{k: it[k] for k in ("theme", "scene", "story", "label", "sub")}])
                out[it["id"]] = f"<style>{got['css']}</style>{got['html']}"
        except (RuntimeError, ValueError) as e:
            return {it["id"]: f'<div class="note bad">The theme preview could not be drawn: {pages.e(str(e)[:300])}</div>' for it in items}
        return out

    def _recipe_gallery(self, news) -> str:
        """The recipe themes used so far, with their names, the dates they ran and a poster in both ratios."""
        from .editorial import store as es
        from .explainer import library
        es.migrate(news)
        rows = [dict(r) for r in news.execute("SELECT t.hash, t.name, t.recipe_json, group_concat(u.date, ', ') AS dates FROM theme_recipes t "
                                               "LEFT JOIN themes_used u ON u.recipe_hash=t.hash GROUP BY t.hash ORDER BY max(u.date) DESC LIMIT 40")]
        posters = ""
        if rows:
            try:
                got = library.posters([{"theme": {"recipe": json.loads(r["recipe_json"])}, "label": r["name"], "sub": r["dates"] or ""} for r in rows])
                posters = f"<style>{got['css']}</style>{got['html']}"
            except (RuntimeError, ValueError) as e:
                posters = f'<div class="note bad">The previews could not be drawn: {pages.e(str(e)[:300])}</div>'
        return ed_pages.recipes_section([{"name": r["name"], "dates": r["dates"] or "", "hash": r["hash"]} for r in rows], posters)

    def _import_upload(self):
        """multipart/form-data: one or more paper files (at most 8 MB in all)."""
        from email.parser import BytesParser
        from email.policy import HTTP
        from .editorial import paper as ep
        n = int(self.headers.get("Content-Length") or 0)
        if n > 8 * 1024 * 1024:
            self._drain(n)
            return self._redirect("/admin/import?e=" + pages.quote("The upload is too large (8 MB at most)."))
        raw = self.rfile.read(n) if n else b""
        msg = BytesParser(policy=HTTP).parsebytes(b"Content-Type: " + (self.headers.get("Content-Type") or "").encode() + b"\r\n\r\n" + raw)
        fields, files = {}, []
        for part in msg.iter_parts() if msg.is_multipart() else []:
            name = part.get_param("name", header="content-disposition")
            data = part.get_payload(decode=True) or b""
            if part.get_filename():
                if data.strip():
                    files.append((part.get_filename(), data))
            elif name:
                fields[name] = data.decode(errors="replace")
        date = fields.get("date", "")
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            return self._send("Bad date", 400, "text/plain")
        back = lambda **kw: self._redirect(f"/admin/import?date={date}" + "".join(f"&{k}={pages.quote(v)}" for k, v in kw.items()))
        if not files:
            return back(e="Choose a paper file first.")
        try:
            report = ep.import_files(self.app.desk(), date, files, replace=fields.get("replace") == "1")
        except ValueError as e:
            return back(e=str(e))
        ok = sum(1 for r in report["stories"].values() if r["status"] != "needs_fix")
        return back(m=f"Checked {len(files)} file{'s' if len(files) > 1 else ''}: {ok} of {len(report['stories'])} stories can be used.")

    # ---------- explainers (pipeline/explainer/) ----------
    def _explainers_get(self, path, q, news, date, common):
        from .explainer import build as eb, desk_pages as xp, library
        eb.connect(news)
        story_id = q.get("id", "")
        if path == "/admin/explainers/font":           # the theme kit's own fonts, for the gallery and previews
            name = q.get("name", "")
            f = Path(library.LIB) / "fonts" / name
            if not re.fullmatch(r"[a-z0-9-]+\.woff2", name) or not f.is_file():
                return self._send("Not found", 404, "text/plain")
            return self._file(f.read_bytes(), "font/woff2")
        if path == "/admin/explainers":
            themes = library.themes()
            theme = q.get("theme") if q.get("theme") in {t["id"] for t in themes} else themes[0]["id"]
            ratio = q.get("ratio") if q.get("ratio") in ("9x16", "16x9") else "9x16"
            rows = news.execute("SELECT * FROM explainers WHERE issue=? ORDER BY rank", (date,)).fetchall()
            return self._send(xp.index(library.gallery(theme, ratio), rows, eb.portraits_needed(news), themes, theme, ratio, date, common["message"], common["error"],
                                       recipes=self._recipe_gallery(news)))
        row = news.execute("SELECT * FROM explainers WHERE issue=? AND article_id=?", (date, story_id)).fetchone()
        if not row:
            return self._send("Not found", 404, "text/plain")
        folder = dk.out_dir() / "issues" / date / "explainers" / row["article_id"]
        if path == "/admin/explainers/file":
            name = q.get("name", "")
            if name not in ("9x16.mp4", "16x9.mp4", "9x16.jpg", "16x9.jpg", "captions.vtt", "plan.json") or not (folder / name).is_file():
                return self._send("Not found", 404, "text/plain")
            body = (folder / name).read_bytes()
            ctype = {"mp4": "video/mp4", "jpg": "image/jpeg", "vtt": "text/vtt", "json": "application/json"}[name.rsplit(".", 1)[1]]
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return None
        if path == "/admin/explainers/story":
            r = dict(row)
            prev = None
            if r.get("plan"):
                try:
                    prev = library.preview(json.loads(r["plan"]), r.get("theme_override") or r.get("theme") or library.theme_ids()[0],
                                           {"section": r.get("section") or "Technology", "n": (r.get("rank") or 0) + 1, "total": 50})
                except (RuntimeError, ValueError) as e:
                    common["error"] = f"The preview could not be drawn: {e}"
            files = {k: {"video": f"{k}.mp4", "poster": f"{k}.jpg", "bytes": (folder / f"{k}.mp4").stat().st_size} for k in ("16x9", "9x16") if (folder / f"{k}.mp4").exists() and (folder / f"{k}.jpg").exists()}
            return self._send(xp.story(r, prev, library.themes(), files, date, common["message"], common["error"]))
        return self._send("Not found", 404, "text/plain")

    def _dashboard(self, desk, news, q, common):
        app, now, s = self.app, common["now"], common["settings"]
        days = int(q["days"]) if q.get("days") in ("7", "30", "90") else 30
        stats = app.stats.connect()
        today = dash.ist_day(now)
        flow = dash.news_flow(news, desk, stats, today, days)
        code, status = app.backend_call("GET", "admin/status")
        ads = {"live": False, "why": "The ads backend is not running." if code == 0 else "Ads are not connected yet."}
        if code == 200 and status.get("live"):
            c, data = app.backend_call("GET", f"admin/stats?days={days}")
            ads = {**data, "live": True} if c == 200 else {"live": False, "why": "The ads numbers could not be read just now."}
        server = dash.server(desk, now)
        warnings = []
        failing = [x["source"] for x in flow["sources"] if x["error"]]
        if failing:
            warnings.append(("warning", f"{len(failing)} source{'s' if len(failing) > 1 else ''} failed on the last fetch: {pages.e(', '.join(failing[:6]))}{'…' if len(failing) > 6 else ''}. See Sources below."))
        if server["failed_week"]:
            warnings.append(("serious", f"{server['failed_week']} job{'s' if server['failed_week'] > 1 else ''} failed or stopped in the last 7 days. See Server below."))
        due = dk.due_at(common["date"], s)
        left = (due - now).total_seconds()
        if common["stage"] in ("review", "finalized", "failed") and 0 < left < 12 * 3600:
            warnings.append(("serious" if left < 3 * 3600 else "warning", f'The issue of {pages.day(common["date"])} goes live in {int(left // 3600)}h {int(left % 3600 // 60)}m and is still at <b>{pages.e(common["stage"])}</b>. <a href="/admin/final?date={common["date"]}">Open it</a>'))
        if not mailer.can_send():
            warnings.append(("warning", 'Mail is not set up, so the paper can\'t be emailed. See <a href="/admin/email">Email</a>.'))
        if not s["site_url"]:
            warnings.append(("warning", 'The site address is not set. See <a href="/admin/settings">Settings</a>.'))
        if ads.get("live") and int(ads.get("owed_minor") or 0) > 0:
            warnings.append(("warning", f'${int(ads["owed_minor"]) // 100:,} of withdrawals to pay. See <a href="/admin/ads">Ads</a>.'))
        if server["disk_total"] and server["disk_used"] / server["disk_total"] > 0.85:
            warnings.append(("serious", f"The disk is {server['disk_used'] / server['disk_total']:.0%} full."))
        if not server["backup_at"] or (now - server["backup_at"]).total_seconds() > 2 * 86400:
            warnings.append(("warning", "No backup in the last 2 days (deploy/backup.py runs daily on the server)."))
        stop = news.execute("SELECT at FROM usage_events WHERE platform='x' AND at>=? ORDER BY at DESC LIMIT 1", (dk.stamp(now - timedelta(days=1)),)).fetchone()
        if stop:
            warnings.append(("warning", f'X reads stopped at the budget cap ({pages.ist(stop["at"])}). See <a href="/admin/sources">Sources</a>.'))
        lead = self._lead(desk, news, now)
        body = dash_pages.dashboard(
            r=dash.readers(stats, today, days), flow=flow, top=dash.top_stories(stats, news, dash.day_list(today, days)[0]), issue_rows=dash.issues(desk, stats),
            subs=dash.subscribers(desk, today, days), server=server, ads=ads, warnings=warnings, days=days,
            publish_hour=due.astimezone(dash.IST).hour, publish_label=dk.publish_label(s), now=now, date=common["date"],
            copy={"last": s.get("copy_downloaded_at"), "point": copies.restore_point(), "supa": supabase_backup.status(now)}, message=common["message"], error=common["error"], lead=lead)
        return self._send(body)

    def _lead(self, desk, news, now):
        """Lead time for the latest issue that went live (else the stories chosen now)."""
        row = desk.execute("SELECT date, list FROM issues WHERE state='live' AND list IS NOT NULL ORDER BY date DESC LIMIT 1").fetchone()
        if row:
            ids, label = json.loads(row["list"]), f"issue of {pages.day(row['date'])}"
        else:
            ids, label = [r[0] for r in news.execute("SELECT DISTINCT article_id FROM selections")], "the stories chosen now"
        res = sig.lead_times(news, ids)
        res["label"] = label
        return res

    def _readers_post(self, action, form, desk, now):
        keep = "&".join(f"{k}={pages.quote(str(form[k]))}" for k in ("status", "country", "q", "page") if form.get(k))
        go = lambda m="", e="": self._redirect("/admin/readers" + ("?" + keep if keep else "") + ("&" if keep else "?") + (f"m={pages.quote(m)}" if m else f"e={pages.quote(e)}"))
        try:
            email = mailer.clean_email(form.get("email", ""))
        except ValueError as ex:
            return go(e=str(ex))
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
        stamp = self.app.clock().astimezone(dash.IST).strftime("%Y-%m-%d-%H%M")
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="bought-{"subscribers" if subs else "send-log"}-{stamp}-IST.csv"')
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
        w.writerow(["id", "headline", "section", "source", "link", "published_at", "scraped_at", "what_happened", "readers", "opens", "avg_seconds", "shares", "to_source"])
        page, stats = 1, self.app.stats.connect()
        while True:
            d = dash.all_news(news, stats, {**q, "page": str(page)})
            for x in d["items"]:
                # a cell starting with = + - @ would run as a formula in a spreadsheet
                safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v
                w.writerow([x["id"], safe(x["title"]), x["section"], safe(x["source"]), x["link"], x["published_at"], x["fetched_at"], x["what"], x["readers"], x["reads"], x["avg_secs"] or "", x["shares"], x["sources"]])
            if page >= d["pages"] or page >= 500:
                break
            page += 1
        data = out.getvalue().encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", 'attachment; filename="bought-news.csv"')
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _preview(self, desk, s):
        index = dk.public_dir() / "issues" / "index.json"
        if not index.exists():
            return self._send("No published issue to preview yet.", 404, "text/plain")
        page = self.app.issue_page(json.loads(index.read_text())["latest"])
        msg = mailer.issue_message(page, "reader@example.com", s["site_url"] or "https://your-site.example", "#unsubscribe", s["mail_address"])
        return self._send(msg.get_body(preferencelist=("html",)).get_content())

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
            return self._redirect("/admin/dashboard?e=" + pages.quote("A copy is already being made or put back. Try again in a minute."))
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
            return self._redirect("/admin/dashboard?e=" + pages.quote(f"The copy could not be made: {e}"))
        finally:
            app.copy_lock.release()
        name = f"bought-copy-{now.astimezone(dash.IST).strftime('%Y-%m-%d-%H%M')}-IST.zip"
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
            return self._redirect("/admin/dashboard?e=" + pages.quote(str(e)) + "#copy")
        except (OSError, sqlite3.Error) as e:
            log.exception("copy undo failed")
            return self._redirect("/admin/dashboard?e=" + pages.quote(f"Undo failed: {type(e).__name__}: {e}") + "#copy")
        return self._redirect("/admin/dashboard?m=" + pages.quote("Back to how this server was before. (That step can be undone too.)") + "#copy")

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
        if url.path == "/admin/import":
            return self._import_upload()
        if url.path == "/admin/email/import":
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
        desk, news, now = app.desk(), app.news(), app.clock()
        date = form.get("date") or dk.working_date(desk, now)
        back = lambda page, **kw: self._redirect(f"/admin{page}?date={date}" + "".join(f"&{k}={pages.quote(v)}" for k, v in kw.items()))
        try:
            datetime.strptime(date, "%Y-%m-%d")
            if path == "/admin/api/decide":
                dk.decide(news, desk, form.get("id", ""), form.get("action", ""), date, now)
                return self._json({"ok": True})
            if path in ("/admin/readers/block", "/admin/readers/unblock"):
                return self._readers_post(path.rsplit("/", 1)[1], form, desk, now)
            if path == "/admin/copy/import":
                return self._copy_import(form)
            if path == "/admin/copy/undo":
                return self._copy_undo()
            if path == "/admin/logout":
                return self._redirect("/admin/login", [self._session_cookie("", 0)])
            if path == "/admin/fetch":
                started = app.start_job("intake")
                return back("", m="Fetching the sources." if started else "Another job is running. Try again when it finishes.")
            if path == "/admin/finalize":
                dk.finalize(news, desk, date, now)
                started = app.start_job("context", date)         # the article text the editor's briefing needs
                return back("/final", m="Fetching the article text and pictures for the briefing." if started else "Finalized. Click \"Fetch article text\" when the running job ends.")
            if path == "/admin/picker/apply":
                from .editorial import picker
                try:
                    ids, vids = picker.apply(news, desk, app.cfg(), date, form.get("picks", ""), now)
                except ValueError as err:
                    return back("/review", e=f"AI picks not applied: {err}.")
                started = app.start_job("context", date)
                return back("/final", m=f"Applied: {len(ids)} stories, {len(vids)} with a video." + (" Fetching the article text and pictures." if started else ' Click "Fetch article text" when the running job ends.'))
            if path == "/admin/reopen":
                from .editorial import paper as ep
                dk.back_to_review(news, desk, date)
                ep.clear(desk, date)
                return back("/review")
            if path in ("/admin/video", "/admin/context-fetch", "/admin/export", "/admin/publish-without", "/admin/import/hold", "/admin/image-clear", "/admin/entity-note"):
                return self._editorial_post(path, form, desk, news, date, back)
            if path == "/admin/publish":
                from .editorial import paper as ep
                ok, why = ep.publish_ok(desk, date)
                if not ok:
                    return back("/final", e=f"Not yet: {why}.")
                if app.running_job(desk):
                    return back("/final", e="Another job is running. Try again when it finishes.")
                dk.click_publish(news, desk, date, now)
                app.start_job("prepare", date)
                return back("/final", m="In the publish stage: making the videos and audio.")
            if path == "/admin/hold":
                dk.set_issue(desk, date, held=int(form.get("held", "1")))
                return back("/final")
            if path == "/admin/publish-now":
                if dk.stage(desk, date) != "ready":
                    return back("/final", e="The issue is not ready yet.")
                dk.set_issue(desk, date, go_now=1, held=0)      # the clock does it: copying the issue takes longer than a click should wait
                return back("/final")
            if path == "/admin/ads/withdrawal":
                code, res = app.backend_call("POST", "admin/withdrawal", {"id": form.get("id", "")})
                return self._redirect("/admin/ads?" + (f"m={pages.quote('Marked as paid.')}" if code == 200 else f"e={pages.quote(res.get('error') or 'That did not save. Try again.')}"))
            if path == "/admin/settings":
                dk.save_settings(desk, form)
                app.write_label(desk)
                return back("/settings", m="Saved.")
            if path == "/admin/email/test":
                to = mailer.clean_email(form.get("to", ""))
                index = dk.public_dir() / "issues" / "index.json"
                s = dk.get_settings(desk)
                box = app.box or mailer.Mailbox()
                msg = mailer.issue_message(app.issue_page(json.loads(index.read_text())["latest"]), to, s["site_url"] or "https://your-site.example", "#test", s["mail_address"])
                box.send(msg)
                if not app.box:
                    box.close()
                return back("/email", m=f"Test sent to {to}.")
            if path == "/admin/email/retry":
                res = app.send_emails(desk, date, manual=True)
                return back("/email", m="Mail or the site address is not set yet." if res.get("skipped") else f"Sent {res['sent']}, failed {res['failed']}.")
            if path in ("/admin/explainers/decide", "/admin/explainers/rerender"):
                return self._explainers_post(path, form, news, desk, date)
            if path.startswith(("/admin/sources/", "/admin/signals/", "/admin/tips/")):
                return self._sources_post(path, form, desk, news, date, now)
            if path.startswith("/admin/social/"):
                return self._social_post(path, form, desk, now)
            if path == "/admin/retry":
                if app.running_job(desk):
                    return back("/final", e="Another job is running. Try again when it finishes.")
                dk.click_publish(news, desk, date, now)
                app.start_job("prepare", date)
                return back("/final", m="Trying again. Finished videos are kept.")
        except (ValueError, PermissionError, KeyError, OSError) as e:
            if path == "/admin/api/decide":
                return self._json({"error": str(e)}, 400)
            if path.startswith("/admin/sources/edit") or path in ("/admin/sources/save", "/admin/sources/test"):
                return self._send(self._edit_again(form, desk, str(e)), 400)
            if path.startswith(("/admin/sources/", "/admin/signals/", "/admin/tips/", "/admin/social/")):
                page = "/" + path.split("/")[2]
                return self._redirect(f"/admin{page}?e={pages.quote(str(e))}")
            target = {"/admin/settings": "/settings", "/admin/email/test": "/email", "/admin/email/retry": "/email"}.get(path, "/final")
            return back(target, e=str(e))
        return self._send("Not found", 404, "text/plain")


def _social_post_impl(self, path, form, desk, now):
    from .social import accounts as saccounts, learn as slearn, platforms as spf, run as srun, status as sstat, store as sst
    go = lambda m: self._redirect(f"/admin/social?m={pages.quote(m)}")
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
        else:raise ValueError('Unknown credential connection')
        return go(f'{platform} connected and checked.')
    if path == '/admin/social/community':
        from .community import DiscordCommunity
        token=form.get('bot_token','').strip();guild=form.get('guild_id','').strip()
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
        vals = {k: form[k] for k in ("auto_post", "slots", "explore") if k in form}
        if "slots" in vals and not all(x.strip().isdigit() for x in vals["slots"].split(",") if x.strip()):
            raise ValueError("Slots are minutes, like 15,120,270.")
        if "explore" in vals:
            vals["explore"] = str(min(max(float(vals["explore"]), 0.0), 1.0))
        if "slots" in form:                                    # the whole settings form: unchecked boxes are simply absent
            for p in sst.PLATFORMS:
                vals[f"enabled_{p}"] = "1" if form.get(f"enabled_{p}") == "1" else "0"
                if f"max_{p}" in form:
                    vals[f"max_{p}"] = str(min(max(int(form[f"max_{p}"]), 0), 10))
        sst.save_settings(desk, vals)
        return go("Posting is on." if vals.get("auto_post") == "1" else "Posting is off." if vals.get("auto_post") == "0" else "Saved.")
    if path == "/admin/social/plan":
        date = dk.working_date(desk, now)
        date = max((r["date"] for r in desk.execute("SELECT date FROM issues WHERE state='live'")), default=date)
        try:
            issue = json.loads((dk.public_dir() / "issues" / date / "issue.json").read_text())
        except (OSError, ValueError):
            raise ValueError("No live issue to post from yet.") from None
        n = srun.plan_issue(desk, issue, dk.get_settings(desk)["site_url"] or "http://localhost:8000", now, now)     # slots count from this click
        return go(f"Planned {n} posts for {date}." if n else f"{date} already has its posts planned.")
    if path in ("/admin/social/post", "/admin/social/skip"):
        p = desk.execute("SELECT * FROM social_posts WHERE id=?", (int(form.get("id", "0")),)).fetchone()
        if not p or p["status"] not in ("planned", "failed"):
            raise ValueError("That post cannot be changed now.")
        if path.endswith("skip"):
            desk.execute("UPDATE social_posts SET status='skipped', error='Skipped on the desk.' WHERE id=?", (p["id"],))
            return go("Skipped.")
        r = srun.post_one(desk, p, now, spf.all_platforms(desk=desk, now=now))
        return go({"posted": "Posted.", "waiting": "That network is not connected yet.", "manual": "Snapchat posts are made by hand: use Mark as posted afterwards.", "failed": "It failed. The reason is in the Status column."}[r])
    if path == "/admin/social/check":
        net = spf.all_platforms(desk=desk, now=now).get(form.get("platform", ""))
        if not net:
            raise ValueError("Unknown network.")
        try:
            return go(f"{net.name}: connected as {net.check()}.")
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


def spages_state_sql() -> str:
    return "CREATE TABLE IF NOT EXISTS stream_state (name TEXT PRIMARY KEY, cursor INTEGER, heartbeat_at TEXT, stats TEXT)"


def _edit_again_impl(self, form, desk, error, test=None):
    """The edit form again, with what was typed (never the key) and why it was refused."""
    from types import SimpleNamespace
    from .config import SOURCE_FIELDS, Source
    from .funnel.brief import load_brief
    srcs = load_sources(self.app.sources_path, sourcelist.edits(desk))
    vals = {f: Source.__dataclass_fields__[f].default if f not in ("name", "type", "url", "weight", "category") else "" for f in SOURCE_FIELDS}
    for k in sourcelist.EDITABLE:
        if k in form:
            vals[k] = form[k]
    for k in ("enabled", "keywords_required", "incident", "title_from_summary", "always_on_brief"):
        vals[k] = str(form.get(k, "")).lower() in ("1", "on", "true", "yes")
    ks = source_keys.status(vals["key_env"]) if vals.get("key_env") and source_keys.NAME.match(str(vals["key_env"])) else None
    return spages.edit_page(SimpleNamespace(**vals), form.get("original", ""), [source_keys.status(k) for k in source_keys.names_for(srcs)],
                            list(load_brief().sections), ks, test, "", error)


def _test_source(app, form, desk) -> dict:
    """"Check it answers": fetch the address once, parse it, and say what came back. Nothing is stored."""
    import dataclasses
    from datetime import datetime as _dt
    from .config import make_source
    from .ingest import LiveFetcher, _read
    entry = {k: form[k] for k in sourcelist.EDITABLE if k in form and form[k] != ""}
    for k in ("enabled", "keywords_required", "incident", "title_from_summary", "always_on_brief"):
        entry[k] = str(form.get(k, "")).lower() in ("1", "on", "true", "yes")
    src = make_source(entry)
    if src.type == "bluesky":
        return {"ok": True, "summary": "The Bluesky listener runs on its own (python -m pipeline stream bluesky); nothing to check here.", "titles": []}
    cfg = dataclasses.replace(app.cfg(), http_timeout_seconds=12, fetch_attempts=1)
    from . import watchlists
    feeds = watchlists.feeds(src, desk)
    if src.watch:
        src = dataclasses.replace(src, url=feeds[0][1]) if feeds else src
    fetcher = LiveFetcher(cfg)
    import sqlite3
    scratch = sqlite3.connect(":memory:")
    scratch.row_factory = sqlite3.Row
    scratch.executescript(db.SCHEMA)
    try:
        items, _ = _read(scratch, src, fetcher, cfg, _dt.now(timezone.utc), None, None, dk.get_settings(desk))
    except Exception as e:
        from .ingest import _scrub
        return {"ok": False, "summary": _scrub(f"It did not answer: {type(e).__name__}: {e}", src)[:300], "titles": []}
    finally:
        fetcher.close()
    items = items or []
    first = " (a plain sitemap: the first read only learns what is there)" if src.type == "sitemap" and src.path_prefix else ""
    return {"ok": bool(items) or bool(first), "summary": f"It answered: {len(items)} items" + (f" from the first of {len(feeds)} feeds" if src.watch else "") + first + ".",
            "titles": [it.title or it.link for it in items[:5]]}


def _sources_post_impl(self, path, form, desk, news, date, now):
    app, at = self.app, dk.stamp(now)
    go = lambda page, m: self._redirect(f"/admin{page}?m={pages.quote(m)}")
    if path == "/admin/sources/settings":
        dk.save_settings(desk, {k: form.get(k, "0") for k in ("fast_lane", "fast_lane_in_reader_hours", "reddit_approved", "x_monthly_budget_usd", "x_daily_cap_usd")})
        return go("/sources", "Saved.")
    if path == "/admin/sources/test":
        return self._send(self._edit_again(form, desk, "", test=_test_source(app, form, desk)))
    if path == "/admin/sources/save":
        src = sourcelist.save(desk, form.get("original", ""), form, at, app.sources_path)
        if form.get("key_value") and src.key_env:
            source_keys.put(src.key_env, form["key_value"])
        return go("/sources", f"Saved {src.name}. It applies from the next fetch.")
    if path == "/admin/sources/toggle":
        on = form.get("enabled") == "1"
        sourcelist.toggle(desk, form.get("name", ""), on, at, app.sources_path)
        return go("/sources", f"{form.get('name', '')} is {'on' if on else 'off'}.")
    if path == "/admin/sources/remove":
        sourcelist.remove(desk, form.get("original") or form.get("name", ""), at, app.sources_path)
        return go("/sources", "Removed.")
    if path == "/admin/sources/reset":
        sourcelist.reset(desk, form.get("original") or form.get("name", ""))
        return go("/sources", "Back to the version in sources.live.yaml.")
    if path == "/admin/sources/key":
        source_keys.put(form.get("key", ""), form.get("value", ""))
        return go("/sources", f"Key {form.get('key')} saved.")
    if path == "/admin/sources/key-clear":
        source_keys.clear(form.get("key", ""))
        return go("/sources", f"Key {form.get('key')} removed from this page.")
    if path == "/admin/sources/watch":
        sourcelist.save_watch(desk, form.get("list", ""), form.get("text", ""), at)
        return go("/sources", f"Saved the {form.get('list')} list.")
    if path == "/admin/sources/watch-reset":
        sourcelist.reset_watch(desk, form.get("list", ""))
        return go("/sources", "Back to the file's list.")
    if path == "/admin/signals/use":
        dk.decide(news, desk, form.get("id", ""), "today", dk.working_date(desk, now), now)
        return go("/signals", "Added to today's issue (Review).")
    if path == "/admin/tips/candidate":
        from .funnel.brief import load_brief
        tipbox.to_candidate(desk, news, form.get("key", ""), now, load_brief())
        return go("/tips", "It is a candidate now, on Review under Left over, marked Developing.")
    if path == "/admin/tips/status":
        tipbox.set_status(desk, form.get("key", ""), form.get("status", ""))
        return go("/tips", "Done.")
    return self._send("Not found", 404, "text/plain")


def _editorial_post_impl(self, path, form, desk, news, date, back):
    from .editorial import briefing as bf, paper as ep, store as es
    app, cfg = self.app, self.app.cfg()
    es.migrate(news)
    if path == "/admin/video":
        chosen = ep.set_pick(desk, date, form.get("id", ""), form.get("on") == "1", cfg.funnel_video_count)
        return back("/final", m=f"{len(chosen)} of at most {cfg.funnel_video_count} stories get a video.")
    if path == "/admin/context-fetch":
        started = app.start_job("context", date)
        return back("/final", m="Fetching the article text and pictures." if started else "Another job is running. Try again when it finishes.")
    if path == "/admin/export":
        parts = 2 if form.get("parts") == "2" else 1
        zpath, made = ep.export(desk, news, cfg, date, parts)
        return back("/final", m=f"Exported {zpath.name} ({len(made[0]['stories']) if parts == 1 else ' + '.join(str(len(b['stories'])) for b in made)} stories). Download it below and give it to Claude.")
    if path == "/admin/publish-without":
        ep.skip(desk, date)
        return back("/final", m="This issue will publish with the rule-made text.")
    if path == "/admin/import/hold":
        ep.set_hold(desk, date, form.get("id", ""), form.get("on") == "1")
        return self._redirect(f"/admin/import?date={date}&m=" + pages.quote("Held: that story keeps the rule-made text and its editor video is left out." if form.get("on") == "1" else "Released."))
    if path == "/admin/image-clear":
        es.clear_image(news, form.get("id", ""), form.get("on") == "1", "cleared by the owner on the desk")
        return self._redirect(f"/admin/context?date={date}&m=" + pages.quote("Saved."))
    if path == "/admin/entity-note":
        es.save_note(news, form.get("name", ""), form.get("note", ""), form.get("kind"))
        return self._redirect("/admin/entities?m=" + pages.quote("Saved."))
    return self._send("Not found", 404, "text/plain")


Handler._editorial_post = _editorial_post_impl


def _explainers_post_impl(self, path, form, news, desk, date):
    from .explainer import build as eb, library
    eb.connect(news)
    sid = form.get("id", "")
    page = lambda **kw: self._redirect(f"/admin/explainers/story?date={date}&id={pages.quote(sid)}" + "".join(f"&{k}={pages.quote(v)}" for k, v in kw.items()))
    if not news.execute("SELECT 1 FROM explainers WHERE issue=? AND article_id=?", (date, sid)).fetchone():
        return self._send("Not found", 404, "text/plain")
    if path == "/admin/explainers/decide":
        decision = form.get("decision")
        if decision not in ("approve", "hold", "auto"):
            raise ValueError("unknown decision")
        eb._save(news, date, sid, dk.stamp(self.app.clock()), decision=None if decision == "auto" else decision)
        live = dk.is_live_on_site(date)
        if live:                                         # an issue already on the site is published again, without (or with) this video
            self.app.start_job("explainer", f"{date} {sid}") if decision == "approve" else fp.publish(self.app.cfg(), date, news, len(self.app.sources()), media=r2.store())
        return page(m={"approve": "Approved: the video goes out.", "hold": "Held: the story goes out without its video.", "auto": "Released."}[decision] + (" The live issue was updated." if live and decision != "approve" else ""))
    theme = form.get("theme", "")
    rules = form.get("rules") == "1"
    if theme and theme not in library.theme_ids():
        raise ValueError("unknown theme")
    if self.app.running_job(desk):
        return page(e="Another job is running. Try again when it finishes.")
    self.app.start_job("explainer", f"{date} {sid} {'rules' if rules else theme}")
    return page(m="Re-rendering in the background (low priority). Refresh this page in a few minutes.")


Handler._explainers_post = _explainers_post_impl
Handler._sources_post = _sources_post_impl
Handler._social_post = _social_post_impl
Handler._edit_again = _edit_again_impl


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
