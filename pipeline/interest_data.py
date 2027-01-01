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
from .analytics import DATE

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
    """Published issues from the last `days` days (UTC), newest first. An issue carries the date of the paper's own zone, which can be
    a day ahead of UTC when it goes online, so the newest published one always counts."""
    today = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()
    low, high = (today - timedelta(days=days - 1)).isoformat(), (today + timedelta(days=1)).isoformat()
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
    copied          readers who copied some of its text. None as above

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
    front = {(r[0], r[1]): r[2:] for r in _rows("stats.db", "SELECT issue, story, SUM(seen), SUM(skipped), SUM(seen_open), SUM(dwell), SUM(read_secs), SUM(timed), SUM(comments_opened), SUM(sharers), SUM(source_readers), SUM(copied) FROM front WHERE issue BETWEEN ? AND ? GROUP BY issue, story", (low, high)) or []}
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
            seen, skipped, seen_open, dwell, f_secs, f_timed, talked, sharers, f_sources, copied = (f or (0,) * 10) if tracked else (None,) * 10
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
                "opens": reads, "open_readers": readers, "read_secs": secs, "timed": timed, "shares": shares, "source_clicks": sources, "copied": copied,
                "likes": likes.get(key, 0) if likes is not None and str(s.get("id", i)) in offered else None,
                "comments": None if comments is None else comments.get(key, 0)})
    return out


def layout(page: dict, date: str) -> dict:
    """What stands where in one issue, as public/js/issue.js and paper.js lay it out. Parts that issue doesn't have are left out.
    {"front": [names], "pages": [(page number, name, cards, in brief)], "films": how many, "films_on": the page they stand on}"""
    stories, videos = [s for s in page.get("stories") or [] if s.get("uid")], page.get("videos") or []
    in_film = {c.get("id") for v in videos for c in v.get("chapters") or []} if date >= FILM_ONLY_FROM else set()
    top = sum(s.get("sz") == "top" for s in stories[1:4])
    front = ["lead"] + ["brief"] * bool(page.get("brief")) + ["tops"] * bool(top) + ["pulse"] * ("pulse" in (page.get("polls") or {}))
    front += ["numbers"] * bool(page.get("nums")) + ["index"]
    pages, before, films_on = [], 1 + top, 0
    for n, name in enumerate(SECTION_NAMES[1:7], 1):
        mine = [s for s in stories if s.get("cat") == name and s.get("sz") not in ("lead", "top") and s["uid"] not in in_film]
        briefs = sum(s.get("sz") == "b" for s in mine)
        pages.append((n, name, len(mine) - briefs, briefs))
        films_on = n if before < 5 <= before + len(mine) else films_on          # Shots.place: after the fifth story
        before += len(mine)
    return {"front": front, "pages": pages, "films": len(videos), "films_on": films_on}


def parts_of(lay: dict) -> list[str]:
    """The names stats.js gives to the parts that a layout has."""
    out = [*lay["front"], *["films"] * bool(lay["films"]), "p0", "p7", "thread", "join"]
    for n, _, cards, briefs in lay["pages"]:
        out += [f"p{n}", *(f"p{n}.{k}" for k in range(1, min(cards, 3) + 1)), *[f"p{n}.more"] * (cards > 3), *[f"p{n}.brief"] * bool(briefs)]
    return out


def paper(days: int = 60, now: datetime | None = None) -> dict | None:
    """The paper's parts and what readers did with each: {"issue", "layout" (of the newest issue), "issues" (counted), "parts"}.
    parts: {name: {readers, seen, secs, tapped, copied, spots}}. spots: {square: readers who touched it}, 12 squares to a row, 8 rows. readers = everyone who opened the issues that had this part,
    counted per day: a part nobody got to is a zero, a part that was never counted is missing.
    Names are the ones in public/js/stats.js: lead, films, p1 (the whole AI page), p1.1 (its first card), p1.more, p1.brief ..."""
    dates = issue_dates(days, now)
    newest, page = next(((d, p) for d in dates if (p := _issue(d))), (None, None))
    if not newest:
        return None
    here = f"issue IN ({','.join('?' * len(dates))})"
    came = dict(_rows("stats.db", f"SELECT issue, SUM(n) FROM front_depth WHERE {here} GROUP BY issue", dates) or [])
    rows = _rows("stats.db", f"SELECT issue, substr(story, 2), SUM(seen), SUM(seen_open), SUM(dwell), SUM(copied) FROM front WHERE story LIKE '@%' AND {here} GROUP BY issue, story", dates) or []
    parts, done, counted = {}, defaultdict(dict), {r[0] for r in rows}
    for issue, name, *did in rows:
        done[issue][name] = did
    for issue in counted:
        there = parts_of(layout(p, issue)) if (p := _issue(issue)) else []
        for name in {*there, *done[issue]}:
            done[issue].setdefault(name, (0, 0, 0.0, 0))
    for issue, name, seen, tapped, secs, copied in ((i, n, *v) for i, ps in done.items() for n, v in ps.items()):
        p = parts.setdefault(name, {"readers": 0, "seen": 0, "secs": 0.0, "tapped": 0, "copied": 0, "spots": {}})
        for k, v in (("readers", max(came.get(issue, 0), seen)), ("seen", seen), ("secs", secs), ("tapped", tapped), ("copied", copied)):
            p[k] += v
    for name, cell, n in _rows("stats.db", f"SELECT part, cell, SUM(n) FROM front_spots WHERE {here} GROUP BY part, cell", dates) or []:
        if name in parts:
            parts[name]["spots"][cell] = n
    return {"issue": newest, "layout": layout(page, newest), "issues": len(counted), "parts": parts}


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
