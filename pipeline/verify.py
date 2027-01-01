"""Is it real? What stands between a false story and the paper (the owner and his co-founder, 1 January 2027).

Bought does not judge truth by itself and no AI takes part. A story is trusted for four plain reasons, all recorded:
  1. it comes from a source on the checked list, each with a trust level (pipeline/sources.live.yaml);
  2. its original page opens, carries a date inside the paper's 24 hours and enough text (pipeline/source_pool.py);
  3. it is not a repeat of an event already reported (the same checks);
  4. no fact-checker has published a verdict about it. That last one is this module: the fact-checkers of
     pipeline/factcheck.yaml are read, and a story whose headline matches one of their recent headlines is disputed.

verify_mode (desk settings): "watch" only writes the disputed stories down (out/issues/DATE/verification.json, shown in
Admin, Algorithm); "on" also keeps them out of the paper. Matching headlines is blunt, so it starts as watch: look at what
it finds before it is allowed to hold anything back. Trouble here never stops the paper.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from . import daily_release, desk as dk
from .output import write_feed
from .text import jaccard, title_tokens

log = logging.getLogger(__name__)
FEEDS = Path(__file__).with_name("factcheck.yaml")
KEEP_DAYS = 30            # a verdict older than this is not held against a fresh story
EVERY = timedelta(hours=6)
ALIKE = 0.5               # share of the two headlines' words that must be the same ...
SHARED = 4                # ... and at least this many words
NETWORK = True            # the tests switch this off (tests/conftest.py): they never call a real fact-checker
SCHEMA = """
CREATE TABLE IF NOT EXISTS factchecks (id TEXT PRIMARY KEY, source TEXT NOT NULL, title TEXT NOT NULL, url TEXT NOT NULL, published_at TEXT, fetched_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS factcheck_runs (at TEXT NOT NULL, source TEXT NOT NULL, found INTEGER NOT NULL, error TEXT);
"""


def feeds(path: Path = FEEDS) -> list:
    rows = (yaml.safe_load(path.read_text()) or {}).get("feeds") or []
    return [{"name": str(r["name"]), "url": str(r["url"]), "region": str(r.get("region") or ""), "note": str(r.get("note") or ""), "enabled": r.get("enabled", True) is not False}
            for r in rows if isinstance(r, dict) and r.get("name") and str(r.get("url", "")).startswith("https://")]


def mode(desk) -> str:
    return dk.get_settings(desk)["verify_mode"]


def last_read(news):
    news.executescript(SCHEMA)
    row = news.execute("SELECT MAX(at) FROM factcheck_runs").fetchone()
    return row[0] if row else None


def collect(news, cfg, now: datetime, fetch=None, force: bool = False) -> dict:
    """Read the fact-checkers' feeds, at most every six hours. fetch(feed) -> bytes is for tests. Returns {name: found or the error}."""
    news.executescript(SCHEMA)
    seen = last_read(news)
    if seen and not force and now - datetime.strptime(seen, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) < EVERY:
        return {}
    if not fetch and not NETWORK:
        return {}
    from .config import make_source
    from .ingest import LiveFetcher, parse_feed
    live = None if fetch else LiveFetcher(cfg)
    out = {}
    try:
        for feed in (f for f in feeds() if f["enabled"]):
            source = make_source({"name": feed["name"], "type": "rss", "url": feed["url"], "weight": 3, "category": "Technology", "origin": "newsroom"})
            try:
                items = parse_feed(fetch(feed) if fetch else live.fetch(source, None).content, source, now)
                for item in items:
                    if not item.title or not item.link:
                        continue
                    news.execute("INSERT OR IGNORE INTO factchecks VALUES (?,?,?,?,?,?)",
                                 (hashlib.sha256(item.link.encode()).hexdigest()[:16], feed["name"], item.title[:300], item.link, dk.stamp(item.published) if item.published else None, dk.stamp(now)))
                out[feed["name"]] = len(items)
                news.execute("INSERT INTO factcheck_runs VALUES (?,?,?,NULL)", (dk.stamp(now), feed["name"], len(items)))
            except Exception as exc:                        # one fact-checker that does not answer is not a reason to stop
                out[feed["name"]] = f"{type(exc).__name__}: {exc}"[:160]
                news.execute("INSERT INTO factcheck_runs VALUES (?,?,0,?)", (dk.stamp(now), feed["name"], out[feed["name"]]))
    finally:
        if live:
            live.close()
    news.execute("DELETE FROM factchecks WHERE fetched_at < ?", (dk.stamp(now - timedelta(days=KEEP_DAYS * 3)),))
    news.execute("DELETE FROM factcheck_runs WHERE at < ?", (dk.stamp(now - timedelta(days=KEEP_DAYS)),))
    news.commit()
    return out


def disputes(news, stories: list, now: datetime) -> dict:
    """{story id: [{source, title, url}]}: fact-checks of the last 30 days whose headline says much the same as the story's."""
    news.executescript(SCHEMA)
    since = dk.stamp(now - timedelta(days=KEEP_DAYS))
    known = [(title_tokens(r["title"]), r) for r in news.execute("SELECT source, title, url FROM factchecks WHERE COALESCE(published_at, fetched_at) >= ?", (since,))]
    out = {}
    for s in stories:
        mine = title_tokens(s["title"] or "")
        hits = [{"source": r["source"], "title": r["title"], "url": r["url"]} for theirs, r in known
                if len(mine & theirs) >= SHARED and jaccard(mine, theirs) >= ALIKE]
        if hits:
            out[s["id"]] = hits[:3]
    return out


def path(date: str) -> Path:
    return daily_release.root_for(date) / "verification.json"


def record(date: str):
    try:
        found = json.loads(path(date).read_text())
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) and found.get("issue") == date else None


def held(desk, date: str) -> set:
    """The stories kept out of this paper: only while the check is on."""
    if mode(desk) != "on":
        return set()
    return {d["id"] for d in (record(date) or {}).get("disputed") or [] if isinstance(d, dict) and d.get("id")}


def run(news, desk, cfg, date: str, now: datetime, stories: list, fetch=None) -> dict:
    """Once per paper, before the stories are picked: read the fact-checkers, compare, write the result down."""
    collect(news, cfg, now, fetch=fetch)              # what each fact-checker answered is kept in factcheck_runs, not in the paper's record
    found = disputes(news, stories, now)
    by = {s["id"]: s for s in stories}
    out = {"issue": date, "at": dk.stamp(now), "mode": mode(desk), "checked": len(stories), "feeds": [f["name"] for f in feeds() if f["enabled"]],
           "known": news.execute("SELECT COUNT(*) FROM factchecks").fetchone()[0],
           "disputed": [{"id": uid, "title": by[uid]["title"], "source": by[uid].get("source") or "", "matches": hits} for uid, hits in found.items()]}
    write_feed(out, path(date))
    return out
