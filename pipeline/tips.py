"""Reader tips: POST /api/tip (public) and the desk's Tips inbox. There is no reader-facing form yet (the UI is frozen).

A tip is up to 2 links and a short note, with an optional email for a reply. It is never shown to other readers. Its text
is untrusted data: plain text, capped, shown escaped, never read as an instruction. The email is deleted after 30 days.
A tip becomes a candidate only when the owner says so: origin tip, confidence developing until an official source or a
second origin sees the same story (signals.update_confidence).
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from .db import article_id, transaction
from .text import untrusted
from .urls import canonicalize_url

SCHEMA = """
CREATE TABLE IF NOT EXISTS tips (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, links TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', email TEXT,
    status TEXT NOT NULL DEFAULT 'new', title TEXT, site TEXT, resolved INTEGER NOT NULL DEFAULT 0, article_id TEXT, group_key TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_tips_group ON tips(group_key);
"""
MAX_LINKS, MAX_NOTE, MAX_BODY = 2, 500, 4096
EMAIL = re.compile(r"^[^@\s<>\"']{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,63}$")
STATUSES = ("new", "used", "dismissed")


class TipError(ValueError):
    pass


def migrate(desk) -> None:
    desk.executescript(SCHEMA)


def _stamp(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean(form: dict) -> dict:
    """The tip as we keep it, or TipError with what is wrong (never echoing what was sent)."""
    raw = form.get("links")
    raw = raw if isinstance(raw, list) else [form.get("link"), form.get("link2")]
    links = []
    for u in raw[:5]:
        if not u:
            continue
        if not isinstance(u, str) or len(u) > 2000:
            raise TipError("A link must be a web address.")
        try:
            c = canonicalize_url(u.strip())
        except ValueError:
            raise TipError("A link must start with https://.") from None
        if c not in links:
            links.append(c)
    if not links:
        raise TipError("Add a link to the story.")
    if len(links) > MAX_LINKS:
        raise TipError("Up to 2 links.")
    note = form.get("note") or ""
    if not isinstance(note, str) or len(note) > 4 * MAX_NOTE:
        raise TipError("The note is too long.")
    email = form.get("email") or ""
    if not isinstance(email, str):
        raise TipError("That email address doesn't look right.")
    email = email.strip().lower()
    if email and not EMAIL.match(email):
        raise TipError("That email address doesn't look right.")
    return {"links": links, "note": untrusted(note, MAX_NOTE), "email": email or None}


def submit(desk, form: dict, now: datetime) -> int:
    migrate(desk)
    t = clean(form)
    key = t["links"][0]
    with_tx = desk.execute("INSERT INTO tips (at, links, note, email, group_key) VALUES (?,?,?,?,?)", (_stamp(now), json.dumps(t["links"]), t["note"], t["email"], key))
    return with_tx.lastrowid


def limiter_key(ip: str, salt: bytes) -> str:
    """A rate limit on a hash of the day's random salt and the address: no IP is ever stored."""
    return hashlib.sha256(salt + (ip or "").encode()).hexdigest()[:24]


def resolve(desk, fetcher, limit: int = 10) -> int:
    """Title and site of each new tip's first link, from the page itself (robots.txt honoured)."""
    migrate(desk)
    done = 0
    for r in desk.execute("SELECT id, links FROM tips WHERE resolved=0 ORDER BY id LIMIT ?", (limit,)).fetchall():
        link = json.loads(r["links"])[0]
        title = fetcher.page_title(link) if hasattr(fetcher, "page_title") else None
        host = (urlsplit(link).hostname or "").removeprefix("www.")
        desk.execute("UPDATE tips SET title=?, site=?, resolved=1 WHERE id=?", (untrusted(title, 200) if title else None, host, r["id"]))
        done += 1
    return done


def inbox(desk, status: str = "new") -> list:
    """Tips grouped by their first link, newest group first."""
    migrate(desk)
    rows = desk.execute("SELECT * FROM tips WHERE status=? ORDER BY id DESC", (status if status in STATUSES else "new",)).fetchall()
    groups = {}
    for r in rows:
        g = groups.setdefault(r["group_key"], {"key": r["group_key"], "tips": [], "title": None, "site": None, "links": []})
        g["tips"].append(dict(r))
        g["title"] = g["title"] or r["title"]
        g["site"] = g["site"] or r["site"]
        g["links"] = list(dict.fromkeys(g["links"] + json.loads(r["links"])))
    return list(groups.values())


def counts(desk) -> dict:
    migrate(desk)
    return {r["status"]: r["n"] for r in desk.execute("SELECT status, COUNT(*) n FROM tips GROUP BY status")}


def set_status(desk, group_key: str, status: str) -> None:
    if status not in STATUSES:
        raise ValueError(status)
    migrate(desk)
    desk.execute("UPDATE tips SET status=? WHERE group_key=?", (status, group_key))


def to_candidate(desk, news, group_key: str, now: datetime, brief=None) -> str:
    """The owner's call: the tip's story becomes a candidate on the Review page (origin tip, confidence developing)."""
    migrate(desk)
    r = desk.execute("SELECT * FROM tips WHERE group_key=? ORDER BY id LIMIT 1", (group_key,)).fetchone()
    if not r:
        raise KeyError(group_key)
    link = json.loads(r["links"])[0]
    aid = article_id(link)
    title = r["title"] or f"Reader tip: {r['site'] or link}"
    section = (brief.section_for(title, "") if brief else None) or "Technology"
    stamp = _stamp(now)
    with transaction(news):
        news.execute("INSERT OR IGNORE INTO articles (id, canonical_url, source, category, source_weight, title, summary, image_url, image_credit,"
                     " published_at, fetched_at, origin, confidence, first_seen_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (aid, link, "Reader tip", section, 2, title, "", None, None, r["at"], stamp, "tip", "developing", r["at"]))
        news.execute("INSERT OR IGNORE INTO sightings VALUES (?,?,?,?,?)", (aid, "Reader tip", "tip", r["at"], ""))
    from .signals import update_confidence
    update_confidence(news)
    desk.execute("UPDATE tips SET status='used', article_id=? WHERE group_key=?", (aid, group_key))
    return aid


def forget_emails(desk, now: datetime) -> int:
    migrate(desk)
    return desk.execute("UPDATE tips SET email=NULL WHERE email IS NOT NULL AND at < ?", (_stamp(now - timedelta(days=30)),)).rowcount
