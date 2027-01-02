"""The editor's desk: what the admin page reads and changes. The rules choose first; a person has the last word.

  review     the rules' picks, plus everything else on brief. Each story can be ignored, used today or held for tomorrow.
  finalized  the list is fixed and shown for a last look
  building   Publish was clicked: videos and audio are being made from exactly that list
  ready      waiting for the publish time (Settings)
  live       on the site; emails go out

The editor's choices live in their own database (desk.db), so a new intake can never undo them.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .funnel import publish as fp

PKG = Path(__file__).resolve().parent
ROOT = PKG.parent
ZONES = {"IST": "Asia/Kolkata", "UTC": "UTC", "NZ-CHAT": "Pacific/Chatham"}
READY_BEFORE = timedelta(hours=3)         # the paper must be checked and staged this long before it goes online
PREPARE_HOURS = range(6, 19)               # collecting starts this many hours before; stories are taken from the last 24 hours, so much earlier finds too few
DEFAULTS = {"publish_time": "06:00", "publish_zone": "UTC", "prepare_hours": "12", "reader_hours": "4", "auto_fetch_minutes": "0", "site_url": os.environ.get("SITE_URL", ""), "mail_address": "", "mail_mode": "morning", "mail_morning": "07:00",
            "fast_lane": "1", "fast_lane_in_reader_hours": "0", "x_monthly_budget_usd": "0", "x_daily_cap_usd": "0", "reddit_approved": "0",
            "engine_mode": "on", "engine_min_per_category": "4", "verify_mode": "watch"}          # pipeline/engine/: on = it picks the paper (the owner, 1 January 2027); shadow = it only writes down what it would pick
STAGES = ("review", "finalized", "building", "ready", "live")

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS decisions (article_id TEXT PRIMARY KEY, action TEXT NOT NULL, issue TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS issues (
    date TEXT PRIMARY KEY, state TEXT NOT NULL, list TEXT, held INTEGER NOT NULL DEFAULT 0, go_now INTEGER NOT NULL DEFAULT 0, error TEXT, stats TEXT,
    finalized_at TEXT, publish_clicked_at TEXT, ready_at TEXT, live_at TEXT, emailed_at TEXT, languages TEXT);
CREATE TABLE IF NOT EXISTS jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, issue TEXT, status TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT, exit_code INTEGER, log TEXT);
CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, stats TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fast_runs (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, stats TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS subscribers (
    email TEXT PRIMARY KEY, status TEXT NOT NULL, token TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, confirm_sent_at TEXT, confirmed_at TEXT, unsubscribed_at TEXT, country TEXT, timezone TEXT);
CREATE TABLE IF NOT EXISTS email_log (issue TEXT NOT NULL, email TEXT NOT NULL, status TEXT NOT NULL, error TEXT, at TEXT NOT NULL, PRIMARY KEY (issue, email));
CREATE TABLE IF NOT EXISTS mail_out (at TEXT NOT NULL, kind TEXT NOT NULL);   -- every message handed to the mail service, for its free-plan limits
CREATE INDEX IF NOT EXISTS mail_out_at ON mail_out (at);
"""


def data_dir() -> Path:
    return Path(os.environ.get("BOUGHT_DATA") or PKG / "data")


def out_dir() -> Path:
    return Path(os.environ.get("BOUGHT_OUT") or PKG / "out")


def public_dir() -> Path:
    return Path(os.environ.get("BOUGHT_PUBLIC") or ROOT / "public")


def connect(path=None) -> sqlite3.Connection:
    path = Path(path or data_dir() / "desk.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    have = {r["name"] for r in conn.execute("PRAGMA table_info(subscribers)")}
    for column in ("country", "timezone"):
        if column not in have:
            conn.execute(f"ALTER TABLE subscribers ADD COLUMN {column} TEXT")      # databases made before the sign-up form asked for it
    # Old signups waited for an email confirmation. Subscription is now immediate;
    # preserve their original signup time so no stale issue is sent on migration.
    conn.execute("UPDATE subscribers SET status='confirmed', confirmed_at=COALESCE(confirmed_at, created_at) WHERE status='pending'")
    return conn


def stamp(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_settings(desk) -> dict:
    return {**DEFAULTS, **{r["key"]: r["value"] for r in desk.execute("SELECT key, value FROM settings")}}


def save_settings(desk, values: dict, now: datetime | None = None) -> dict:
    """Refuses a bad value instead of guessing; raises ValueError with what is wrong."""
    clean = {}
    if "publish_time" in values:
        datetime.strptime(values["publish_time"], "%H:%M")
        clean["publish_time"] = values["publish_time"]
    if "publish_zone" in values:
        if values["publish_zone"] not in ZONES:
            raise ValueError("unknown time zone")
        clean["publish_zone"] = values["publish_zone"]
    if "publish_utc" in values:                    # the Settings page asks in UTC; the zone, which also decides an issue's date, stays
        t = datetime.strptime(values["publish_utc"], "%H:%M")
        zone = clean.get("publish_zone") or get_settings(desk)["publish_zone"]
        now = now or datetime.now(timezone.utc)
        at = now.astimezone(timezone.utc).replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
        clean["publish_time"] = (at if at > now else at + timedelta(days=1)).astimezone(ZoneInfo(ZONES[zone])).strftime("%H:%M")
    if "prepare_hours" in values:
        n = int(values["prepare_hours"])
        if n not in PREPARE_HOURS:
            raise ValueError(f"start collecting between {PREPARE_HOURS[0]} and {PREPARE_HOURS[-1]} hours before the paper goes online")
        clean["prepare_hours"] = str(n)
    if "auto_fetch_minutes" in values:
        n = int(values["auto_fetch_minutes"])
        if n and n < 15:
            raise ValueError("fetch at most every 15 minutes, or 0 for off")
        clean["auto_fetch_minutes"] = str(n)
    if "reader_hours" in values:
        n = int(values["reader_hours"])
        if not 0 <= n <= 20:
            raise ValueError("reader hours must be between 0 and 20")
        clean["reader_hours"] = str(n)
    if "site_url" in values:
        url = values["site_url"].strip().rstrip("/")
        if url and not url.startswith(("https://", "http://")):
            raise ValueError("the site address must start with https://")
        clean["site_url"] = url
    if "mail_mode" in values:
        if values["mail_mode"] not in ("morning", "at_publish"):
            raise ValueError("mail mode is morning (each reader's own morning) or at_publish (everyone when the issue goes live)")
        clean["mail_mode"] = values["mail_mode"]
    if "mail_morning" in values:
        datetime.strptime(values["mail_morning"], "%H:%M")
        clean["mail_morning"] = values["mail_morning"]
    if "mail_address" in values:
        clean["mail_address"] = values["mail_address"].strip()[:300]
    for flag in ("fast_lane", "fast_lane_in_reader_hours", "reddit_approved"):     # the source switches
        if flag in values:
            clean[flag] = "1" if str(values[flag]).lower() in ("1", "on", "true", "yes") else "0"
    for money in ("x_monthly_budget_usd", "x_daily_cap_usd"):
        if money in values:
            try:
                v = round(float(str(values[money]).strip() or "0"), 2)
            except ValueError:
                raise ValueError("a budget is a number of dollars, like 20 or 0 for off") from None
            if not 0 <= v <= 10000:
                raise ValueError("a budget is between 0 and 10000 dollars")
            clean[money] = f"{v:g}"
    if "engine_mode" in values:
        if values["engine_mode"] not in ("shadow", "on"):
            raise ValueError("the engine is shadow (it only watches) or on")
        clean["engine_mode"] = values["engine_mode"]
    if "verify_mode" in values:                    # pipeline/verify.py: watch = disputed stories are only written down; on = they are kept out of the paper
        if values["verify_mode"] not in ("watch", "on"):
            raise ValueError("the fact-check is watch (it only writes down) or on")
        clean["verify_mode"] = values["verify_mode"]
    if "engine_min_per_category" in values:
        n = int(values["engine_min_per_category"])
        if not 1 <= n <= 8:
            raise ValueError("every category gets between 1 and 8 stories at least")
        clean["engine_min_per_category"] = str(n)
    for k, v in clean.items():
        desk.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (k, v))
    return clean


def publish_label(settings: dict) -> str:
    return f"{settings['publish_time']} {settings['publish_zone']}"


def in_reader_hours(now: datetime, settings: dict) -> bool:
    """The hours after the paper goes out belong to readers: background work (fetching, translating) waits for them to pass."""
    hours = int(settings.get("reader_hours") or 0)
    zone = ZoneInfo(ZONES[settings["publish_zone"]])
    local = now.astimezone(zone)
    for day in (local.date(), local.date() - timedelta(days=1)):
        start = due_at(day.isoformat(), settings)
        if start <= now < start + timedelta(hours=hours):
            return True
    return False


def wait_quiet(desk, date: str, now=None, sleep=None, busy=None, step: float = 60) -> float:
    """Before each heavy render: wait while it is reader hours or the machine is busy (1-minute load above 70% of the cores),
    unless the issue is due within 3 hours, when it can't wait. Returns the seconds waited."""
    import os
    import time as _t
    sleep = sleep or _t.sleep
    clock = now or (lambda: datetime.now(timezone.utc))
    busy = busy or (lambda: os.getloadavg()[0] > 0.7 * (os.cpu_count() or 1))
    waited = 0.0
    while True:
        s = get_settings(desk)
        t = clock()
        if due_at(date, s) - t < timedelta(hours=3) or not (in_reader_hours(t, s) or busy()):
            return waited
        sleep(step)
        waited += step


def due_at(date: str, settings: dict) -> datetime:
    return datetime.strptime(f"{date} {settings['publish_time']}", "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(ZONES[settings["publish_zone"]]))


def start_at(date: str, settings: dict) -> datetime:
    """When the server starts collecting for this issue."""
    return due_at(date, settings).astimezone(timezone.utc) - timedelta(hours=int(settings.get("prepare_hours") or 12))


def add_days(date: str, n: int) -> str:
    return (datetime.strptime(date, "%Y-%m-%d") + timedelta(days=n)).strftime("%Y-%m-%d")


def issue_row(desk, date: str):
    return desk.execute("SELECT * FROM issues WHERE date=?", (date,)).fetchone()


def is_live_on_site(date: str) -> bool:
    return (public_dir() / "issues" / date / "issue.json").exists()


def stage(desk, date: str) -> str:
    row = issue_row(desk, date)
    if row:
        return row["state"]
    return "live" if is_live_on_site(date) else "review"


def working_date(desk, now: datetime) -> str:
    """The issue being worked on: the first date, from today on, that is not live yet."""
    settings = get_settings(desk)
    date = now.astimezone(ZoneInfo(ZONES[settings["publish_zone"]])).strftime("%Y-%m-%d")
    for _ in range(8):
        if stage(desk, date) != "live":
            return date
        date = add_days(date, 1)
    return date


# ---------- the review board ----------

def _story(r, **extra) -> dict:
    return {"id": r["id"], "title": fp.clean_headline(r["title"], r["source"]), "summary": fp.clean_summary(r["summary"], r["title"]), "source": r["source"],
            "section": fp.SECTIONS.get(r["category"], r["category"]), "link": r["canonical_url"], "published_at": r["published_at"], "score": r["score"], "picture": bool(r["image_url"]),
            "confidence": r["confidence"] if "confidence" in r.keys() else "reported", **extra}


def board(news, desk, date: str) -> dict:
    """Four lists for one issue. The rules' picks stay chosen until the editor says otherwise."""
    rows = {r["id"]: r for r in news.execute("SELECT * FROM articles")}
    picks = [r["article_id"] for r in news.execute("SELECT article_id FROM selections WHERE slot IN ('prime','cards') ORDER BY CASE slot WHEN 'prime' THEN 0 ELSE 1 END, rank")]
    decisions = {r["article_id"]: r for r in desk.execute("SELECT * FROM decisions")}
    used = lambda i: i in rows and rows[i]["status"] == "used"
    held = {i: d["issue"] for i, d in decisions.items() if d["action"] == "use"}
    ignored = {i for i, d in decisions.items() if d["action"] == "ignore"}
    chosen = [i for i in picks if i in rows and not used(i) and i not in ignored and held.get(i, date) <= date]
    chosen += [i for i, d in held.items() if d == date and i not in chosen and i in rows and not used(i)]
    later = [i for i, d in held.items() if d > date and i in rows and not used(i)]
    taken = set(chosen) | set(later) | ignored
    left = [r for r in rows.values() if (r["status"] == "new" or r["status"].startswith("selected_")) and r["id"] not in taken]
    left.sort(key=lambda r: -(r["score"] or 0))
    gone = sorted((decisions[i] for i in ignored if decisions[i]["issue"] == date and i in rows), key=lambda d: d["at"], reverse=True)
    return {"chosen": [_story(rows[i], mine=i in held) for i in chosen], "left": [_story(r) for r in left], "tomorrow": [_story(rows[i], held_for=held[i]) for i in later],
            "ignored": [_story(rows[d["article_id"]]) for d in gone]}


def decide(news, desk, article_id: str, action: str, date: str, now: datetime) -> None:
    """today | tomorrow | ignore. Ignoring also takes the story out of the rules' pool, so the next intake cannot pick it again."""
    row = news.execute("SELECT status, reject_reason FROM articles WHERE id=?", (article_id,)).fetchone()
    if not row:
        raise KeyError(article_id)
    if action not in ("today", "tomorrow", "ignore"):
        raise ValueError(action)
    if stage(desk, date) != "review":
        raise PermissionError("this issue is already finalized")
    if action == "ignore":
        desk.execute("INSERT OR REPLACE INTO decisions VALUES (?,?,?,?)", (article_id, "ignore", date, stamp(now)))
        news.execute("UPDATE articles SET status='rejected', reject_reason='desk:ignored' WHERE id=?", (article_id,))
        return
    if row["reject_reason"] == "desk:ignored":
        news.execute("UPDATE articles SET status='new', reject_reason=NULL WHERE id=?", (article_id,))
    desk.execute("INSERT OR REPLACE INTO decisions VALUES (?,?,?,?)", (article_id, "use", date if action == "today" else add_days(date, 1), stamp(now)))


# ---------- the stages ----------

def set_issue(desk, date: str, **fields) -> None:
    if not issue_row(desk, date):
        desk.execute("INSERT INTO issues (date, state) VALUES (?, 'review')", (date,))
    if fields:
        desk.execute(f"UPDATE issues SET {', '.join(k + '=?' for k in fields)} WHERE date=?", (*fields.values(), date))


def finalize(news, desk, date: str, now: datetime) -> list:
    if stage(desk, date) != "review":
        raise PermissionError("this issue is already finalized")
    ids = [s["id"] for s in board(news, desk, date)["chosen"]]
    if not ids:
        raise ValueError("no stories chosen")
    set_issue(desk, date, state="finalized", list=json.dumps(ids), finalized_at=stamp(now), error=None)
    return ids


def final_list(desk, date: str) -> list:
    row = issue_row(desk, date)
    return json.loads(row["list"]) if row and row["list"] else []


def back_to_review(news, desk, date: str) -> None:
    """Reopen the list. Not once it is live, and not while its videos are being made."""
    if stage(desk, date) not in ("finalized", "ready", "failed"):
        raise PermissionError("this issue cannot be reopened now")
    ids = final_list(desk, date)
    news.executemany("UPDATE articles SET status='new', reject_reason=NULL WHERE id=? AND status='used'", [(i,) for i in ids])
    set_issue(desk, date, state="review", list=None, held=0, go_now=0, error=None)


def click_publish(news, desk, date: str, now: datetime) -> list:
    """Publish clicked: these stories are spoken for, so tomorrow's rules cannot run them again. The caller starts the build."""
    if stage(desk, date) not in ("finalized", "failed"):
        raise PermissionError("finalize the list first")
    ids = final_list(desk, date)
    news.executemany("UPDATE articles SET status='used', reject_reason=? WHERE id=?", [(f"issue:{date}", i) for i in ids])
    set_issue(desk, date, state="building", publish_clicked_at=stamp(now), error=None)
    return ids


# ---------- which stories were published ----------
# A paper goes online without anyone pressing Publish (daily_release), and that path wrote nothing about its stories into the
# news store. So Admin counted no published story at all and called them "too old" (the owner, 2 January 2027). The papers that
# are online are the truth: every story in one of them carries reject_reason "issue:DATE", whatever its status becomes later
# (a story older than two days turns "expired" like any other). Admin reads that mark and nothing else.

def published_lists(desk) -> dict:
    """{date: set of story ids} for every paper that is online: the desk's record of it and the public file, together."""
    out = {}
    for r in desk.execute("SELECT date, list FROM issues WHERE state='live'"):
        try:
            out[r["date"]] = {str(i) for i in json.loads(r["list"] or "[]")}
        except ValueError:
            out[r["date"]] = set()
    for path in (public_dir() / "issues").glob("*/issue.json"):
        try:
            page = json.loads(path.read_text())
            ids = {str(s["uid"]) for s in page.get("stories") or [] if isinstance(s, dict) and s.get("uid")}
        except (OSError, ValueError, AttributeError):
            continue
        out.setdefault(path.parent.name, set()).update(ids)
    return out


def mark_published(news, desk) -> int:
    """Write the mark for every story of every paper that is online. Does nothing when no paper changed since the last time
    (one small read), so every Admin page that shows stories can call it. Returns how many stories it marked."""
    rows = [[r["date"], r["live_at"], r["list"]] for r in desk.execute("SELECT date, list, live_at FROM issues WHERE state='live' ORDER BY date")]
    files = sorted([p.parent.name, p.stat().st_mtime_ns] for p in (public_dir() / "issues").glob("*/issue.json"))
    sign = hashlib.sha256(json.dumps([rows, files]).encode()).hexdigest()
    try:
        have = news.execute("SELECT value FROM notes WHERE key='published'").fetchone()
        if have and have[0] == sign:
            return 0
        marked = 0
        for date, ids in published_lists(desk).items():
            if len(date) != 10 or not ids:
                continue
            reason, ids = f"issue:{date}", sorted(ids)
            marks = ",".join("?" * len(ids))
            marked += news.execute(f"UPDATE articles SET reject_reason=? WHERE id IN ({marks}) AND COALESCE(reject_reason,'') NOT LIKE 'issue:%'", (reason, *ids)).rowcount
            news.execute(f"UPDATE articles SET reject_reason=NULL WHERE reject_reason=? AND status!='used' AND id NOT IN ({marks})", (reason, *ids))      # taken out of that paper afterwards
        news.execute("INSERT INTO notes VALUES ('published', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (sign,))
        news.commit()
        return marked
    except sqlite3.OperationalError:              # the collector holds the store just now: the next page load does it
        return 0


def picked_for(desk, today: str) -> dict:
    """{story id: date} for the papers whose list is fixed but which are not online yet."""
    out = {}
    for r in desk.execute("SELECT date, list FROM issues WHERE state!='live' AND list IS NOT NULL AND date >= ? ORDER BY date DESC", (today,)):
        try:
            out.update({str(i): r["date"] for i in json.loads(r["list"])})
        except ValueError:
            continue
    return out


# ---------- what the dashboard shows ----------

def record_run(desk, stats: dict, now: datetime, kind: str = "intake") -> None:
    """The intake's per-source counts (the dashboard reads the latest). The fast lane keeps its own, the last day of them."""
    if kind == "fast":
        desk.execute("INSERT INTO fast_runs (at, stats) VALUES (?,?)", (stamp(now), json.dumps(stats)))
        desk.execute("DELETE FROM fast_runs WHERE at < ?", (stamp(now - timedelta(days=2)),))
        return
    desk.execute("INSERT INTO runs (at, stats) VALUES (?,?)", (stamp(now), json.dumps(stats)))
