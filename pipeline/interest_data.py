"""What readers did with each story, from every place it is counted, as one plain list. No reader is in it, only totals.

story_facts() is the contract between the reader counts and whatever learns from them (the desk's Reader interest page, the
story-picking engine). A number that was never measured is None, never 0: `seen` for an issue older than the counting,
`likes` for a story that had nothing to tap, `comments` when the comments database can't be read.
"""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import desk as dk
from .analytics import DATE, IST

FILM_ONLY_FROM = "2026-12-29"            # from this issue a story told in a film has no card of its own (public/js/issue.js)
SECTION_NAMES = ("Front page", "AI", "Technology", "Business", "Founders", "Launches", "Geopolitics", "Back page")


def _rows(name: str, sql: str, args=()) -> list | None:
    """Read only, so asking never creates or changes a database. None when it isn't there (yet)."""
    path = dk.data_dir() / name
    if not path.is_file():
        return None
    conn = None
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=10)
        return conn.execute(sql, args).fetchall()
    except sqlite3.OperationalError:                       # an older database without this table
        return None
    finally:
        if conn is not None:
            conn.close()


def _issue(date: str) -> dict | None:
    try:
        page = json.loads((Path(dk.public_dir()) / "issues" / date / "issue.json").read_text())
        return page if isinstance(page.get("stories"), list) else None
    except (OSError, ValueError, AttributeError):
        return None


def issue_dates(days: int, now: datetime | None = None) -> list[str]:
    """Published issues from the last `days` days (IST), newest first."""
    today = (now or datetime.now(timezone.utc)).astimezone(IST).date()
    low, high = (today - timedelta(days=days - 1)).isoformat(), today.isoformat()
    try:
        dates = json.loads((Path(dk.public_dir()) / "issues" / "index.json").read_text())["dates"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return sorted({d for d in dates if isinstance(d, str) and DATE.fullmatch(d) and low <= d <= high}, reverse=True)


def tracked_since() -> str | None:
    """The first day the page reported what was on screen."""
    rows = _rows("stats.db", "SELECT MIN(day) FROM front_depth")
    return rows[0][0] if rows else None


def story_facts(days: int = 60, now: datetime | None = None) -> list[dict]:
    """One dict per (issue, story) for the issues of the last `days` days, newest issue first, in the paper's order.

    issue, story (uid), title, category, source   from the published issue
    position        1 = the lead, counted down the page. None when no reader's page reported it
    section         the page of the paper the card stood on. None as above
    tracked         False when the issue is older than the counting. The six numbers below are then None
    seen            readers who had the card on screen for a second or more
    skipped         readers who scrolled past it in less, and never opened it
    dwell_secs      seconds the card was on screen, all readers together (at most 120 per reader a day)
    seen_open       readers who saw the card and opened the story: seen_open / seen is the open rate
    comments_opened readers who opened its comments
    has_card        False when the story was only in a film. Then seen, skipped, dwell_secs, seen_open and position are None
    opens           every open; open_readers: readers, once a day each
    read_secs       seconds inside the story. Tracked: at most 1800 per reader a day, and timed = readers with a time.
    timed           Before that: every sitting counted, and timed = sittings
    shares, source_clicks   Tracked: readers, once a day each. Before that: every tap
    likes           reactions and poll votes. None when the story offered neither
    comments        comments still up

    "Readers" are counted per day: someone who comes back tomorrow counts again. That is as far as a count without
    a cookie or an id can go."""
    issues = [(d, page) for d in issue_dates(days, now) if (page := _issue(d))]
    if not issues:
        return []
    low, high = issues[-1][0], issues[0][0]
    started = _rows("stats.db", "SELECT MIN(day) FROM daily")
    counted_since = started[0][0] if started else None
    since = tracked_since()
    old = {(r[0], r[1]): r[2:] for r in _rows("stats.db", "SELECT issue, story, SUM(reads), SUM(readers), SUM(secs), SUM(timed), SUM(shares), SUM(sources) FROM stories WHERE issue BETWEEN ? AND ? GROUP BY issue, story", (low, high)) or []}
    front = {(r[0], r[1]): r[2:] for r in _rows("stats.db", "SELECT issue, story, SUM(seen), SUM(skipped), SUM(seen_open), SUM(dwell), SUM(read_secs), SUM(timed), SUM(comments_opened), SUM(sharers), SUM(source_readers) FROM front WHERE issue BETWEEN ? AND ? GROUP BY issue, story", (low, high)) or []}
    measured = {k[0] for k, r in front.items() if r[0] or r[1]}
    place = {(r[0], r[1]): r[2:4] for r in _rows("stats.db", "SELECT issue, story, pos, section FROM front_place WHERE issue BETWEEN ? AND ? ORDER BY n, pos DESC", (low, high)) or []}      # the most reported wins
    talk = _rows("discussion.db", "SELECT issue, thread, COUNT(*) FROM comments WHERE deleted=0 AND issue BETWEEN ? AND ? GROUP BY issue, thread", (low, high))
    taps = _rows("reader_activity.db", "SELECT issue, target, COUNT(*) FROM engagement WHERE issue BETWEEN ? AND ? GROUP BY issue, target", (low, high))
    comments = None if talk is None else {(r[0], r[1]): r[2] for r in talk}
    likes = None if taps is None else {(r[0], r[1]): r[2] for r in taps}
    out = []
    for date, page in issues:
        tracked = bool(since and date >= since and date in measured)
        counted = bool(counted_since and date >= counted_since)
        in_film = {c.get("id") for v in page.get("videos") or [] for c in v.get("chapters") or []} if date >= FILM_ONLY_FROM else set()
        offered = {str(k) for part in ("rx", "polls") for k in page.get(part) or {}}
        for i, s in enumerate(page["stories"]):
            uid = s.get("uid")
            if not uid:
                continue
            key = (date, uid)
            reads, readers, secs, timed, shares, sources = old.get(key) or ((0,) * 6 if counted else (None,) * 6)
            f = front.get(key)
            card = uid not in in_film or s.get("sz") in ("lead", "top")
            seen, skipped, seen_open, dwell, f_secs, f_timed, talked, sharers, f_sources = (f or (0,) * 9) if tracked else (None,) * 9
            if tracked:
                secs, timed, shares, sources = f_secs, f_timed, sharers, f_sources
            if not card:
                seen = skipped = seen_open = dwell = None
            pos, section = place.get(key) or (None, None)
            src = s.get("src") or [None]
            out.append({
                "issue": date, "story": uid, "title": s.get("t") or "", "category": s.get("cat") or "", "source": src[0] or "",
                "position": None if pos is None else pos + 1, "section": SECTION_NAMES[section] if section is not None and section < len(SECTION_NAMES) else None,
                "tracked": tracked, "has_card": card, "seen": seen, "skipped": skipped, "dwell_secs": dwell, "seen_open": seen_open, "comments_opened": talked,
                "opens": reads, "open_readers": readers, "read_secs": secs, "timed": timed, "shares": shares, "source_clicks": sources,
                "likes": likes.get(key, 0) if likes is not None and str(s.get("id", i)) in offered else None,
                "comments": None if comments is None else comments.get(key, 0)})
    return out


def depth(days: int = 60, now: datetime | None = None) -> list[tuple[int, int]]:
    """[(position, readers who got at least that far)] from 1 down to the deepest anyone went, over the same issues."""
    dates = issue_dates(days, now)
    since = tracked_since()
    dates = [d for d in dates if since and d >= since]
    if not dates:
        return []
    ends = defaultdict(int)
    for pos, n in _rows("stats.db", f"SELECT pos, SUM(n) FROM front_depth WHERE issue IN ({','.join('?' * len(dates))}) GROUP BY pos", dates) or []:
        ends[pos] += n
    out, still = [], 0
    for pos in range(max((p for p, n in ends.items() if n), default=-1), -1, -1):
        still += ends[pos]
        out.append((pos + 1, still))
    return out[::-1]
