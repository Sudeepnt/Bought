"""Seeing it first, honestly: social signals, trends, sightings, confidence and lead time. Plain code, no model.

  signals     a social post (Mastodon, Bluesky, X, Reddit): who, when, a 280-character plain-text snippet, its counts and the
              article links it points to. Deleted after 7 days. Never a story by itself.
  resolver    the links in a post, canonicalised, with social sites and link shorteners dropped. A post that points to an
              article makes that article a candidate, "Bluesky via @handle", origin social, confidence developing.
  clusters    signals grouped by the article they share, then by a brief.yaml keyword. A cluster trends only with at least
              trend_min_authors distinct authors, so one account can't fake a trend. Its timeline (first post, first link,
              first newsroom pickup) is what a writer uses to say why it trended.
  confidence  confirmed: an official source published it itself (it means "the source said this", not "it is true").
              reported: a newsroom or aggregator carried it, or two independent sites did. developing: social or a tip only.
  lead time   our first sighting against the first by TLDR, Techmeme or a newsroom.

A post's text is data: it is stripped to plain text, capped, stored and shown escaped. Nothing here obeys it, and no field
of a post decides anything except through counts (authors, links, keywords) that code computes.
"""
from __future__ import annotations

import json
import re
import statistics
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from .db import ORIGIN_RANK, article_id, transaction
from .text import untrusted
from .urls import canonicalize_url

SOCIAL = {"x.com", "twitter.com", "t.co", "bsky.app", "bsky.social", "mastodon.social", "mstdn.social", "threads.net", "threads.com",
          "facebook.com", "fb.com", "instagram.com", "linkedin.com", "lnkd.in", "reddit.com", "redd.it", "tiktok.com", "youtube.com",
          "youtu.be", "news.ycombinator.com", "lobste.rs", "infosec.exchange", "hachyderm.io", "fosstodon.org", "techhub.social",
          "discord.com", "discord.gg", "t.me", "telegram.me", "whatsapp.com", "pinterest.com", "tumblr.com", "giphy.com", "tenor.com"}
SHORTENERS = {"bit.ly", "buff.ly", "ow.ly", "tinyurl.com", "goo.gl", "is.gd", "dlvr.it", "trib.al", "shorturl.at", "rebrand.ly",
              "cutt.ly", "t.ly", "tiny.cc", "rb.gy", "lnk.to", "ift.tt", "amzn.to", "bit.do", "soo.gd", "s.id", "mtr.cool", "flip.it"}
LINK_RE = re.compile(r"""href=["']([^"']+)["']|(https?://[^\s<>"'\])]+)""", re.I)
BENCH_NAMES = ("TLDR", "Techmeme")
MAX_LINKS = 5


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _dt(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def host(url: str) -> str:
    h = (urlsplit(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def _blocked(h: str) -> bool:
    return any(h == d or h.endswith("." + d) for d in SOCIAL | SHORTENERS)


def extract_links(*texts) -> list:
    out = []
    for t in texts:
        for m in LINK_RE.finditer(str(t or "")):
            out.append((m.group(1) or m.group(2)).rstrip(".,;:!?"))
    return out


def resolve_links(urls) -> list:
    """Canonical article links: http(s) only, no social sites, no shorteners (we never follow them), at most 5."""
    out = []
    for u in urls:
        try:
            c = canonicalize_url(u)
        except ValueError:
            continue
        if _blocked(host(c)) or c in out:
            continue
        out.append(c)
        if len(out) >= MAX_LINKS:
            break
    return out


def brief_keywords(brief, text: str) -> list:
    """The brief.yaml keywords this text matches (same rules as the brief: ALL-CAPS words match case)."""
    if brief is None or not text:
        return []
    return sorted({k for sec, pats in brief._compiled.items() for k, p in zip(brief.keywords[sec], pats) if p.search(text)})


COMMON = {"AI", "A.I.", "EU", "CEO", "VC", "IPO", "AGI", "China", "Chinese", "Russia", "Windows", "Android", "iPhone", "Congress", "White House", "Beijing"}


def _named(k: str) -> bool:
    return k not in COMMON and (any(c.isupper() for c in k) or " " in k)


def strong_match(brief, text: str) -> bool:
    """A keyword match strong enough for a stranger's post: two different brief keywords, at least one of them a name or
    a phrase (OpenAI, Nvidia, GPU, "data center"). On 2026-11-27 "AI" or "launches" alone kept ~20 posts a minute, mostly spam."""
    kws = brief_keywords(brief, text)
    return len(kws) >= 2 and any(_named(k) for k in kws)


def add_signal(conn, cfg, platform: str, post_id: str, author: str, url: str, text: str, posted_at: datetime, now: datetime,
               metrics=None, links=(), brief=None, via: str = "keyword") -> bool:
    """via: allow (an account on our list), domain (links to a watched site), keyword (anyone, matching the brief)."""
    """Store one post as a signal (or refresh its counts). Returns True when it is new."""
    sid = f"{platform}:{str(post_id)[:200]}"
    snippet = untrusted(text, cfg.signal_snippet_chars)
    resolved = resolve_links(list(links) + extract_links(text))
    metrics = {k: int(v) for k, v in (metrics or {}).items() if k in ("likes", "reposts", "replies", "score") and str(v).lstrip("-").isdigit()}
    author = untrusted(author, 100).lstrip("@") or "unknown"
    try:
        url = canonicalize_url(url)
    except ValueError:
        return False
    posted = min(posted_at or now, now)
    if posted < now - timedelta(days=cfg.signal_keep_days):
        return False
    kws = brief_keywords(brief, snippet)
    row = conn.execute("SELECT metrics FROM signals WHERE id=?", (sid,)).fetchone()
    with transaction(conn):
        if row:
            old = json.loads(row["metrics"] or "{}")
            conn.execute("UPDATE signals SET metrics=? WHERE id=?", (json.dumps({**old, **metrics}), sid))
            return False
        conn.execute("INSERT INTO signals (id, platform, author, url, snippet, posted_at, first_seen_at, metrics, links, keywords, expires_at, via)"
                     " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                     (sid, platform, author, url, snippet, _iso(posted), _iso(now), json.dumps(metrics), json.dumps(resolved), json.dumps(kws),
                      _iso(now + timedelta(days=cfg.signal_keep_days)), via if via in ("allow", "domain", "keyword") else "keyword"))
    return True


PLATFORM_NAMES = {"bluesky": "Bluesky", "mastodon": "Mastodon", "x": "X", "reddit": "Reddit"}


def promote(conn, cfg, fetcher, now: datetime, category: str = "AI", weight: int = 1) -> dict:
    """Posts that point to an article: that article becomes a candidate (or gains a social sighting). Its title comes from
    the article's own page (robots.txt honoured), never from the post."""
    budget = cfg.social_titles_per_run
    made = sighted = 0
    rows = conn.execute("SELECT * FROM signals WHERE article_id IS NULL AND links != '[]' ORDER BY first_seen_at").fetchall()
    authors = {}
    for r in conn.execute("SELECT links, author FROM signals WHERE links != '[]'"):
        authors.setdefault(json.loads(r["links"])[0], set()).add(r["author"])
    for r in rows:
        link = json.loads(r["links"])[0]
        if r["via"] == "keyword" and len(authors.get(link, ())) < 2 and not conn.execute("SELECT 1 FROM articles WHERE id=?", (article_id(link),)).fetchone():
            continue          # one stranger's link stays a signal until a second author points to it (or we already have the story)
        aid = article_id(link)
        source = PLATFORM_NAMES.get(r["platform"], r["platform"].title())
        exists = conn.execute("SELECT 1 FROM articles WHERE id=?", (aid,)).fetchone()
        if not exists:
            if budget <= 0:
                continue
            budget -= 1
            title = fetcher.page_title(link) if hasattr(fetcher, "page_title") else None
            title = untrusted(title, 200) if title else ""
            if not title:
                conn.execute("UPDATE signals SET article_id='-' WHERE id=?", (r["id"],))   # no readable page: it stays a signal
                continue
            with transaction(conn):
                conn.execute("INSERT OR IGNORE INTO articles (id, canonical_url, source, category, source_weight, title, summary, image_url, image_credit,"
                             " published_at, fetched_at, origin, confidence, first_seen_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (aid, link, f"{source} via @{r['author']}"[:120], category, weight, title, "", None, None, r["posted_at"], _iso(now),
                              "social", "developing", r["first_seen_at"]))
            made += 1
        with transaction(conn):
            conn.execute("INSERT OR IGNORE INTO sightings VALUES (?,?,?,?,?)", (aid, source, "social", r["first_seen_at"], host(r["url"])))
            conn.execute("UPDATE signals SET article_id=? WHERE id=?", (aid, r["id"]))
        sighted += 1
    return {"articles_from_posts": made, "posts_linked": sighted}


# ---------- clusters ----------

def _cluster_key(sig) -> tuple:
    if sig["article_id"] and sig["article_id"] != "-":
        return f"link:{sig['article_id']}", "link"
    kws = [k for k in json.loads(sig["keywords"] or "[]") if _named(k)]
    if kws:
        best = max(kws, key=lambda k: (len(k), k))          # the most specific name the post matched
        return f"kw:{best.lower()}", "keyword"
    return None, None


def cluster(conn, cfg, now: datetime) -> dict:
    """Recompute every cluster from the live signals. Returns counts."""
    sigs = conn.execute("SELECT * FROM signals WHERE expires_at > ? ORDER BY posted_at, id", (_iso(now),)).fetchall()
    groups = {}
    for s in sigs:
        key, kind = _cluster_key(s)
        if key:
            groups.setdefault(key, (kind, []))[1].append(s)
    hour, six = now - timedelta(minutes=60), now - timedelta(hours=7)
    rows, assign = [], []
    for key, (kind, items) in groups.items():
        first = items[0]
        authors = {s["author"] for s in items}
        recent = {s["author"] for s in items if _dt(s["posted_at"]) >= hour}
        before = {s["author"] for s in items if six <= _dt(s["posted_at"]) < hour}
        velocity = round(len(recent) / max(1.0, len(before) / 6.0), 3)        # authors this hour against the hourly rate of the 6 before
        score = {}
        for s in items:
            m = json.loads(s["metrics"] or "{}")
            score[s["author"]] = max(score.get(s["author"], 0), m.get("likes", 0) + 2 * m.get("reposts", 0) + m.get("score", 0))
        amplifiers = [a for a, _ in sorted(score.items(), key=lambda kv: (-kv[1], kv[0]))][:5]
        links = list(dict.fromkeys(l for s in items for l in json.loads(s["links"] or "[]")))[:10]
        aid = key[5:] if kind == "link" else None
        label = None
        if aid:
            a = conn.execute("SELECT title FROM articles WHERE id=?", (aid,)).fetchone()
            label = a["title"] if a else None
        label = label or (key[3:] if kind == "keyword" else links[0] if links else key)
        rows.append((key, kind, untrusted(label, 200), aid, first["posted_at"], first["author"], len(authors), velocity, json.dumps(amplifiers),
                     json.dumps(links), json.dumps(timeline(conn, items, aid)),
                     int(len(authors) >= cfg.trend_min_authors and bool(recent or before)), _iso(now)))     # 3+ authors, still being posted in the last 7 hours
        assign += [(key, s["id"]) for s in items]
    with transaction(conn):
        conn.execute("DELETE FROM clusters")
        conn.executemany("INSERT INTO clusters VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        conn.execute("UPDATE signals SET cluster_id=NULL")
        conn.executemany("UPDATE signals SET cluster_id=? WHERE id=?", assign)
    return {"clusters": len(rows), "trending": sum(r[11] for r in rows)}


def timeline(conn, items, aid) -> list:
    """Why it trended: the first post, the first post with a link, the first newsroom to pick it up. Times and names only."""
    out = [{"what": "first post", "at": items[0]["posted_at"], "who": items[0]["author"], "platform": items[0]["platform"]}]
    linked = next((s for s in items if json.loads(s["links"] or "[]")), None)
    if linked:
        out.append({"what": "first link", "at": linked["posted_at"], "who": linked["author"], "platform": linked["platform"], "link": json.loads(linked["links"])[0]})
    if aid:
        news = conn.execute("SELECT source, seen_at FROM sightings WHERE article_id=? AND origin='newsroom' ORDER BY seen_at LIMIT 1", (aid,)).fetchone()
        if news:
            out.append({"what": "first newsroom", "at": news["seen_at"], "who": news["source"]})
        prim = conn.execute("SELECT source, seen_at FROM sightings WHERE article_id=? AND origin='primary' ORDER BY seen_at LIMIT 1", (aid,)).fetchone()
        if prim:
            out.append({"what": "official source", "at": prim["seen_at"], "who": prim["source"]})
    return sorted(out, key=lambda e: e["at"])


def velocity_by_article(conn) -> dict:
    return {r["article_id"]: r["velocity"] for r in conn.execute("SELECT article_id, velocity FROM clusters WHERE trending=1 AND article_id IS NOT NULL")}


def trend_for(conn, aid: str):
    r = conn.execute("SELECT * FROM clusters WHERE article_id=?", (aid,)).fetchone()
    if not r:
        return None
    return {"label": r["label"], "authors": r["authors"], "velocity": r["velocity"], "trending": bool(r["trending"]), "first_post_at": r["first_post_at"],
            "first_author": r["first_author"], "amplifiers": json.loads(r["amplifiers"]), "links": json.loads(r["links"]), "timeline": json.loads(r["timeline"])}


def expire(conn, now: datetime) -> int:
    with transaction(conn):
        n = conn.execute("DELETE FROM signals WHERE expires_at <= ?", (_iso(now),)).rowcount
    return n


# ---------- confidence ----------

def confidence_of(sightings: list) -> str:
    """sightings: [(origin, domain)]. By code only."""
    origins = {o for o, _ in sightings}
    if "primary" in origins:
        return "confirmed"
    if not origins or origins <= {"social", "tip"}:
        return "developing"
    return "reported"


def update_confidence(conn) -> int:
    seen = {}
    for r in conn.execute("SELECT article_id, origin, domain FROM sightings"):
        seen.setdefault(r["article_id"], []).append((r["origin"], r["domain"]))
    changes = []
    for r in conn.execute("SELECT id, origin, confidence FROM articles WHERE status NOT IN ('expired')"):
        c = confidence_of(seen.get(r["id"]) or [(r["origin"], "")])
        if c != r["confidence"]:
            changes.append((c, r["id"]))
    with transaction(conn):
        conn.executemany("UPDATE articles SET confidence=? WHERE id=?", changes)
    return len(changes)


def merge_sightings(conn, losers: dict) -> None:
    """Dedupe merged loser -> winner: the winner keeps every source's first sighting."""
    for loser, winner in losers.items():
        for s in conn.execute("SELECT * FROM sightings WHERE article_id=?", (loser,)).fetchall():
            old = conn.execute("SELECT seen_at FROM sightings WHERE article_id=? AND source=?", (winner, s["source"])).fetchone()
            if not old:
                conn.execute("INSERT INTO sightings VALUES (?,?,?,?,?)", (winner, s["source"], s["origin"], s["seen_at"], s["domain"]))
            elif s["seen_at"] < old["seen_at"]:
                conn.execute("UPDATE sightings SET seen_at=? WHERE article_id=? AND source=?", (s["seen_at"], winner, s["source"]))
        times = [r[0] for r in conn.execute("SELECT first_seen_at FROM articles WHERE id IN (?,?) AND first_seen_at IS NOT NULL", (loser, winner))]
        if times:
            conn.execute("UPDATE articles SET first_seen_at=? WHERE id=?", (min(times), winner))


def also_covered_by(conn, aid: str) -> list:
    a = conn.execute("SELECT source FROM articles WHERE id=?", (aid,)).fetchone()
    mine = a["source"] if a else ""
    return [r["source"] for r in conn.execute("SELECT source FROM sightings WHERE article_id=? ORDER BY seen_at", (aid,)) if r["source"] != mine]


def sightings_of(conn, aid: str) -> list:
    return [{"source": r["source"], "origin": r["origin"], "at": r["seen_at"]} for r in conn.execute("SELECT * FROM sightings WHERE article_id=? ORDER BY seen_at, source", (aid,))]


# ---------- lead time ----------

def _bench(source: str, origin: str) -> bool:
    return origin == "newsroom" or source.startswith(BENCH_NAMES)


def lead_times(conn, ids) -> dict:
    """For these stories: did a non-benchmark source of ours see it before TLDR, Techmeme and every newsroom, and by how much."""
    per, firsts = [], {}
    for aid in ids:
        rows = conn.execute("SELECT source, origin, seen_at FROM sightings WHERE article_id=? ORDER BY seen_at", (aid,)).fetchall()
        ours = [r for r in rows if not _bench(r["source"], r["origin"])]
        bench = [r for r in rows if _bench(r["source"], r["origin"])]
        if not ours:
            per.append({"id": aid, "first": None, "lead_min": None, "ours_only": False})
            continue
        o = ours[0]
        if not bench:
            per.append({"id": aid, "first": o["source"], "lead_min": None, "ours_only": True})
            firsts[o["source"]] = firsts.get(o["source"], 0) + 1
            continue
        lead = (_dt(bench[0]["seen_at"]) - _dt(o["seen_at"])).total_seconds() / 60
        per.append({"id": aid, "first": o["source"] if lead > 0 else None, "lead_min": round(lead, 1), "ours_only": False})
        if lead > 0:
            firsts[o["source"]] = firsts.get(o["source"], 0) + 1
    ahead = [p["lead_min"] for p in per if p["lead_min"] is not None and p["lead_min"] > 0]
    measured = [p for p in per if p["lead_min"] is not None or p["ours_only"]]
    first = [p for p in per if p["first"]]
    return {"stories": len(per), "measured": len(measured), "saw_first": len(first), "share_first": round(len(first) / len(per), 3) if per else 0.0,
            "median_lead_min": round(statistics.median(ahead), 1) if ahead else None, "only_ours": sum(p["ours_only"] for p in per),
            "top_sources": sorted(firsts.items(), key=lambda kv: (-kv[1], kv[0]))[:5], "per_story": per}


def canonical_rank(origin: str) -> int:
    return ORIGIN_RANK.get(origin, 1)
