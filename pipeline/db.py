"""SQLite storage. Every stage is a single transaction so reruns are safe."""
from __future__ import annotations

import hashlib
import sqlite3
from contextlib import contextmanager
from pathlib import Path

STATUSES = ("new", "selected_prime", "selected_card", "selected_glance", "rejected", "expired")
SLOTS = ("prime", "cards", "glance")
SLOT_STATUS = {"prime": "selected_prime", "cards": "selected_card", "glance": "selected_glance"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id            TEXT PRIMARY KEY,            -- sha1(canonical_url)[:16], stable across rebuilds
    canonical_url TEXT NOT NULL UNIQUE,
    source        TEXT NOT NULL,
    category      TEXT NOT NULL,
    source_weight INTEGER NOT NULL,
    title         TEXT NOT NULL,
    summary       TEXT NOT NULL DEFAULT '',
    image_url     TEXT,
    image_credit  TEXT,
    published_at  TEXT NOT NULL,               -- ISO-8601 UTC
    fetched_at    TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'new',
    score         REAL,
    reject_reason TEXT
);
CREATE INDEX IF NOT EXISTS idx_articles_status ON articles(status);
CREATE INDEX IF NOT EXISTS idx_articles_fetched ON articles(fetched_at);
CREATE TABLE IF NOT EXISTS notes (key TEXT PRIMARY KEY, value TEXT NOT NULL);      -- small facts the server keeps for itself (desk.mark_published)      -- All news lists the newest first
CREATE TABLE IF NOT EXISTS selections (        -- an article may appear in several slots
    slot       TEXT NOT NULL,
    rank       INTEGER NOT NULL,
    article_id TEXT NOT NULL REFERENCES articles(id),
    PRIMARY KEY (slot, article_id)
);
CREATE TABLE IF NOT EXISTS sightings (          -- the first time EACH source showed a story, kept even when dedupe merges copies
    article_id TEXT NOT NULL,
    source     TEXT NOT NULL,
    origin     TEXT NOT NULL,                  -- primary | newsroom | aggregator | social | tip
    seen_at    TEXT NOT NULL,
    domain     TEXT NOT NULL DEFAULT '',        -- the source's own site, to tell independent origins from syndicated copies
    PRIMARY KEY (article_id, source)
);
CREATE INDEX IF NOT EXISTS idx_sightings_seen ON sightings(seen_at);
CREATE TABLE IF NOT EXISTS signals (            -- social posts: title/link/snippet only, deleted at expires_at (7 days)
    id            TEXT PRIMARY KEY,            -- platform:post id
    platform      TEXT NOT NULL,
    author        TEXT NOT NULL,
    url           TEXT NOT NULL,
    snippet       TEXT NOT NULL DEFAULT '',     -- at most 280 characters, plain text
    posted_at     TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    metrics       TEXT NOT NULL DEFAULT '{}',
    links         TEXT NOT NULL DEFAULT '[]',   -- resolved canonical article links (no social, no shorteners)
    keywords      TEXT NOT NULL DEFAULT '[]',
    cluster_id    TEXT,
    article_id    TEXT,
    expires_at    TEXT NOT NULL,
    via           TEXT NOT NULL DEFAULT 'keyword'   -- allow (our list) | domain (a watched site) | keyword (anyone, on brief)
);
CREATE INDEX IF NOT EXISTS idx_signals_cluster ON signals(cluster_id);
CREATE INDEX IF NOT EXISTS idx_signals_expires ON signals(expires_at);
CREATE TABLE IF NOT EXISTS clusters (           -- what is trending and why: plain data, no model writes any of it
    id            TEXT PRIMARY KEY,
    kind          TEXT NOT NULL,               -- link | keyword
    label         TEXT NOT NULL,
    article_id    TEXT,
    first_post_at TEXT NOT NULL,
    first_author  TEXT NOT NULL,
    authors       INTEGER NOT NULL,
    velocity      REAL NOT NULL,
    amplifiers    TEXT NOT NULL DEFAULT '[]',
    links         TEXT NOT NULL DEFAULT '[]',
    timeline      TEXT NOT NULL DEFAULT '[]',
    trending      INTEGER NOT NULL DEFAULT 0,
    updated_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usage (              -- every paid read (X), counted once per item per UTC day as X bills it
    day      TEXT NOT NULL,
    platform TEXT NOT NULL,
    item_id  TEXT NOT NULL,
    cost_usd REAL NOT NULL,
    at       TEXT NOT NULL,
    PRIMARY KEY (day, platform, item_id)
);
CREATE TABLE IF NOT EXISTS usage_events (at TEXT NOT NULL, platform TEXT NOT NULL, event TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS transcripts (        -- a podcast publisher's own transcript link: private context for the editor, never published
    article_id TEXT PRIMARY KEY,
    url        TEXT NOT NULL,
    type       TEXT NOT NULL DEFAULT '',
    language   TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sitemap_seen (source TEXT NOT NULL, url TEXT NOT NULL, PRIMARY KEY (source, url));
CREATE TABLE IF NOT EXISTS fetch_state (
    source        TEXT PRIMARY KEY,
    etag          TEXT,
    last_modified TEXT,
    last_ok_at    TEXT,
    last_error    TEXT
);
"""


COLUMNS = {                                     # added later: an older news.db gains them on connect
    "origin": "TEXT NOT NULL DEFAULT 'newsroom'",
    "confidence": "TEXT NOT NULL DEFAULT 'reported'",   # confirmed | reported | developing, set by code (signals.confidence)
    "first_seen_at": "TEXT",
    "fate": "TEXT",                                 # what a paper's checks decided about it (pipeline/fates.py): spare | passed | failed:REASON | unrecorded
    "fate_issue": "TEXT",                           # the paper those checks were for
}
ORIGIN_RANK = {"primary": 0, "newsroom": 1, "aggregator": 2, "social": 3, "tip": 4}


def article_id(canonical_url: str) -> str:
    return hashlib.sha1(canonical_url.encode()).hexdigest()[:16]


def connect(path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)  # we manage transactions
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    have = {r[1] for r in conn.execute("PRAGMA table_info(articles)")}
    for name, decl in COLUMNS.items():
        if name not in have:
            conn.execute(f"ALTER TABLE articles ADD COLUMN {name} {decl}")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.rollback()
        raise
    else:
        conn.commit()
