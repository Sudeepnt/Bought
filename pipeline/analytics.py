"""Reader counts for the desk's dashboard, kept on this server (stats.db), never sent anywhere.

No cookie, no stored id, no IP address. A visitor is counted once a day by a hash of (that day's random salt, IP, browser);
the salt is deleted the day after, so a hash can't be linked to a person or to the same reader on another day. The page
remembers only the date of its first visit (localStorage, never sent as an id), which says whether a visit is a new reader.

Hits are queued in memory and written every few seconds in one transaction, so a crowd at 06:00 UTC costs the server
almost nothing. Only daily totals are kept long term; the per-visitor rows that make "unique" possible are dropped after
two days.

What readers do with each story on the paper (seen, passed over, time on the card, comments opened...) goes to the front_*
tables, where a visitor counts once per story, day and action and the time from one visitor is capped. The parts of the
paper (the films, the numbers, a page...) are counted the same way, under their name with an @ before it, and front_spots holds how many readers
touched which square of them. Copying counts as an action; what was copied is never sent. interest_data.py reads them. The older `stories` totals keep counting every open, share and click, as the dashboard always has.
"""
from __future__ import annotations

import hashlib
import ipaddress
import re
import secrets
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

UTC = timezone.utc            # days and hours are UTC since 1 January 2027 (the owner); rows before that were counted by Indian time
KINDS = {"visit", "view", "read", "time", "listen", "share", "source", "front", "boxes", "comments", "copy"}
VIEWS = {"paper", "radio", "advertise", "spec"}
BOT = re.compile(r"bot|crawl|spider|slurp|preview|headless|lighthouse|monitor|curl|wget|python|httpclient|java/|go-http|facebookexternalhit|embedly|whatsapp|telegram", re.I)
STORY = re.compile(r"[0-9a-f]{6,40}")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
LANG = re.compile(r"[a-z]{2,3}(-[A-Za-z]{2,4})?")
ZONE = re.compile(r"[A-Za-z_]+(/[A-Za-z0-9_+-]+){0,2}")
HOST = re.compile(r"[a-z0-9.-]{1,80}")
QUEUE_MAX = 50_000                      # if the writer ever falls behind, drop hits rather than memory

SEEN, SKIPPED, OPENED, COMMENTS, SHARED, SOURCE, TIMED, COPIED = 1, 2, 4, 8, 16, 32, 64, 128      # what one visitor did with one story today
FRONT_COLUMN = {SEEN: "seen", SKIPPED: "skipped", COMMENTS: "comments_opened", SHARED: "sharers", SOURCE: "source_readers", TIMED: "timed", COPIED: "copied"}
FRONT_CARDS = 40                        # cards in one message from the page
POSITIONS, SECTIONS = 250, 8
DWELL_CAP, READ_CAP = 120.0, 1800.0     # seconds one visitor can add to one story in a day: on its card, and inside it
STORIES_CAP = 400                       # stories and parts of the paper one visitor can count for in a day (an issue has about 90)
BOX = re.compile(r"p[0-7](\.([123]|more|brief))?|lead|brief|tops|films|pulse|numbers|talk|index|thread|join")      # parts of the paper, named by stats.js
BOXES, BOX_CAP = 60, 900.0              # parts in one message; seconds one visitor can add to one part in a day (the films last minutes)
SPOTS, SPOTS_SENT, SPOTS_CAP = 12 * 8, 20, 300      # a part is 12 squares wide and 8 high; touched squares in one message per part, and from one visitor in a day
BROWSERS_CAP = 40                       # visitors one internet address can add in a day (a home, an office; not a script)

SCHEMA = """
CREATE TABLE IF NOT EXISTS salts (day TEXT PRIMARY KEY, salt TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS seen (day TEXT NOT NULL, visitor TEXT NOT NULL, what TEXT NOT NULL, PRIMARY KEY (day, visitor, what)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS daily (day TEXT PRIMARY KEY, visitors INTEGER NOT NULL DEFAULT 0, new_visitors INTEGER NOT NULL DEFAULT 0,
    visits INTEGER NOT NULL DEFAULT 0, reads INTEGER NOT NULL DEFAULT 0, readers INTEGER NOT NULL DEFAULT 0, read_secs REAL NOT NULL DEFAULT 0,
    listens INTEGER NOT NULL DEFAULT 0, shares INTEGER NOT NULL DEFAULT 0, sources INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS hours (day TEXT NOT NULL, hour INTEGER NOT NULL, visitors INTEGER NOT NULL DEFAULT 0, visits INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (day, hour));
CREATE TABLE IF NOT EXISTS dims (day TEXT NOT NULL, dim TEXT NOT NULL, value TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (day, dim, value));
CREATE TABLE IF NOT EXISTS stories (issue TEXT NOT NULL, story TEXT NOT NULL, day TEXT NOT NULL, reads INTEGER NOT NULL DEFAULT 0, readers INTEGER NOT NULL DEFAULT 0,
    secs REAL NOT NULL DEFAULT 0, timed INTEGER NOT NULL DEFAULT 0, shares INTEGER NOT NULL DEFAULT 0, sources INTEGER NOT NULL DEFAULT 0, listens INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (issue, story, day));
CREATE INDEX IF NOT EXISTS stories_day ON stories(day);
CREATE TABLE IF NOT EXISTS front (issue TEXT NOT NULL, story TEXT NOT NULL, day TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 0, skipped INTEGER NOT NULL DEFAULT 0,
    seen_open INTEGER NOT NULL DEFAULT 0, dwell REAL NOT NULL DEFAULT 0, read_secs REAL NOT NULL DEFAULT 0, timed INTEGER NOT NULL DEFAULT 0,
    comments_opened INTEGER NOT NULL DEFAULT 0, sharers INTEGER NOT NULL DEFAULT 0, source_readers INTEGER NOT NULL DEFAULT 0, copied INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (issue, story, day)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS front_spots (issue TEXT NOT NULL, part TEXT NOT NULL, cell INTEGER NOT NULL, day TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (issue, part, cell, day)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS front_place (issue TEXT NOT NULL, story TEXT NOT NULL, pos INTEGER NOT NULL, section INTEGER NOT NULL, n INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (issue, story, pos, section)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS front_depth (issue TEXT NOT NULL, day TEXT NOT NULL, pos INTEGER NOT NULL, n INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (issue, day, pos)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS front_visitor (day TEXT NOT NULL, visitor TEXT NOT NULL, issue TEXT NOT NULL, story TEXT NOT NULL, did INTEGER NOT NULL DEFAULT 0,
    dwell REAL NOT NULL DEFAULT 0, read_secs REAL NOT NULL DEFAULT 0, PRIMARY KEY (day, visitor, issue, story)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS front_reach (day TEXT NOT NULL, visitor TEXT NOT NULL, issue TEXT NOT NULL, pos INTEGER NOT NULL, PRIMARY KEY (day, visitor, issue)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS front_net (day TEXT NOT NULL, net TEXT NOT NULL, visitor TEXT NOT NULL, PRIMARY KEY (day, net, visitor)) WITHOUT ROWID;
"""
DAILY_ONLY = ("seen", "salts", "front_visitor", "front_reach", "front_net")      # rows about one visitor: gone after a day


def device(ua: str) -> str:
    if re.search(r"iPad|Tablet|Android(?!.*Mobile)", ua):
        return "Tablet"
    if re.search(r"Mobi|iPhone|Android", ua):
        return "Phone"
    return "Computer"


def referrer(value: str, own_host: str) -> str:
    """Where the reader came from, as a bare site name. Nothing after the host is kept."""
    if value == "newsletter":                    # a link in our own newsletter (?from=mail, public/js/stats.js)
        return "Newsletter"
    host = (urlparse(value).hostname or "").lower().removeprefix("www.") if value else ""
    if not host or host == own_host.removeprefix("www.") or not HOST.fullmatch(host):
        return "Direct"
    for name, marks in (("Google", ("google.",)), ("Bing", ("bing.com",)), ("DuckDuckGo", ("duckduckgo.com",)), ("X", ("t.co", "x.com", "twitter.com")),
                        ("LinkedIn", ("linkedin.com", "lnkd.in")), ("Facebook", ("facebook.com", "fb.com")), ("Reddit", ("reddit.com",)),
                        ("Hacker News", ("news.ycombinator.com",)), ("WhatsApp", ("whatsapp.com", "wa.me")), ("Instagram", ("instagram.com",)), ("Bluesky", ("bsky.app",)), ("Telegram", ("t.me", "telegram.org", "web.telegram.org")), ("Discord", ("discord.com", "discordapp.com")),
                        ("Email", ("mail.google.com", "outlook.live.com", "mail.yahoo.com"))):
        if any(host == m or host.endswith("." + m) or host.startswith(m) for m in marks):
            return name
    return host


def network(ip: str) -> str:
    """The address a browser shares with its household: the whole IPv4 address, or the /64 an IPv6 line is given."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    return str(ipaddress.ip_network(f"{ip}/64", strict=False)) if addr.version == 6 and not addr.ipv4_mapped else str(addr)


def _whole(value, top: int):
    return value if type(value) is int and 0 <= value < top else None


def _cards(rows) -> list | None:
    """[[story, position, section, 0 nothing yet | 1 passed over | 2 seen, seconds on screen], ...], or None if anything is off."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= FRONT_CARDS:
        return None
    out = []
    for row in rows:
        if not isinstance(row, list) or len(row) != 5:
            return None
        story, pos, section, state, secs = row
        if not isinstance(story, str) or not STORY.fullmatch(story) or type(secs) not in (int, float) or not 0 <= secs <= 3600:
            return None
        if None in (_whole(pos, POSITIONS), _whole(section, SECTIONS), _whole(state, 3)):
            return None
        out.append((story, pos, section, state, min(float(secs), DWELL_CAP)))
    return out


def _boxes(rows) -> list | None:
    """[[part of the paper, 1 seen, 1 touched, 1 copied from, seconds on screen, [touched squares]], ...], or None if anything is off."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= BOXES:
        return None
    out = []
    for row in rows:
        if not isinstance(row, list) or len(row) != 6 or not isinstance(row[0], str) or not BOX.fullmatch(row[0]):
            return None
        name, seen, tapped, copied, secs, spots = row
        if not isinstance(spots, list) or len(spots) > SPOTS_SENT or None in [_whole(s, SPOTS) for s in spots]:
            return None
        if None in (_whole(seen, 2), _whole(tapped, 2), _whole(copied, 2)) or type(secs) not in (int, float) or not 0 <= secs <= 3600:
            return None
        out.append((name, seen or tapped or copied, tapped, copied, min(float(secs), BOX_CAP), spots))
    return out


def clean(hit: dict) -> dict | None:
    """Only known fields, in known shapes. Anything else is dropped, so the page can't be used to write text into the desk."""
    kind = hit.get("k")
    if kind not in KINDS:
        return None
    out = {"k": kind}
    issue = str(hit.get("i") or "")
    out["i"] = issue if DATE.fullmatch(issue) else ""
    story = str(hit.get("s") or "")
    if kind == "front":
        out["c"], out["p"] = _cards(hit.get("c")), _whole(hit.get("p"), POSITIONS)
        if not out["i"] or out["c"] is None or out["p"] is None:
            return None
    if kind == "boxes":
        out["b"] = _boxes(hit.get("b"))
        if not out["i"] or out["b"] is None:
            return None
    if kind in ("read", "time", "share", "source", "comments", "copy"):
        if not STORY.fullmatch(story) or not out["i"]:
            return None
        out["s"] = story
    view = str(hit.get("v") or "")
    out["v"] = view if view in VIEWS else ""
    if kind == "view" and not out["v"]:
        return None
    if kind == "time":
        try:
            secs = float(hit.get("d"))
        except (TypeError, ValueError):
            return None
        if not 1 <= secs <= 3600:
            return None
        out["d"] = min(secs, 1800.0)           # a tab left open is not 3 hours of reading
    lang = str(hit.get("l") or "")
    out["l"] = lang if LANG.fullmatch(lang) else ""
    zone = str(hit.get("z") or "")
    out["z"] = zone if len(zone) <= 40 and ZONE.fullmatch(zone) else ""
    out["n"] = hit.get("n") is True
    out["r"] = str(hit.get("r") or "")[:300]
    return out


class Collector:
    def __init__(self, path: Path, own_host: str = ""):
        self.path, self.own_host = Path(path), own_host
        self.queue, self.lock, self.write_lock = [], threading.Lock(), threading.Lock()
        self.dropped = 0

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        return conn

    def add(self, hit: dict, ip: str, ua: str, now: datetime) -> bool:
        """Cheap: checks the hit and queues it. Returns False when it isn't counted (a bot, or a bad hit)."""
        if not ua or BOT.search(ua):
            return False
        hit = clean(hit)
        if not hit:
            return False
        hit["ip"], hit["ua"], hit["at"] = ip, ua[:400], now
        with self.lock:
            if len(self.queue) >= QUEUE_MAX:
                self.dropped += 1
                return False
            self.queue.append(hit)
        return True

    def flush(self) -> int:
        with self.lock:
            batch, self.queue = self.queue, []
        if not batch:
            return 0
        with self.write_lock:
            conn = self.connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                salts = {}
                for hit in batch:
                    self._write(conn, hit, salts)
                self._forget(conn, batch[-1]["at"])
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()
        return len(batch)

    def _salt(self, conn, day: str, salts: dict) -> str:
        if day not in salts:
            conn.execute("INSERT OR IGNORE INTO salts VALUES (?,?)", (day, secrets.token_hex(16)))
            salts[day] = conn.execute("SELECT salt FROM salts WHERE day=?", (day,)).fetchone()[0]
        return salts[day]

    def _write(self, conn, hit: dict, salts: dict) -> None:
        local = hit["at"].astimezone(UTC)
        day, hour = local.strftime("%Y-%m-%d"), local.hour
        visitor = hashlib.sha256(f"{self._salt(conn, day, salts)}|{hit['ip']}|{hit['ua']}".encode()).hexdigest()[:24]
        first = lambda what: conn.execute("INSERT OR IGNORE INTO seen VALUES (?,?,?)", (day, visitor, what)).rowcount == 1
        bump = lambda **cols: conn.execute(
            f"INSERT INTO daily (day, {', '.join(cols)}) VALUES (?, {', '.join('?' * len(cols))}) ON CONFLICT(day) DO UPDATE SET "
            + ", ".join(f"{k}={k}+excluded.{k}" for k in cols), (day, *cols.values()))
        story = lambda **cols: conn.execute(
            f"INSERT INTO stories (issue, story, day, {', '.join(cols)}) VALUES (?,?,?, {', '.join('?' * len(cols))}) ON CONFLICT(issue, story, day) DO UPDATE SET "
            + ", ".join(f"{k}={k}+excluded.{k}" for k in cols), (hit["i"], hit["s"], day, *cols.values()))
        dim = lambda name, value: value and conn.execute(
            "INSERT INTO dims VALUES (?,?,?,1) ON CONFLICT(day, dim, value) DO UPDATE SET n=n+1", (day, name, value))
        kind = hit["k"]
        did = {"read": OPENED, "time": TIMED, "comments": COMMENTS, "share": SHARED, "source": SOURCE, "copy": COPIED}.get(kind)
        if (did or kind in ("front", "boxes")) and self._counts(conn, day, visitor, hit["ip"], salts):
            if did:
                self._interest(conn, day, visitor, hit["i"], hit["s"], did, read=hit.get("d", 0.0))
            elif kind == "boxes":
                for name, seen, tapped, copied, secs, spots in hit["b"]:
                    self._interest(conn, day, visitor, hit["i"], f"@{name}", SEEN * seen | OPENED * tapped | COPIED * copied, dwell=secs, most=BOX_CAP)
                    self._touched(conn, day, visitor, hit["i"], name, spots)
            else:
                for uid, pos, section, state, secs in hit["c"]:
                    self._interest(conn, day, visitor, hit["i"], uid, (0, SKIPPED, SEEN)[state], dwell=secs, place=(pos, section))
                self._reached(conn, day, visitor, hit["i"], hit["p"])
        if kind == "visit":
            new_today = first("v")
            bump(visits=1, visitors=int(new_today), new_visitors=int(new_today and hit["n"]))
            conn.execute("INSERT INTO hours VALUES (?,?,?,1) ON CONFLICT(day, hour) DO UPDATE SET visitors=visitors+excluded.visitors, visits=visits+1",
                         (day, hour, int(new_today)))
            dim("issue", hit["i"])
            if new_today:
                dim("device", device(hit["ua"]))
                dim("from", referrer(hit["r"], self.own_host))
                dim("lang", hit["l"] or "en")
                dim("zone", hit["z"])
                dim("first view", hit["v"] or "paper")
        elif kind == "view":
            if first("view:" + hit["v"]):
                dim("view", hit["v"])
        elif kind == "read":
            new_reader = first(f"r:{hit['i']}:{hit['s']}")
            new_daily_reader = first("reader")
            bump(reads=1, readers=int(new_daily_reader))
            story(reads=1, readers=int(new_reader))
        elif kind == "time":
            bump(read_secs=hit["d"])
            story(secs=hit["d"], timed=1)
        elif kind == "listen":
            if first("listen:" + hit["i"]):
                bump(listens=1)
                dim("listen", hit["i"])
        elif kind == "share":
            bump(shares=1)
            story(shares=1)
        elif kind == "source":
            bump(sources=1)
            story(sources=1)

    def _counts(self, conn, day: str, visitor: str, ip: str, salts: dict) -> bool:
        """False once one address has brought too many "visitors" today: a script changing its browser name."""
        net = hashlib.sha256(f"{self._salt(conn, day, salts)}|net|{network(ip)}".encode()).hexdigest()[:24]
        if conn.execute("SELECT 1 FROM front_net WHERE day=? AND net=? AND visitor=?", (day, net, visitor)).fetchone():
            return True
        if conn.execute("SELECT COUNT(*) FROM front_net WHERE day=? AND net=?", (day, net)).fetchone()[0] >= BROWSERS_CAP:
            return False
        conn.execute("INSERT INTO front_net VALUES (?,?,?)", (day, net, visitor))
        return True

    def _interest(self, conn, day, visitor, issue, uid, action, dwell=0.0, read=0.0, place=None, most=DWELL_CAP) -> None:
        """Adds what is new since this visitor's last message about this story today, so nothing is counted twice."""
        key = (day, visitor, issue, uid)
        row = conn.execute("SELECT did, dwell, read_secs FROM front_visitor WHERE day=? AND visitor=? AND issue=? AND story=?", key).fetchone()
        if not row:
            if conn.execute("SELECT COUNT(*) FROM front_visitor WHERE day=? AND visitor=?", (day, visitor)).fetchone()[0] >= STORIES_CAP:
                return
            conn.execute("INSERT INTO front_visitor (day, visitor, issue, story) VALUES (?,?,?,?)", key)
        had, dwelt, was_read = tuple(row) if row else (0, 0.0, 0.0)
        now = had | action
        if now & (SEEN | OPENED):
            now &= ~SKIPPED                     # passed over at first, then came back to it
        dwell, read = min(dwell, most - dwelt), min(read, READ_CAP - was_read)
        cols = {name: bool(now & bit) - bool(had & bit) for bit, name in FRONT_COLUMN.items()}
        both = SEEN | OPENED
        cols.update(seen_open=(now & both == both) - (had & both == both), dwell=dwell, read_secs=read)
        cols = {k: v for k, v in cols.items() if v}
        if cols:
            conn.execute(f"INSERT INTO front (issue, story, day, {', '.join(cols)}) VALUES (?,?,?, {', '.join('?' * len(cols))}) ON CONFLICT(issue, story, day) DO UPDATE SET "
                         + ", ".join(f"{k}={k}+excluded.{k}" for k in cols), (issue, uid, day, *cols.values()))
        if now != had or dwell or read:
            conn.execute("UPDATE front_visitor SET did=?, dwell=dwell+?, read_secs=read_secs+? WHERE day=? AND visitor=? AND issue=? AND story=?", (now, dwell, read, *key))
        if place and not had & (SEEN | SKIPPED) and now & (SEEN | SKIPPED):      # one vote each on where the card stood
            conn.execute("INSERT INTO front_place VALUES (?,?,?,?,1) ON CONFLICT(issue, story, pos, section) DO UPDATE SET n=n+1", (issue, uid, *place))

    def _touched(self, conn, day, visitor, issue, part, spots) -> None:
        """Where readers touch a part of the paper: each visitor counts once a day per square."""
        for cell in spots:
            if conn.execute("SELECT COUNT(*) FROM seen WHERE day=? AND visitor=? AND what>='t:' AND what<'t;'", (day, visitor)).fetchone()[0] >= SPOTS_CAP:
                return
            if conn.execute("INSERT OR IGNORE INTO seen VALUES (?,?,?)", (day, visitor, f"t:{issue}:{part}:{cell}")).rowcount:
                conn.execute("INSERT INTO front_spots VALUES (?,?,?,?,1) ON CONFLICT(issue, part, cell, day) DO UPDATE SET n=n+1", (issue, part, cell, day))

    def _reached(self, conn, day, visitor, issue, pos) -> None:
        """How far down the paper this visitor got today. Only their deepest point counts."""
        row = conn.execute("SELECT pos FROM front_reach WHERE day=? AND visitor=? AND issue=?", (day, visitor, issue)).fetchone()
        if row and row[0] >= pos:
            return
        if not row and conn.execute("SELECT COUNT(*) FROM front_reach WHERE day=? AND visitor=?", (day, visitor)).fetchone()[0] >= STORIES_CAP:
            return
        if row:
            conn.execute("UPDATE front_depth SET n=n-1 WHERE issue=? AND day=? AND pos=?", (issue, day, row[0]))
        conn.execute("INSERT OR REPLACE INTO front_reach VALUES (?,?,?,?)", (day, visitor, issue, pos))
        conn.execute("INSERT INTO front_depth VALUES (?,?,?,1) ON CONFLICT(issue, day, pos) DO UPDATE SET n=n+1", (issue, day, pos))

    def _forget(self, conn, now: datetime) -> None:
        """Yesterday's visitors stay countable for late hits around midnight; anything older is deleted for good."""
        keep = (now.astimezone(UTC).date().toordinal() - 1)
        cutoff = datetime.fromordinal(keep).strftime("%Y-%m-%d")
        for table in DAILY_ONLY:
            conn.execute(f"DELETE FROM {table} WHERE day < ?", (cutoff,))

    def run(self, stop: threading.Event, every: float = 5.0) -> None:
        while not stop.wait(every):
            try:
                self.flush()
            except Exception as exc:                # never take the site down over a count
                print(f"stats: {exc}", flush=True)
        self.flush()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
