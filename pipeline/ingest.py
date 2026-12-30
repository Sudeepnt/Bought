"""Fetch sources, parse items, store new articles. Re-running never duplicates rows."""
from __future__ import annotations

import dataclasses
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from calendar import timegm
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from http.cookiejar import DefaultCookiePolicy
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import feedparser
import httpx

from .db import article_id, transaction
from .text import clean_title, short_summary, untrusted
from .urls import canonicalize_url

log = logging.getLogger(__name__)
MAX_PAGE_BYTES = 512 * 1024
IMG_RE = re.compile(r"""<img[^>]+src=["']([^"']+)["']""", re.I)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return parsed.astimezone(timezone.utc)


@dataclass
class Item:
    title: str
    link: str
    published: Optional[datetime]
    summary: str
    image_url: Optional[str] = None
    image_credit: Optional[str] = None
    author: str = ""                       # social posts only
    post_id: str = ""
    metrics: dict = field(default_factory=dict)
    links: list = field(default_factory=list)   # links found in the item's own HTML (a post's links)
    transcript: Optional[dict] = None      # a podcast publisher's <podcast:transcript>: {url, type, language}
    text: str = ""                         # a post's full plain text (social only; cut to a snippet before it is stored)


@dataclass
class FetchResult:
    content: Optional[bytes] = None
    etag: Optional[str] = None
    last_modified: Optional[str] = None
    not_modified: bool = False


# ---------- parsing ----------

def _http_url(value) -> Optional[str]:
    value = (value or "").strip()
    return value if value.startswith(("http://", "https://")) else None


def _entry_image(entry) -> tuple:
    """(image_url, credit) from media:content, media:thumbnail, enclosures, or inline <img>."""
    best, best_w = None, -1
    for m in entry.get("media_content", []) or []:
        url = _http_url(m.get("url"))
        if url and (m.get("medium") == "image" or str(m.get("type", "")).startswith("image/")
                    or not m.get("type") and not m.get("medium")):
            w = int(m.get("width") or 0) if str(m.get("width") or "0").isdigit() else 0
            if w > best_w:
                best, best_w = url, w
    if not best:
        for m in entry.get("media_thumbnail", []) or []:
            if _http_url(m.get("url")):
                best = m["url"].strip()
                break
    if not best:
        for link in entry.get("links", []) or []:
            if link.get("rel") == "enclosure" and str(link.get("type", "")).startswith("image/"):
                best = _http_url(link.get("href"))
                if best:
                    break
    if not best:
        blob = " ".join(
            [entry.get("summary", "") or ""] + [c.get("value", "") for c in entry.get("content", []) or []]
        )
        m = IMG_RE.search(blob)
        best = _http_url(m.group(1)) if m else None
    credit = None
    for c in entry.get("media_credit", []) or []:
        if isinstance(c, dict) and c.get("content"):
            credit = c["content"].strip()
            break
    return best, credit


PODCAST_NS = "https://podcastindex.org/namespace/1.0"
INCIDENT = re.compile(r"\b(outage|major|widespread|unavailable|down|disruption|all regions|multiple regions|global|partial outage|full outage|not loading|cannot access)\b", re.I)
NOT_INCIDENT = re.compile(r"\b(scheduled maintenance|maintenance window|planned maintenance)\b", re.I)
MAX_FEED_BYTES = 32 * 1024 * 1024                # big podcast feeds (a16z: 1,000 episodes) pass 8 MB


def _transcripts(content: bytes) -> dict:
    """{item link or guid: {url, type, language}} from <podcast:transcript>, the publisher's own transcript (podcastindex namespace)."""
    if PODCAST_NS.encode() not in content or b"transcript" not in content:
        return {}
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return {}
    out = {}
    for item in root.iter("item"):
        tags = item.findall(f"{{{PODCAST_NS}}}transcript")
        if not tags:
            continue
        best = sorted(tags, key=lambda t: (t.get("rel") == "captions", ["text/plain", "text/html", "text/vtt", "application/json", "application/x-subrip"].index(t.get("type"))
                                           if t.get("type") in ("text/plain", "text/html", "text/vtt", "application/json", "application/x-subrip") else 9))[0]
        url = _http_url(best.get("url"))
        if not url:
            continue
        info = {"url": url[:1000], "type": str(best.get("type") or "")[:60], "language": str(best.get("language") or "")[:20]}
        for key in (item.findtext("link"), item.findtext("guid")):
            if key:
                out[key.strip()] = info
    return out


def parse_feed(content: bytes, source, now: datetime) -> list:
    if len(content) > MAX_FEED_BYTES:
        raise ValueError("feed too large")
    parsed = feedparser.parse(content)
    transcripts = _transcripts(content)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"unparseable feed: {parsed.bozo_exception}")
    items = []
    for e in parsed.entries:
        if any(str(tag.get("term", "")).strip().lower() in ("sponsored", "advertorial", "partner content") for tag in e.get("tags", []) or []):
            continue                                        # the publisher itself marks it as paid
        t = e.get("published_parsed") or e.get("updated_parsed")
        published = datetime.fromtimestamp(timegm(t), timezone.utc) if t else None
        image, credit = _entry_image(e)
        raw_summary = e.get("summary") or (e.get("content") or [{}])[0].get("value", "")
        link = (e.get("link") or "").strip()
        from .signals import extract_links
        items.append(Item(
            title=untrusted(clean_title(e.get("title", "")), 400), link=link,
            published=published, summary=untrusted(short_summary(raw_summary), 400),
            image_url=image, image_credit=credit, author=untrusted(e.get("author", ""), 100), post_id=str(e.get("id") or link)[:300],
            links=extract_links(raw_summary)[:20], transcript=transcripts.get(link) or transcripts.get(str(e.get("id") or "")),
            text=untrusted(raw_summary, 2000),
        ))
    return items



PERMALINK_HOSTS = ("techmeme.com",)      # aggregators whose item link is their own list page, not the story


def _is_permalink_page(url: str) -> bool:
    h = (urlsplit(url).hostname or "").lower()
    return any(h == d or h.endswith("." + d) for d in PERMALINK_HOSTS)


def _outlet_link(it) -> str:
    """The first link in the item that is not the aggregator itself and not a social site or shortener."""
    from .signals import resolve_links
    for u in resolve_links(it.links):
        if not _is_permalink_page(u):
            return u
    return ""

_NS = {
    "sm": "http://www.sitemaps.org/schemas/sitemap/0.9",
    "news": "http://www.google.com/schemas/sitemap-news/0.9",
    "image": "http://www.google.com/schemas/sitemap-image/1.1",
}


def parse_sitemap(content: bytes, source, now: datetime) -> list:
    """Google News sitemap: <url><loc/><news:news><news:title/><news:publication_date/></news:news>."""
    if len(content) > MAX_FEED_BYTES:
        raise ValueError("sitemap too large")
    root = ET.fromstring(content)
    if root.tag.endswith("sitemapindex"):
        raise ValueError("sitemap index not supported: point at a news sitemap")
    items = []
    if getattr(source, "path_prefix", ""):              # a plain sitemap: addresses only, titled later from each page
        for u in root.findall("sm:url", _NS):
            loc = (u.findtext("sm:loc", default="", namespaces=_NS) or "").strip()
            if urlsplit(loc).path.startswith(source.path_prefix) and urlsplit(loc).path.rstrip("/") != source.path_prefix.rstrip("/"):
                lm = u.findtext("sm:lastmod", default="", namespaces=_NS).strip()
                try:
                    published = datetime.fromisoformat(lm.replace("Z", "+00:00")) if lm else None
                except ValueError:
                    published = None
                items.append(Item(title="", link=loc, published=published, summary=""))
        return items
    for u in root.findall("sm:url", _NS):
        title = u.findtext("news:news/news:title", default="", namespaces=_NS)
        pub = u.findtext("news:news/news:publication_date", default="", namespaces=_NS).strip()
        try:
            published = datetime.fromisoformat(pub.replace("Z", "+00:00")) if pub else None
            if published and published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
        except ValueError:
            published = None
        items.append(Item(
            title=clean_title(title), link=(u.findtext("sm:loc", default="", namespaces=_NS) or "").strip(),
            published=published, summary="",
            image_url=_http_url(u.findtext("image:image/image:loc", default="", namespaces=_NS)),
        ))
    return items


# ---------- fetchers ----------

class _OgParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.image = None
        self.description = None
        self.title = None
        self._in_title, self._title = False, []

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title and len(self._title) < 50:
            self._title.append(data)

    def page_title(self):
        return self.title or ("".join(self._title).strip() or None)

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if tag != "meta":
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        key = a.get("property", a.get("name", "")).lower()
        if key in ("og:image", "og:image:url", "twitter:image") and not self.image:
            self.image = a.get("content", "").strip() or None
        if key in ("og:description", "description", "twitter:description") and not self.description:
            self.description = a.get("content", "").strip() or None
        if key in ("og:title", "twitter:title") and not self.title:
            self.title = a.get("content", "").strip() or None


class _TldrParser(HTMLParser):
    """A TLDR issue page: <article><a href=LINK><h3>TITLE (N minute read)</h3></a>... We keep the title and link only, not TLDR's blurb."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items, self._in_article, self._link, self._in_h3, self._title = [], False, None, False, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "article":
            self._in_article, self._link, self._title = True, None, []
        elif self._in_article and tag == "a" and self._link is None:
            self._link = a.get("href")
        elif self._in_article and tag == "h3":
            self._in_h3 = True

    def handle_endtag(self, tag):
        if tag == "h3" and self._in_h3:
            self._in_h3 = False
            self.items.append((" ".join(self._title), self._link))
        elif tag == "article":
            self._in_article = False

    def handle_data(self, data):
        if self._in_h3:
            self._title.append(data.strip())


READ_TIME = re.compile(r"\s*\(\s*(\d+\s*minute read|github repo|website|product launch)\s*\)\s*$", re.I)


def parse_tldr(content: bytes, published: datetime) -> list:
    p = _TldrParser()
    p.feed(content.decode("utf-8", "ignore"))
    items = []
    for title, link in p.items:
        title = clean_title(title)
        if not link or re.search(r"\(sponsor\)", title, re.I):
            continue
        items.append(Item(title=READ_TIME.sub("", title), link=link, published=published, summary=""))
    return items


class _HeaderSafeCookiePolicy(DefaultCookiePolicy):
    """Reject malformed publisher cookies before they can poison later requests."""

    def set_ok(self, cookie, request):
        try:
            (cookie.name + "=" + (cookie.value or "")).encode("ascii")
        except UnicodeError:
            return False
        return super().set_ok(cookie, request)


class LiveFetcher:
    """HTTP access with timeouts, retries, robots.txt, and a per-host delay for page fetches."""

    def __init__(self, cfg, client: Optional[httpx.Client] = None):
        self.cfg = cfg
        self.client = client or httpx.Client(
            headers={"User-Agent": cfg.user_agent}, timeout=cfg.http_timeout_seconds,
            follow_redirects=True,
        )
        self.client.cookies.jar.set_policy(_HeaderSafeCookiePolicy())
        self._robots: dict = {}
        self._last_hit: dict = {}

    def _auth(self, source, url: str, headers: dict) -> str:
        """A source's key goes with its request the way the source says (key_in); it is never logged or stored with it."""
        if not getattr(source, "key_env", ""):
            return url
        from . import keys
        key = keys.get(source.key_env)
        if not key:
            raise PermissionError(f"needs the key {source.key_env} (Sources page)")
        how = source.key_in or "bearer"
        if how == "bearer":
            headers["Authorization"] = f"Bearer {key}"
        elif how.startswith("header:"):
            headers[how.split(":", 1)[1]] = key
        elif how.startswith("query:"):
            sep = "&" if "?" in url else "?"
            from urllib.parse import quote
            url = f"{url}{sep}{how.split(':', 1)[1]}={quote(key, safe='')}"
        return url

    def api_get(self, url: str, params=None, headers=None) -> tuple:
        """(status, body bytes, headers) of an official API. One retry on a network error; no robots.txt (it is an API we were given)."""
        for attempt in range(2):
            try:
                r = self.client.get(url, params=params, headers=headers or {})
                return r.status_code, r.content[: 4 * 1024 * 1024 + 1], {k.lower(): v for k, v in r.headers.items()}
            except httpx.HTTPError:
                if attempt:
                    return 0, b"", {}
                time.sleep(2)

    def api_post(self, url: str, data=None, headers=None) -> tuple:
        try:
            r = self.client.post(url, data=data, headers=headers or {})
            return r.status_code, r.content[: 1024 * 1024], {k.lower(): v for k, v in r.headers.items()}
        except httpx.HTTPError:
            return 0, b"", {}

    def fetch(self, source, state) -> FetchResult:
        headers = {}
        url = self._auth(source, source.url, headers)
        if state and state["etag"]:
            headers["If-None-Match"] = state["etag"]
        if state and state["last_modified"]:
            headers["If-Modified-Since"] = state["last_modified"]
        last_exc = None
        for attempt in range(self.cfg.fetch_attempts):
            try:
                r = self.client.get(url, headers=headers)
                if r.status_code == 304:
                    return FetchResult(not_modified=True)
                if r.status_code in (403, 401, 402, 451):
                    raise PermissionError(f"HTTP {r.status_code}: source blocks or requires auth/payment")
                if r.status_code == 429 or r.status_code >= 500:
                    raise httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
                r.raise_for_status()
                return FetchResult(r.content, r.headers.get("etag"), r.headers.get("last-modified"))
            except PermissionError:
                raise
            except httpx.HTTPError as exc:
                last_exc = exc
                time.sleep(2 ** attempt)
        raise last_exc  # type: ignore[misc]

    def _wait_for_host(self, host: str) -> None:
        wait = self._last_hit.get(host, 0) + self.cfg.og_min_interval_seconds - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last_hit[host] = time.monotonic()

    def _allowed(self, url: str):
        """True/False, or None if robots.txt could not be checked (retry later)."""
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            rp = RobotFileParser()
            try:
                self._wait_for_host(parts.netloc)
                r = self.client.get(origin + "/robots.txt")
                if r.status_code >= 500:
                    self._robots[origin] = None
                elif r.status_code >= 400:
                    rp.parse([])  # no robots.txt: everything allowed
                    self._robots[origin] = rp
                else:
                    rp.parse(r.text.splitlines())
                    self._robots[origin] = rp
            except httpx.HTTPError:
                self._robots[origin] = None
        rp = self._robots[origin]
        return None if rp is None else rp.can_fetch(self.cfg.user_agent, url)

    def og_image(self, page_url: str) -> tuple:
        """(image_url or None, checked_ok). checked_ok=False means 'try again next run'."""
        allowed = self._allowed(page_url)
        if allowed is None:
            return None, False
        if not allowed:
            return None, True
        try:
            self._wait_for_host(urlsplit(page_url).netloc)
            with self.client.stream("GET", page_url) as r:
                if r.status_code >= 500 or r.status_code == 429:
                    return None, False
                if r.status_code >= 400:
                    return None, True
                buf = b""
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) >= MAX_PAGE_BYTES or b"</head>" in buf.lower():
                        break
            p = _OgParser()
            p.feed(buf.decode("utf-8", "ignore"))
            return (_http_url(urljoin(page_url, p.image)) if p.image else None), True
        except httpx.HTTPError:
            return None, False

    def page(self, url: str, max_bytes: int = MAX_PAGE_BYTES):
        """Allowed HTML, bounded by a caller limit (at most 4 MiB). Default unchanged."""
        max_bytes = max(1, min(int(max_bytes), 4 * 1024 * 1024))
        if not self._allowed(url):
            return None
        try:
            self._wait_for_host(urlsplit(url).netloc)
            with self.client.stream("GET", url) as r:
                if r.status_code != 200:
                    return None
                buf = b""
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) >= max_bytes:
                        break
            return buf
        except httpx.HTTPError:
            return None

    def page_title(self, url: str):
        """The article's own title (og:title, else <title>), or None if the page can't be read. Untrusted text."""
        buf = self.page(url)
        if not buf:
            return None
        p = _OgParser()
        try:
            p.feed(buf.decode("utf-8", "ignore"))
        except Exception:
            return None
        return p.page_title()

    def page_meta(self, url: str) -> tuple:
        """(description, image) the publisher set for sharing this article. (None, None) if the page cannot be read."""
        buf = self.page(url)
        if not buf:
            return None, None
        p = _OgParser()
        p.feed(buf.decode("utf-8", "ignore"))
        return p.description, (_http_url(urljoin(url, p.image)) if p.image else None)

    def close(self):
        self.client.close()


class FixtureFetcher:
    """Dry-run fetcher: reads tests/fixtures/<source slug>.xml and never touches the network."""

    def __init__(self, fixtures_dir):
        self.dir = Path(fixtures_dir)

    def fetch(self, source, state) -> FetchResult:
        f = self.dir / f"{source.slug}.xml"
        if not f.exists():
            raise FileNotFoundError(f"no fixture for {source.name}: {f.name}")
        return FetchResult(f.read_bytes())

    def og_image(self, page_url):
        return None, True

    def page(self, url):
        return None

    def page_meta(self, url):
        return None, None

    def page_title(self, url):
        return None

    def close(self):
        pass


# ---------- orchestration ----------

def _day_start(now: datetime) -> str:
    from zoneinfo import ZoneInfo
    return iso(now.astimezone(ZoneInfo("Asia/Kolkata")).replace(hour=0, minute=0, second=0, microsecond=0))


def _domain(url: str) -> str:
    h = (urlsplit(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def _scrub(text: str, source) -> str:
    """An error message must never carry a key (a query-string key can end up in an exception's URL)."""
    if getattr(source, "key_env", ""):
        from . import keys
        k = keys.get(source.key_env)
        if k:
            text = text.replace(k, "…")
    return text


def _read(conn, source, fetcher, cfg, now, state, brief, settings):
    """(items, FetchResult) for one feed of a source. Raises for a broken source."""
    if source.type == "tldr":                      # one page per day: {url}/YYYY-MM-DD, so a past date can be read as well
        items = []
        for back in range(int(cfg.max_age_hours // 24) + 1):
            day = (now - timedelta(days=back)).replace(hour=0, minute=0, second=0, microsecond=0)
            page = fetcher.page(f"{source.url.rstrip('/')}/{day:%Y-%m-%d}")
            if page:
                items += parse_tldr(page, day)
        return items, FetchResult()
    if source.type in ("hn_api", "github_rising", "x", "reddit"):
        from . import adapters
        items, etag = adapters.fetch(source, fetcher, cfg, conn, now, state, brief=brief, settings=settings)
        if items is None:
            return None, FetchResult(not_modified=True)
        return items[: max(cfg.max_items_per_source, 200)], FetchResult(etag=etag)
    res = fetcher.fetch(source, state)
    if res.not_modified:
        return None, res
    parse = parse_feed if source.type == "rss" else parse_sitemap
    items = parse(res.content, source, now)
    if source.type == "sitemap" and source.path_prefix:
        items = _new_in_sitemap(conn, source, fetcher, items)
    return items[: cfg.max_items_per_source], res


def _new_in_sitemap(conn, source, fetcher, items) -> list:
    """A plain sitemap has no titles: an address we haven't seen is a new post, titled from its own page. The first read only learns what exists."""
    known = {r[0] for r in conn.execute("SELECT url FROM sitemap_seen WHERE source=?", (source.name,))}
    first = not known
    fresh, out = [it for it in items if it.link not in known], []
    titled = 0
    for it in fresh:
        if first:
            continue
        if titled >= 10:                                # a few pages per run; the rest wait for the next one
            break
        titled += 1
        title = fetcher.page_title(it.link)
        if not title:
            continue                                    # not readable now: try again next run
        it.title = untrusted(title, 300)
        out.append(it)
    with transaction(conn):
        conn.executemany("INSERT OR IGNORE INTO sitemap_seen VALUES (?,?)",
                         [(source.name, it.link) for it in (fresh if first else out)])
    return out


def ingest_source(conn, source, fetcher, cfg, now: datetime, brief=None, settings=None, feed=None) -> dict:
    """One source (or one feed of a watch-list source). feed: (label, url) for a watch-list entry."""
    stats = {"seen": 0, "new": 0, "skipped": 0, "error": None, "signals": 0}
    name = source.name if not feed or feed[1] == source.url else f"{source.name} · {feed[0]}"
    src = source if not feed else dataclasses.replace(source, url=feed[1])
    state = conn.execute("SELECT * FROM fetch_state WHERE source=?", (name,)).fetchone()
    try:
        items, res = _read(conn, src, fetcher, cfg, now, state, brief, settings or {})
        if items is None:
            _mark_fetch(conn, name, now, None, state["etag"] if state else res.etag, state["last_modified"] if state else None)
            return stats
        if source.title_from_summary:
            for it in items:
                if it.summary:
                    it.title = f"{it.title}: {it.summary}"
    except Exception as exc:  # one broken source must not stop the cycle
        stats["error"] = _scrub(f"{type(exc).__name__}: {exc}", source)[:300]
        log.warning("source %s failed: %s", name, stats["error"])
        _mark_fetch(conn, name, now, stats["error"], state["etag"] if state else None,
                    state["last_modified"] if state else None)
        return stats

    if source.origin == "social":                      # posts are signals, never stories by themselves (signals.py)
        from . import signals
        platform = {"x": "x", "reddit": "reddit"}.get(source.type, "mastodon" if source.watch == "mastodon" else source.slug)
        for it in items:
            stats["seen"] += 1
            author = it.author or _author_of(it.link)
            stats["signals"] += signals.add_signal(conn, cfg, platform, it.post_id or it.link, author, it.link, it.text or it.summary or it.title,
                                                   it.published, now, metrics=it.metrics, links=it.links, brief=brief,
                                                   via="keyword" if "/tags/" in src.url or source.type == "reddit" else "allow")
        _mark_fetch(conn, name, now, None, res.etag, res.last_modified)
        return stats

    cutoff = now - timedelta(hours=cfg.max_age_hours)
    og_budget = cfg.og_max_per_source if cfg.og_fallback else 0
    room = None
    if source.max_per_day:
        room = source.max_per_day - conn.execute("SELECT COUNT(*) FROM articles WHERE source=? AND fetched_at>=?", (source.name, _day_start(now))).fetchone()[0]
    domain = _domain(src.url if src.url.startswith("http") else source.url)
    rows, sights, transcripts, taken = [], [], [], set()
    for it in items:
        stats["seen"] += 1
        try:
            url = canonicalize_url(it.link)
        except ValueError:
            stats["skipped"] += 1
            continue
        if _is_permalink_page(url):
            # Techmeme's own link is its list page; the story is the outlet's article it links to (first link in the item)
            real = _outlet_link(it)
            if not real:
                stats["skipped"] += 1
                continue
            old = article_id(url)
            if conn.execute("SELECT 1 FROM articles WHERE id=?", (old,)).fetchone():     # stored earlier with the list-page link: repair it
                if conn.execute("SELECT 1 FROM articles WHERE canonical_url=?", (real,)).fetchone():
                    conn.execute("UPDATE articles SET status='rejected', reject_reason=? WHERE id=?", (f"duplicate_of:{article_id(real)}", old))
                else:
                    conn.execute("UPDATE articles SET canonical_url=? WHERE id=?", (real, old))
                conn.commit()
                continue
            url = real
        if cfg.ingest_reject_future and it.published and it.published > now:
            stats["skipped"] += 1
            continue
        published = min(it.published or now, now)  # undated or future-dated -> now
        if not it.title or published < cutoff:
            stats["skipped"] += 1
            continue
        aid = article_id(url)
        if conn.execute("SELECT 1 FROM articles WHERE id=?", (aid,)).fetchone():
            sights.append((aid, source.name, source.origin, iso(now), domain))   # someone else had it first: still note when we saw it
            continue
        if source.incident and (NOT_INCIDENT.search(it.title) or not INCIDENT.search(f"{it.title} {it.summary}")):
            stats["skipped"] += 1
            continue
        if source.keywords_required and not (brief and brief.hits(it.title, it.summary)):
            stats["skipped"] += 1
            continue
        if room is not None and room <= 0:
            stats["skipped"] += 1
            continue
        if aid in taken:
            continue
        image, credit = (it.image_url, it.image_credit) if source.image_rights != "link_only" else (None, None)
        if not image and og_budget > 0 and source.image_rights != "link_only":
            og_budget -= 1
            image, ok = fetcher.og_image(url)
            if not ok:  # transient failure: leave it out so the next run retries
                stats["skipped"] += 1
                continue
        if room is not None:
            room -= 1
        taken.add(aid)
        rows.append((aid, url, source.name, source.category, source.weight, it.title, it.summary,
                     image, (credit or source.name) if image else None, iso(published), iso(now), source.origin,
                     "confirmed" if source.origin == "primary" else "developing" if source.origin in ("social", "tip") else "reported", iso(now)))
        sights.append((aid, source.name, source.origin, iso(now), domain))
        if it.transcript:
            transcripts.append((aid, it.transcript["url"], it.transcript.get("type", ""), it.transcript.get("language", "")))

    with transaction(conn):
        before = conn.total_changes
        conn.executemany(
            "INSERT OR IGNORE INTO articles (id, canonical_url, source, category, source_weight,"
            " title, summary, image_url, image_credit, published_at, fetched_at, origin, confidence, first_seen_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        stats["new"] = conn.total_changes - before
        conn.executemany("INSERT OR IGNORE INTO sightings VALUES (?,?,?,?,?)", sights)
        conn.executemany("INSERT OR IGNORE INTO transcripts VALUES (?,?,?,?)", transcripts)
        _mark_fetch(conn, name, now, None, res.etag, res.last_modified, in_tx=True)
    return stats


def _author_of(link: str) -> str:
    m = re.search(r"/@([A-Za-z0-9_.-]{1,64})(?:@[A-Za-z0-9.-]+)?/", link or "")
    return m.group(1) if m else ""


def _mark_fetch(conn, name, now, error, etag, last_modified, in_tx=False):
    def write():
        conn.execute(
            "INSERT INTO fetch_state (source, etag, last_modified, last_ok_at, last_error)"
            " VALUES (?,?,?,?,?) ON CONFLICT(source) DO UPDATE SET etag=excluded.etag,"
            " last_modified=excluded.last_modified,"
            " last_ok_at=CASE WHEN excluded.last_error IS NULL THEN excluded.last_ok_at ELSE last_ok_at END,"
            " last_error=excluded.last_error",
            (name, etag, last_modified, None if error else iso(now), error))
    if in_tx:
        write()
    else:
        with transaction(conn):
            write()


def polled(sources, lane=None) -> list:
    """The sources a poll reads: switched on, not a stream, and in this lane (None = every lane)."""
    from .config import POLLED_TYPES
    return [s for s in sources if getattr(s, "enabled", True) and getattr(s, "type", "rss") in POLLED_TYPES and (lane is None or getattr(s, "lane", "normal") == lane)]


def ingest_all(conn, sources, fetcher, cfg, now: datetime, brief=None, settings=None, desk=None, lane=None) -> dict:
    """Every switched-on polled source. Watch-list sources read one feed per entry and report as one line."""
    from . import watchlists
    if brief is None and any(getattr(s, "keywords_required", False) or getattr(s, "origin", "") == "social" or getattr(s, "type", "") == "hn_api" for s in sources):
        from .funnel.brief import load_brief
        brief = load_brief()
    out = {}
    for s in polled(sources, lane):
        if not getattr(s, "watch", ""):
            out[s.name] = ingest_source(conn, s, fetcher, cfg, now, brief=brief, settings=settings)
            continue
        total = {"seen": 0, "new": 0, "skipped": 0, "error": None, "signals": 0, "feeds": 0, "failed": 0}
        for feed in watchlists.feeds(s, desk):
            st = ingest_source(conn, s, fetcher, cfg, now, brief=brief, settings=settings, feed=feed)
            for k in ("seen", "new", "skipped", "signals"):
                total[k] += st[k]
            total["feeds"] += 1
            if st["error"]:
                total["failed"] += 1
                total["error"] = f"{total['failed']} of {total['feeds']} feeds failed; last: {feed[0]}: {st['error']}"[:300]
        out[s.name] = total
    return out
