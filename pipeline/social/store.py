"""Social tables, in the desk database (the same file as issues and tips)."""
from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS social_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, issue TEXT NOT NULL, platform TEXT NOT NULL, kind TEXT NOT NULL, story TEXT NOT NULL DEFAULT '',
    token TEXT NOT NULL UNIQUE, text TEXT NOT NULL, link TEXT NOT NULL, target TEXT NOT NULL, media TEXT NOT NULL DEFAULT '{}',
    features TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'planned', error TEXT, scheduled_at TEXT NOT NULL,
    posted_at TEXT, external_id TEXT, url TEXT, created_at TEXT NOT NULL, UNIQUE (issue, platform, kind, story));
CREATE INDEX IF NOT EXISTS idx_social_status ON social_posts(status, scheduled_at);
CREATE TABLE IF NOT EXISTS social_metrics (
    post_id INTEGER NOT NULL, at TEXT NOT NULL, views INTEGER, likes INTEGER, shares INTEGER, replies INTEGER, raw TEXT, PRIMARY KEY (post_id, at));
CREATE TABLE IF NOT EXISTS social_clicks (post_id INTEGER NOT NULL, day TEXT NOT NULL, humans INTEGER NOT NULL DEFAULT 0, bots INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (post_id, day));
CREATE TABLE IF NOT EXISTS social_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS social_accounts (
    platform TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT 'connected', name TEXT, external_id TEXT, access_token TEXT, refresh_token TEXT, expires_at TEXT,
    refresh_expires_at TEXT, scopes TEXT, settings TEXT NOT NULL DEFAULT '{}', connected_at TEXT, updated_at TEXT, tried_at TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS social_oauth (state TEXT PRIMARY KEY, platform TEXT NOT NULL, verifier TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS social_buffer_assets (
    organization TEXT NOT NULL, source TEXT NOT NULL, asset_id TEXT NOT NULL, ready_at TEXT NOT NULL,
    PRIMARY KEY (organization, source));
CREATE TABLE IF NOT EXISTS social_buffer_channels (
    organization TEXT NOT NULL, platform TEXT NOT NULL, channel_id TEXT NOT NULL,
    attempts INTEGER NOT NULL, next_check TEXT NOT NULL, PRIMARY KEY (organization, platform));
"""
# Telegram is deferred (the owner's call, 2026-12-05): its adapter is kept in platforms.py but it is not planned, posted or shown.
PLATFORMS = ("discord", "bluesky", "x", "youtube", "pinterest", "linkedin", "instagram", "threads", "facebook", "reddit", "tiktok", "snapchat")
MAX_PER_DAY = {p: 3 for p in PLATFORMS}
# Three daily films per enabled network. Paid X posting remains separately gated.
# Slots are minutes after the complete issue goes live.
DEFAULTS = {"auto_post": "0", "allow_paid_x": "0", "slots": "15,495,975", "explore": "0.25",
            **{f"max_{p}": str(n) for p, n in MAX_PER_DAY.items()}, **{f"enabled_{p}": "1" for p in MAX_PER_DAY}}


def video_slots(value: str, *, stored=False) -> tuple[int, ...]:
    """Minutes since public release. Old desks could store extra per-story slots."""
    parts = [s.strip() for s in value.split(",")]
    error = "Choose three different times in release order within 24 hours of publication."
    if stored and len(parts) > 3:
        parts = parts[:3]
    if len(parts) != 3 or any(not (s.isascii() and s.isdigit() and len(s) <= 4) for s in parts):
        raise ValueError(error)
    minutes = tuple(map(int, parts))
    if not minutes[0] < minutes[1] < minutes[2] < 1440:
        raise ValueError(error)
    return minutes


def stamp(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def migrate(desk) -> None:
    desk.executescript(SCHEMA)
    desk.execute("UPDATE social_posts SET status='skipped', error='Telegram is deferred.' WHERE platform='telegram' AND status='planned'")


def settings(desk, *, legacy_stories=False) -> dict:
    migrate(desk)
    out = dict(DEFAULTS)
    if legacy_stories:
        out["slots"] = "15,120,270,480,720"
    out.update({r["key"]: r["value"] for r in desk.execute("SELECT key, value FROM social_settings")})
    return out


def save_settings(desk, values: dict) -> None:
    if "slots" in values:
        values = {**values, "slots": ",".join(map(str, video_slots(values["slots"])))}
    migrate(desk)
    for k, v in values.items():
        if k in DEFAULTS:
            desk.execute("INSERT INTO social_settings (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, str(v)))


def buffer_asset(desk, organization, url):
    """The same immutable playback file can be reused across all channels in one workspace."""
    row = desk.execute("SELECT asset_id FROM social_buffer_assets WHERE organization=? AND source=?", (organization, url)).fetchone()
    return row[0] if row else None


def save_buffer_asset(desk, organization, url, asset_id, now):
    desk.execute("INSERT OR REPLACE INTO social_buffer_assets (organization, source, asset_id, ready_at) VALUES (?,?,?,?)",
                 (organization, url, asset_id, stamp(now)))


def buffer_channel(desk, organization, platform):
    row = desk.execute("SELECT channel_id,attempts,next_check FROM social_buffer_channels WHERE organization=? AND platform=?",
                       (organization, platform)).fetchone()
    return dict(row) if row else {"channel_id": "", "attempts": 0, "next_check": ""}


def save_buffer_channel(desk, organization, platform, channel, attempts, next_check):
    # Pin the first verified ID. A disconnect or stale response cannot silently switch the channel.
    desk.execute("""INSERT INTO social_buffer_channels (organization, platform, channel_id, attempts, next_check)
                    VALUES (?,?,?,?,?) ON CONFLICT(organization,platform) DO UPDATE SET
                    channel_id=excluded.channel_id, attempts=excluded.attempts, next_check=excluded.next_check
                    WHERE social_buffer_channels.channel_id=''""",
                 (organization, platform, channel, attempts, stamp(next_check)))


def add_post(desk, now: datetime, site: str, issue: str, platform: str, kind: str, story: str, text: str, target: str, media: dict, features: dict, when: datetime):
    """One planned post; the same (issue, network, kind, story) is only ever planned once."""
    migrate(desk)
    token = secrets.token_urlsafe(6)
    args = (issue, platform, kind, story, token, text, f"{site.rstrip('/')}/go/{token}", target,
            json.dumps(media), json.dumps(features), stamp(when), stamp(now))
    sql = """INSERT OR IGNORE INTO social_posts
             (issue, platform, kind, story, token, text, link, target, media, features, scheduled_at, created_at)
             SELECT ?,?,?,?,?,?,?,?,?,?,?,?"""
    if kind == "roundup" and features.get("position") is not None:
        # File names can change during a rebuild. The daily slot is still the
        # same. Check and claim it in a single SQLite statement across workers.
        sql += """ WHERE NOT EXISTS (
            SELECT 1 FROM social_posts WHERE issue=? AND platform=? AND kind='roundup'
            AND CAST(json_extract(features, '$.position') AS TEXT)=?
        )"""
        args += (issue, platform, str(features["position"]))
    cur = desk.execute(sql, args)
    return cur.lastrowid if cur.rowcount else None


def posts(desk, issue: str | None = None, limit: int = 200) -> list:
    migrate(desk)
    q = "SELECT * FROM social_posts" + (" WHERE issue=?" if issue else "") + " ORDER BY scheduled_at DESC, id DESC LIMIT ?"
    return desk.execute(q, ((issue, limit) if issue else (limit,))).fetchall()


def latest_metrics(desk, post_id: int):
    return desk.execute("SELECT * FROM social_metrics WHERE post_id=? ORDER BY at DESC LIMIT 1", (post_id,)).fetchone()


def clicks(desk, post_id: int) -> tuple:
    r = desk.execute("SELECT COALESCE(SUM(humans),0) h, COALESCE(SUM(bots),0) b FROM social_clicks WHERE post_id=?", (post_id,)).fetchone()
    return r["h"], r["b"]


def count_click(desk, token: str, human: bool, now: datetime) -> str | None:
    """Where the short link goes, counting the visit (people and link-preview robots apart). None for a token we never made."""
    migrate(desk)
    r = desk.execute("SELECT id, target FROM social_posts WHERE token=?", (token,)).fetchone()
    if not r:
        return None
    day = now.astimezone(timezone.utc).strftime("%Y-%m-%d")
    desk.execute("INSERT OR IGNORE INTO social_clicks (post_id, day) VALUES (?,?)", (r["id"], day))
    desk.execute(f"UPDATE social_clicks SET {'humans' if human else 'bots'}={'humans' if human else 'bots'}+1 WHERE post_id=? AND day=?", (r["id"], day))
    return r["target"]
