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
"""
PLATFORMS = ("bluesky", "telegram", "discord", "x", "linkedin")
# posts a day per network (X link posts cost money: keep it small), and minutes after the issue goes live
DEFAULTS = {"auto_post": "0", "max_bluesky": "5", "max_telegram": "5", "max_discord": "3", "max_x": "2", "max_linkedin": "1",
            "enabled_bluesky": "1", "enabled_telegram": "1", "enabled_discord": "1", "enabled_x": "1", "enabled_linkedin": "1",
            "slots": "15,120,270,480,720", "explore": "0.25"}


def stamp(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def migrate(desk) -> None:
    desk.executescript(SCHEMA)


def settings(desk) -> dict:
    migrate(desk)
    out = dict(DEFAULTS)
    out.update({r["key"]: r["value"] for r in desk.execute("SELECT key, value FROM social_settings")})
    return out


def save_settings(desk, values: dict) -> None:
    migrate(desk)
    for k, v in values.items():
        if k in DEFAULTS:
            desk.execute("INSERT INTO social_settings (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, str(v)))


def add_post(desk, now: datetime, site: str, issue: str, platform: str, kind: str, story: str, text: str, target: str, media: dict, features: dict, when: datetime):
    """One planned post; the same (issue, network, kind, story) is only ever planned once."""
    migrate(desk)
    token = secrets.token_urlsafe(6)
    cur = desk.execute("INSERT OR IGNORE INTO social_posts (issue, platform, kind, story, token, text, link, target, media, features, scheduled_at, created_at)"
                       " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                       (issue, platform, kind, story, token, text, f"{site.rstrip('/')}/go/{token}", target, json.dumps(media), json.dumps(features), stamp(when), stamp(now)))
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
