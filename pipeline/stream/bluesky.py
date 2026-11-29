"""Bluesky, always on: listen to a public Jetstream and keep only the few posts that matter, as signals.

  python -m pipeline stream bluesky            (deploy/bought-bluesky.service runs it on the VPS, at nice 19)

Terms, read 2026-11-27: Jetstream's docs (github.com/bluesky-social/jetstream, bsky.network/docs/jetstream) say "The public
instances are enough for most consumers" and "No authentication is required for the live tail"; delivery is at-least-once
and the cursor is inclusive. Bluesky's terms say deleted accounts are announced to other services. The developer guidelines
page did not load for review. So: we keep a post only when (a) its author is on our allow-list of public accounts, or (b)
its text matches a brief.yaml keyword AND it carries an outside link, or (c) it links to a watched domain; everything else is
dropped at once, mostly before it is even parsed. We honour deletes. We keep a 280-character plain-text snippet for 7 days,
never a picture, and store an unlisted author only by its did (no handle lookups, no profiles).

Jetstream events are not signed: a post's claims are never trusted. Only its links are used, resolved by signals.py.
Cursor: saved every few seconds; after a drop we reconnect from 5 seconds before it. Errors back off up to 5 minutes.
"""
from __future__ import annotations

import json
import logging
import random
import resource
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

from .. import signals, watchlists
from ..db import transaction
from .ws import WebSocket, WSClosed

log = logging.getLogger(__name__)
V1 = "wss://jetstream2.us-east.bsky.network/subscribe"
STATE = "CREATE TABLE IF NOT EXISTS stream_state (name TEXT PRIMARY KEY, cursor INTEGER, heartbeat_at TEXT, stats TEXT)"
TRACK_HOURS = 6


def _did_of(raw: bytes) -> str:
    i = raw.find(b'"did":"')
    if i < 0:
        return ""
    j = raw.find(b'"', i + 7)
    return raw[i + 7:j].decode("ascii", "ignore") if 0 < j - i < 300 else ""


def normalise(ev: dict):
    """Jetstream v1 ({did, time_us, kind, commit}) or v2 ({$type: message, payload}) -> (did, cursor, collection, operation, rkey, record)."""
    if isinstance(ev.get("payload"), dict):
        p = ev["payload"]
        return p.get("did"), p.get("seq"), p.get("collection"), p.get("operation"), p.get("rkey"), p.get("record")
    c = ev.get("commit") if isinstance(ev.get("commit"), dict) else {}
    return ev.get("did"), ev.get("time_us"), c.get("collection"), c.get("operation"), c.get("rkey"), c.get("record")


def post_links(record: dict) -> list:
    """Outside links a post carries: its link card and its link facets. Nothing else (quoted posts, images) counts."""
    out = []
    emb = record.get("embed") if isinstance(record.get("embed"), dict) else {}
    for e in (emb, emb.get("media") if isinstance(emb.get("media"), dict) else {}):
        ext = e.get("external") if isinstance(e.get("external"), dict) else None
        if ext and isinstance(ext.get("uri"), str):
            out.append(ext["uri"])
    for f in record.get("facets") or []:
        for feat in (f.get("features") or []) if isinstance(f, dict) else []:
            if isinstance(feat, dict) and str(feat.get("$type", "")).endswith("#link") and isinstance(feat.get("uri"), str):
                out.append(feat["uri"])
    return out[:10]


class Listener:
    def __init__(self, conn, cfg, brief, watch: dict, url: str = V1, ws_factory=WebSocket, clock=None, sleep=time.sleep, count_likes=False):
        self.conn, self.cfg, self.brief, self.url = conn, cfg, brief, url
        self.ws_factory, self.sleep = ws_factory, sleep
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.count_likes = count_likes
        self.allow = {a["did"]: a.get("handle") or a["did"] for a in watch["accounts"] if a.get("did")}
        self.domains = set(watch["domains"])
        conn.execute(STATE)
        row = conn.execute("SELECT cursor FROM stream_state WHERE name='bluesky'").fetchone()
        self.cursor = row["cursor"] if row else None
        self.held = {r[0] for r in conn.execute("SELECT id FROM signals WHERE platform='bluesky'")}
        self.held_dids = {h.split(":", 1)[1].rsplit("/", 1)[0] for h in self.held}
        self.tracked = {}                                   # at:// uri of a kept post -> {"likes", "reposts", "at"}
        self.stats = {"received": 0, "parsed": 0, "kept": 0, "deleted": 0, "dropped": 0, "bytes": 0, "reconnects": 0, "errors": 0}
        self.started = time.monotonic()
        self.cpu0 = resource.getrusage(resource.RUSAGE_SELF)

    # ---------- one event ----------
    def handle(self, raw: bytes) -> bool:
        """True when the event was kept (a new signal) or changed one we hold."""
        self.stats["received"] += 1
        self.stats["bytes"] += len(raw)
        if len(raw) > 200_000:
            self.stats["dropped"] += 1
            return False
        if b"app.bsky.feed.like" in raw[:400] or b"app.bsky.feed.repost" in raw[:400]:
            return self._count(raw)
        did = _did_of(raw)
        listed = did in self.allow
        is_delete = b'"operation":"delete"' in raw
        if is_delete:
            if did not in self.held_dids:                   # a delete of a post we never kept
                self.stats["dropped"] += 1
                return False
        elif not listed and b'"uri":"http' not in raw:      # no outside link and not an account we follow: gone, unparsed
            self.stats["dropped"] += 1
            return False
        try:
            ev = json.loads(raw)
        except ValueError:
            self.stats["dropped"] += 1
            return False
        if not isinstance(ev, dict):
            self.stats["dropped"] += 1
            return False
        self.stats["parsed"] += 1
        did, cursor, coll, op, rkey, record = normalise(ev)
        if isinstance(cursor, int):
            self.cursor = cursor
        if coll != "app.bsky.feed.post" or not isinstance(did, str) or not isinstance(rkey, str) or len(rkey) > 64:
            self.stats["dropped"] += 1
            return False
        sid = f"bluesky:{did}/{rkey}"
        if op == "delete":
            if sid in self.held:
                with transaction(self.conn):
                    self.conn.execute("DELETE FROM signals WHERE id=?", (sid,))
                self.held.discard(sid)
                self.stats["deleted"] += 1
                return True
            return False
        if op != "create" or not isinstance(record, dict):
            self.stats["dropped"] += 1
            return False
        text = record.get("text") if isinstance(record.get("text"), str) else ""
        links = post_links(record)
        resolved = signals.resolve_links(links)
        watched = any(signals.host(u) in self.domains for u in resolved)      # the exact site: apple.com, not apps.apple.com
        keyword = bool(resolved) and signals.strong_match(self.brief, text[:3000])
        if not (listed or watched or keyword):
            self.stats["dropped"] += 1
            return False
        try:
            posted = datetime.fromisoformat(str(record.get("createdAt", "")).replace("Z", "+00:00")[:32])
            posted = posted if posted.tzinfo else posted.replace(tzinfo=timezone.utc)
        except ValueError:
            posted = self.clock()
        author = self.allow.get(did, did)
        new = signals.add_signal(self.conn, self.cfg, "bluesky", f"{did}/{rkey}", author, f"https://bsky.app/profile/{did}/post/{rkey}",
                                 text, posted, self.clock(), links=resolved, brief=self.brief,
                                 via="allow" if listed else "domain" if watched else "keyword")
        if new:
            self.held.add(sid)
            self.held_dids.add(did)
            self.stats["kept"] += 1
            if self.count_likes:
                self.tracked[f"at://{did}/app.bsky.feed.post/{rkey}"] = {"likes": 0, "reposts": 0, "at": time.monotonic(), "id": sid}
        return new

    def _count(self, raw: bytes) -> bool:
        """A like or repost of a post we keep: counted in memory (6 hours), so velocity needs no API call. Others: dropped unparsed."""
        i = raw.find(b'"uri":"at://')
        if i < 0 or not self.tracked:
            self.stats["dropped"] += 1
            return False
        j = raw.find(b'"', i + 7)
        t = self.tracked.get(raw[i + 7:j].decode("ascii", "ignore"))
        if not t:
            self.stats["dropped"] += 1
            return False
        t["reposts" if b"app.bsky.feed.repost" in raw[:400] else "likes"] += 1
        return True

    # ---------- the loop ----------
    def address(self) -> str:
        q = [("wantedCollections", "app.bsky.feed.post")]
        if self.count_likes:
            q += [("wantedCollections", "app.bsky.feed.like"), ("wantedCollections", "app.bsky.feed.repost")]
        if self.cursor:
            q.append(("cursor", str(max(0, int(self.cursor) - 5_000_000))))     # 5 s of overlap: at-least-once, our ids dedupe
        return f"{self.url}?{urlencode(q)}"

    def save(self) -> None:
        now = self.clock().strftime("%Y-%m-%dT%H:%M:%SZ")
        if self.tracked:
            cutoff = time.monotonic() - TRACK_HOURS * 3600
            for uri, t in list(self.tracked.items()):
                if t["likes"] or t["reposts"]:
                    row = self.conn.execute("SELECT metrics FROM signals WHERE id=?", (t["id"],)).fetchone()
                    if row:
                        m = {**json.loads(row["metrics"] or "{}"), "likes": t["likes"], "reposts": t["reposts"]}
                        self.conn.execute("UPDATE signals SET metrics=? WHERE id=?", (json.dumps(m), t["id"]))
                if t["at"] < cutoff:
                    del self.tracked[uri]
        self.conn.execute("INSERT OR REPLACE INTO stream_state VALUES ('bluesky', ?, ?, ?)", (self.cursor, now, json.dumps(self.usage())))

    def usage(self) -> dict:
        r = resource.getrusage(resource.RUSAGE_SELF)
        wall = max(1e-6, time.monotonic() - self.started)
        cpu = (r.ru_utime - self.cpu0.ru_utime) + (r.ru_stime - self.cpu0.ru_stime)
        rss = r.ru_maxrss / (1024 * 1024 if r.ru_maxrss > 10_000_000 else 1024)     # macOS reports bytes, Linux kilobytes
        return {**self.stats, "seconds": round(wall), "cpu_percent": round(100 * cpu / wall, 2), "max_rss_mb": round(rss, 1), "tracked": len(self.tracked)}

    def run(self, seconds=None, enabled=lambda: True) -> dict:
        """Until `seconds` pass (None: for ever). Reconnects with the cursor after any drop."""
        end = None if seconds is None else time.monotonic() + seconds
        backoff, last_save = 1.0, 0.0
        while end is None or time.monotonic() < end:
            if not enabled():
                self.sleep(60)
                continue
            try:
                ws = self.ws_factory(self.address())
            except (OSError, ConnectionError, ValueError) as e:
                self.stats["errors"] += 1
                log.warning("jetstream connect failed: %s", str(e)[:200])
                self.sleep(backoff + random.random())
                backoff = min(300.0, backoff * 2)
                continue
            backoff = 1.0
            try:
                while end is None or time.monotonic() < end:
                    self.handle(ws.recv())
                    if time.monotonic() - last_save > 5:
                        self.save()
                        last_save = time.monotonic()
            except (WSClosed, OSError) as e:
                self.stats["reconnects"] += 1
                log.info("jetstream dropped (%s); reconnecting from cursor %s", str(e)[:100], self.cursor)
            finally:
                ws.close()
                self.save()
        return self.usage()


def main(args) -> int:
    from .. import desk as dk, db, sourcelist
    from ..config import load_config
    from ..funnel.brief import load_brief
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config(getattr(args, "config", None))
    desk = dk.connect()
    watch = watchlists.load("accounts", desk)["bluesky"]
    watch["accounts"] = [a for a in watch["accounts"] if a.get("did")] + _resolve([a for a in watch["accounts"] if not a.get("did")], cfg.user_agent)
    src = next((s for s in sourcelist.effective(desk) if s.type == "bluesky"), None)
    enabled = lambda: bool(next((s.enabled for s in sourcelist.effective(dk.connect()) if s.type == "bluesky"), False))
    conn = db.connect(dk.data_dir() / "news.db")
    lis = Listener(conn, cfg, load_brief(), watch, url=(src.url if src else V1), count_likes=getattr(args, "count_likes", False))
    usage = lis.run(seconds=getattr(args, "seconds", None), enabled=enabled)
    print(json.dumps(usage))
    return 0


def _resolve(accounts, ua) -> list:
    """Handles the owner added without a did: one public lookup each at start (com.atproto.identity.resolveHandle)."""
    import httpx
    out = []
    with httpx.Client(timeout=10, headers={"User-Agent": ua}) as c:
        for a in accounts:
            try:
                r = c.get("https://public.api.bsky.app/xrpc/com.atproto.identity.resolveHandle", params={"handle": a["handle"]})
                did = r.json().get("did") if r.status_code == 200 else None
            except (httpx.HTTPError, ValueError):
                did = None
            if did and watchlists.DID.match(did):
                out.append({"handle": a["handle"], "did": did})
            else:
                log.warning("could not resolve Bluesky handle %s", a["handle"])
    return out
