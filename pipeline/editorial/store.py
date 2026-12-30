"""The context store: what the editor's briefing is made from. Private: nothing here is published.

In the news database (migrations safe to run any number of times):
  story_context   article_id, excerpt (about 600 words of cleaned article text), words, fetched_at, thin (< 120 words)
  story_images    id, article_id, url, alt, caption, credit, w, h, fingerprint (perceptual hash), thumb_path,
                  license_status (free | unknown | cleared), license_note
  entities        name, aliases, kind (person | company | place), note (one line, the owner edits it), portrait_id
  story_entities  which names each story mentions
  theme_recipes   every recipe used: name, recipe_json, recipe_hash, posters in both ratios
  themes_used     date, article_id, recipe_hash, name, source (new | preset)

Filled for the final list only, when a story's page is opened anyway (the same fetcher: robots.txt honoured, the same
user agent). Thumbnails for the contact sheets live in pipeline/data/thumbs/ and never leave the machine.
"""
from __future__ import annotations

import io
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

from .. import desk as dk
from ..funnel import publish as fp

log = logging.getLogger(__name__)
EXCERPT_WORDS = 600
THIN_WORDS = 120
MAX_IMAGES = 6

SCHEMA = """
CREATE TABLE IF NOT EXISTS story_context (
    article_id TEXT PRIMARY KEY, excerpt TEXT NOT NULL DEFAULT '', words INTEGER NOT NULL DEFAULT 0,
    fetched_at TEXT NOT NULL, thin INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS story_images (
    id TEXT PRIMARY KEY, article_id TEXT NOT NULL, url TEXT NOT NULL, alt TEXT NOT NULL DEFAULT '', caption TEXT NOT NULL DEFAULT '',
    credit TEXT NOT NULL DEFAULT '', w INTEGER, h INTEGER, fingerprint TEXT, thumb_path TEXT,
    license_status TEXT NOT NULL DEFAULT 'unknown' CHECK (license_status IN ('free','unknown','cleared')), license_note TEXT NOT NULL DEFAULT '',
    UNIQUE (article_id, url)
);
CREATE INDEX IF NOT EXISTS idx_story_images_article ON story_images(article_id);
CREATE TABLE IF NOT EXISTS entities (
    name TEXT PRIMARY KEY, aliases TEXT NOT NULL DEFAULT '[]', kind TEXT NOT NULL DEFAULT 'company' CHECK (kind IN ('person','company','place')),
    note TEXT NOT NULL DEFAULT '', portrait_id TEXT, seen INTEGER NOT NULL DEFAULT 0, first_seen TEXT, last_seen TEXT
);
CREATE TABLE IF NOT EXISTS story_entities (article_id TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY (article_id, name));
CREATE INDEX IF NOT EXISTS idx_story_entities_name ON story_entities(name);
CREATE TABLE IF NOT EXISTS theme_recipes (
    hash TEXT PRIMARY KEY, name TEXT NOT NULL, recipe_json TEXT NOT NULL, poster_9x16 TEXT, poster_16x9 TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS themes_used (
    date TEXT NOT NULL, article_id TEXT NOT NULL, recipe_hash TEXT NOT NULL, name TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('new','preset')), PRIMARY KEY (date, article_id)
);
"""


def migrate(conn):
    conn.executescript(SCHEMA)
    return conn


def stamp(now=None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

# ---------------------------------------------------------------- reading an article page


class _Article(HTMLParser):
    """Paragraph text (inside <article> when there is one), and every picture with its alt, caption and size."""
    SKIP = {"script", "style", "noscript", "nav", "footer", "aside", "header", "form", "button", "svg", "figure"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = {}
        self.in_article = 0
        self.paras, self.article_paras = [], []
        self.buf = None
        self.buf_in_article = False
        self.images, self.meta = [], {}
        self.fig = None

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key in ("og:image", "og:image:alt", "og:image:width", "og:image:height", "twitter:image", "twitter:image:alt", "author", "article:author"):
                self.meta.setdefault(key, a.get("content", "").strip())
            return
        if tag == "article":
            self.in_article += 1
        if tag == "figure":
            self.fig = {"img": None, "caption": []}
        if tag == "img":
            src = a.get("src") or a.get("data-src") or (a.get("srcset", "").split(",")[-1].strip().split(" ")[0] if a.get("srcset") else "")
            im = {"url": src, "alt": a.get("alt", ""), "w": _int(a.get("width")), "h": _int(a.get("height")), "caption": "", "in_article": bool(self.in_article)}
            if self.fig is not None and self.fig["img"] is None:
                self.fig["img"] = im
            self.images.append(im)
        if tag in self.SKIP and tag != "figure":
            self.depth[tag] = self.depth.get(tag, 0) + 1
        if tag == "p":
            # HTML allows omitted </p> tags. Close the previous paragraph at
            # the next <p>, instead of silently discarding the article body.
            self._finish_paragraph()
            if not any(self.depth.values()):
                self.buf = []
                self.buf_in_article = bool(self.in_article)

    def _finish_paragraph(self):
        if self.buf is not None:
            text = " ".join(" ".join(self.buf).split())
            if len(text) > 40:
                (self.article_paras if self.buf_in_article else self.paras).append(text)
            self.buf = None

    def handle_endtag(self, tag):
        if tag == "article" and self.in_article:
            self._finish_paragraph()
            self.in_article -= 1
        if tag in self.SKIP and tag != "figure" and self.depth.get(tag):
            self.depth[tag] -= 1
        if tag == "figure" and self.fig is not None:
            if self.fig["img"] is not None:
                self.fig["img"]["caption"] = " ".join(" ".join(self.fig["caption"]).split())
            self.fig = None
        if tag == "p":
            self._finish_paragraph()

    def handle_data(self, data):
        if self.fig is not None and self.lasttag == "figcaption":
            self.fig["caption"].append(data)
        if self.buf is not None and not any(self.depth.values()):
            self.buf.append(data)


def _int(v):
    try:
        return int(str(v).strip().rstrip("px"))
    except (TypeError, ValueError):
        return None


BOILER = re.compile(r"(subscribe|sign up|newsletter|cookie|all rights reserved|advertisement|read more|related:|share this|follow us)", re.I)
CREDIT = re.compile(r"(?:photo|image|picture|credit|illustration)s?\s*(?:by|:|credit:?)\s*([^.|]{2,80})|©\s*([^.|]{2,80})|\(([^()]*(?:getty|reuters|ap photo|afp|bloomberg|shutterstock)[^()]*)\)", re.I)


def read_article(html: bytes, url: str) -> dict:
    """{text, words, images: [{url, alt, caption, credit, w, h}]} from an article page."""
    p = _Article()
    try:
        p.feed(html.decode("utf-8", "ignore"))
        p._finish_paragraph()
    except Exception:                                         # a broken page still gives what was read so far
        pass
    paras = [x for x in (p.article_paras or p.paras) if not BOILER.search(x[:80])]
    words, kept = 0, []
    for x in paras:
        n = len(x.split())
        if words + n > EXCERPT_WORDS:
            x = " ".join(x.split()[:max(0, EXCERPT_WORDS - words)]) + "…"
            n = len(x.split())
        kept.append(x)
        words += n
        if words >= EXCERPT_WORDS:
            break
    images, seen = [], set()
    og = p.meta.get("og:image") or p.meta.get("twitter:image")
    if og:
        images.append({"url": og, "alt": p.meta.get("og:image:alt") or p.meta.get("twitter:image:alt") or "", "caption": "",
                       "w": _int(p.meta.get("og:image:width")), "h": _int(p.meta.get("og:image:height"))})
    for im in p.images:
        if not im["url"] or im["url"].startswith("data:") or re.search(r"(logo|icon|avatar|sprite|pixel|badge|\.svg)(\W|$)", im["url"], re.I):
            continue
        if im["w"] and im["w"] < 300:
            continue
        if not (im["in_article"] or im["caption"]):
            continue
        images.append(im)
    out = []
    for im in images:
        u = urljoin(url, im["url"].strip())
        if not u.startswith(("http://", "https://")) or u in seen:
            continue
        seen.add(u)
        m = CREDIT.search(im.get("caption") or "")
        credit = next((g for g in (m.groups() if m else ()) if g), "").strip()
        out.append({"url": u, "alt": " ".join(str(im.get("alt", "")).split())[:300], "caption": (im.get("caption") or "")[:400], "credit": credit[:120],
                    "w": im.get("w"), "h": im.get("h")})
        if len(out) >= MAX_IMAGES:
            break
    return {"text": "\n\n".join(kept), "words": words, "images": out}

# ---------------------------------------------------------------- pictures: size, fingerprint, thumbnail


def thumbs_dir() -> Path:
    return dk.data_dir() / "thumbs"


def fingerprint(im) -> str:
    """A 64-bit difference hash: near-identical pictures (resized, recompressed) give the same or a close value."""
    g = im.convert("L").resize((9, 8))
    px = list(g.get_flattened_data() if hasattr(g, "get_flattened_data") else g.getdata())
    bits = "".join("1" if px[r * 9 + c] > px[r * 9 + c + 1] else "0" for r in range(8) for c in range(8))
    return f"{int(bits, 2):016x}"


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def picture_facts(data: bytes, thumb: Path) -> dict:
    """Size and fingerprint of a downloaded picture, and a 480 px thumbnail for the contact sheet."""
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        w, h = im.size
        fp_ = fingerprint(im)
        t = im.convert("RGB")
        t.thumbnail((480, 480))
        thumb.parent.mkdir(parents=True, exist_ok=True)
        t.save(thumb, "JPEG", quality=80)
    return {"w": w, "h": h, "fingerprint": fp_, "thumb_path": str(thumb)}

# ---------------------------------------------------------------- names (people, companies, places)


STOP = {"The", "A", "An", "In", "On", "At", "For", "And", "But", "Or", "Of", "To", "With", "As", "By", "From", "This", "That", "These", "Those", "It",
        "Its", "Our", "We", "They", "He", "She", "His", "Her", "Their", "Why", "How", "What", "When", "Where", "Who", "Which", "After", "Before", "Over",
        "Under", "New", "Sources", "Source", "Here", "There", "Today", "Yesterday", "Tomorrow", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
        "Saturday", "Sunday", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December",
        "CEO", "CFO", "CTO", "AI", "US", "UK", "EU", "IPO", "Inc", "Read", "More", "Also", "Mr", "Ms", "Dr", "Some", "Many", "Most", "If", "So", "Not", "Now"}
PLACES = {"China", "India", "Japan", "Taiwan", "Korea", "South Korea", "North Korea", "Russia", "Ukraine", "Germany", "France", "Italy", "Spain", "Britain",
          "United States", "United Kingdom", "Europe", "Asia", "Africa", "Canada", "Mexico", "Brazil", "Israel", "Iran", "Saudi Arabia", "Singapore",
          "Netherlands", "Sweden", "Switzerland", "Australia", "Indonesia", "Vietnam", "Texas", "California", "New York", "London", "Paris", "Berlin",
          "Beijing", "Shanghai", "Shenzhen", "Tokyo", "Seoul", "Bengaluru", "Bangalore", "Mumbai", "Delhi", "Washington", "Brussels", "Silicon Valley",
          "San Francisco", "Seattle", "Hong Kong", "Dubai", "Ireland", "Poland", "Turkey", "Egypt", "Nigeria", "Kenya", "Pakistan", "Arizona", "Ohio"}
COMPANY = re.compile(r"\b(Inc|Corp|Corporation|Ltd|LLC|Labs|Technologies|Systems|Group|Holdings|Capital|Ventures|Bank|Motors|AI|Robotics|Semiconductor|Networks|Partners)\.?$")
PERSON_CUE = re.compile(r"\b(said|says|told|CEO|founder|co-founder|chief|president|minister|senator|executive|investor|director|analyst)\b", re.I)
_CAP = re.compile(r"\b((?:[A-Z][a-z]+|[A-Z]{2,}[a-z]*|[A-Z][a-z]*[A-Z]\w*)(?:\s+(?:[A-Z][a-z]+|[A-Z]{2,}[a-z]*|&|of|de|van|von|al-)){0,3})(?![\w&])")


def find_names(title: str, text: str, limit: int = 10) -> list:
    """[(name, kind)] mentioned in a story, most mentioned first. Plain rules: capitalised runs that are not at the start of
    a sentence (or appear twice), CamelCase names (OpenAI), known places."""
    body = f"{title}. {text}"
    counts, starts = {}, set()
    for m in re.finditer(r"(?:^|[.!?]\s+|\n)([A-Z][\w-]*)", body):
        starts.add(m.start(1))
    found = []
    for m in _CAP.finditer(body):                             # "Nvidia CEO Jensen Huang" is two names: split at the plain words
        run, at = [], m.start(1)
        for w in re.finditer(r"\S+", m.group(1)):
            if w.group(0) in STOP:
                if run:
                    found.append((" ".join(run), at))
                run, at = [], m.start(1) + w.end()
            else:
                if not run:
                    at = m.start(1) + w.start()
                run.append(w.group(0))
        if run:
            found.append((" ".join(run), at))
    for name, pos in found:
        name = re.sub(r"(\s+(of|de|van|von|al-|&))+$", "", name).strip(" &")
        if not name or len(name) < 3 or name in STOP:
            continue
        at_start = pos in starts
        c = counts.setdefault(name, {"n": 0, "solo": 0, "cue": 0})
        c["n"] += 1
        c["solo"] += 0 if at_start else 1
        window = body[max(0, pos - 40):pos + len(name) + 40]
        c["cue"] += bool(PERSON_CUE.search(window))
    out = []
    for name, c in counts.items():
        camel = bool(re.search(r"[a-z][A-Z]", name)) or name.isupper()
        if not (c["solo"] or c["n"] >= 2 or camel or name in PLACES):
            continue
        if name in PLACES:
            kind = "place"
        elif COMPANY.search(name) or camel or len(name.split()) == 1 or re.search(r"\s(of|de|&)\s", name):
            kind = "company"
        elif 2 <= len(name.split()) <= 3 and c["cue"]:
            kind = "person"
        else:
            kind = "company" if len(name.split()) > 3 else "person" if c["cue"] else "company"
        out.append((name, kind, c["n"]))
    longer = [n for n, _, _ in out if " " in n]
    out = [x for x in out if " " in x[0] or not any(x[0] in L.split() for L in longer)]   # "Huang" is Jensen Huang
    out.sort(key=lambda x: (-x[2], x[0]))
    return [(n, k) for n, k, _ in out[:limit]]


def seed_entities(conn, article_id: str, title: str, text: str, date: str, portraits=None) -> list:
    """Names in a story go into entities (a new one with an empty note for the owner to fill) and story_entities."""
    names = find_names(title, text)
    pmap = portraits or {}
    for name, kind in names:
        row = conn.execute("SELECT name FROM entities WHERE name=?", (name,)).fetchone()
        if row:
            conn.execute("UPDATE entities SET seen=seen+1, last_seen=? WHERE name=?", (date, name))
        else:
            conn.execute("INSERT INTO entities (name, kind, seen, first_seen, last_seen, portrait_id) VALUES (?,?,1,?,?,?)", (name, kind, date, date, pmap.get(name.lower())))
        conn.execute("INSERT OR IGNORE INTO story_entities VALUES (?,?)", (article_id, name))
    return [n for n, _ in names]

# ---------------------------------------------------------------- filling the store for the final list


def save_context(conn, article_id: str, url: str, html: bytes, now=None) -> dict:
    got = read_article(html or b"", url)
    return store_article(conn, article_id, got, now)


def store_article(conn, article_id, got, now=None):
    """Store parsed source text on the database thread after a parallel page check."""
    conn.execute("INSERT OR REPLACE INTO story_context VALUES (?,?,?,?,?)", (article_id, got["text"], got["words"], stamp(now), int(got["words"] < THIN_WORDS)))
    for n, im in enumerate(got["images"], 1):
        conn.execute("INSERT OR IGNORE INTO story_images (id, article_id, url, alt, caption, credit, w, h) VALUES (?,?,?,?,?,?,?,?)",
                     (f"{article_id[:10]}-i{n}", article_id, im["url"], im["alt"], im["caption"], im["credit"], im["w"], im["h"]))
    return got


def ensure_context(conn, fetcher, ids: list, sources, date: str, download=None, now=None, portraits=None, checked_articles=None) -> dict:
    """For each story of the final list: its page (once), its pictures' facts and thumbnails, its names. Stories done
    before are skipped. Returns counts. download(url) -> bytes; None means pictures are not fetched (tests)."""
    migrate(conn)
    free = {s.name for s in sources if getattr(s, "image_rights", "use") == "free"}
    done = {"pages": 0, "thin": 0, "images": 0, "names": 0, "skipped": 0}
    for aid in ids:
        a = conn.execute("SELECT * FROM articles WHERE id=?", (aid,)).fetchone()
        if not a:
            continue
        have = conn.execute("SELECT * FROM story_context WHERE article_id=?", (aid,)).fetchone()
        checked = (checked_articles or {}).get(aid)
        if have is None or checked is not None:
            if checked is not None:
                got = store_article(conn, aid, checked, now)
            else:
                html = fetcher.page(a["canonical_url"]) if hasattr(fetcher, "page") else None
                got = save_context(conn, aid, a["canonical_url"], html or b"", now)
            if a["image_url"] and not conn.execute("SELECT 1 FROM story_images WHERE article_id=? AND url=?", (aid, a["image_url"])).fetchone():
                conn.execute("INSERT OR IGNORE INTO story_images (id, article_id, url, credit) VALUES (?,?,?,?)", (f"{aid[:10]}-i0", aid, a["image_url"], a["image_credit"] or ""))
            if got["text"] and not a["summary"]:
                conn.execute("UPDATE articles SET summary=? WHERE id=?", (fp.clean_summary(got["text"][:300], a["title"]) or got["text"][:280], aid))
            done["pages"] += 1
            done["thin"] += got["words"] < THIN_WORDS
        else:
            done["skipped"] += 1
        status = "free" if a["source"] in free else None
        for im in conn.execute("SELECT * FROM story_images WHERE article_id=?", (aid,)).fetchall():
            if status and im["license_status"] == "unknown":
                conn.execute("UPDATE story_images SET license_status='free', license_note=? WHERE id=?", (f"{a['source']} is configured image_rights: free", im["id"]))
            if download and not im["thumb_path"]:
                try:
                    facts = picture_facts(download(im["url"]), thumbs_dir() / f"{im['id']}.jpg")
                    conn.execute("UPDATE story_images SET w=?, h=?, fingerprint=?, thumb_path=? WHERE id=?", (facts["w"], facts["h"], facts["fingerprint"], facts["thumb_path"], im["id"]))
                    done["images"] += 1
                except Exception as e:
                    log.info("picture not read %s: %s", im["url"], str(e)[:120])
        excerpt = (conn.execute("SELECT excerpt FROM story_context WHERE article_id=?", (aid,)).fetchone() or [""])[0]
        if not conn.execute("SELECT 1 FROM story_entities WHERE article_id=?", (aid,)).fetchone():
            done["names"] += len(seed_entities(conn, aid, fp.clean_headline(a["title"], a["source"]), f"{a['summary']}\n{excerpt}", date, portraits))
        _drop_duplicate_pictures(conn, aid)
    conn.commit() if hasattr(conn, "commit") else None
    return done


def _drop_duplicate_pictures(conn, aid: str) -> None:
    """The same picture twice (the share image and the first image of the article, at another size): keep the larger."""
    rows = [r for r in conn.execute("SELECT id, fingerprint, w, h, alt, caption, credit FROM story_images WHERE article_id=? AND fingerprint IS NOT NULL", (aid,))]
    gone = set()
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if a["id"] in gone or b["id"] in gone:
                continue
            if hamming(a["fingerprint"], b["fingerprint"]) <= 4:
                worth = lambda r: ((r["w"] or 0) * (r["h"] or 0), bool(r["caption"]) + bool(r["credit"]) + bool(r["alt"]))
                small = a if worth(a) < worth(b) else b              # keep the larger, or the one that says more about itself
                gone.add(small["id"])
    for i in gone:
        conn.execute("DELETE FROM story_images WHERE id=?", (i,))


def clear_image(conn, image_id: str, cleared: bool, note: str = "") -> None:
    """The owner ticks "I have the right to use this" (cleared), or takes it back (unknown). A free source stays free."""
    row = conn.execute("SELECT license_status FROM story_images WHERE id=?", (image_id,)).fetchone()
    if not row:
        raise KeyError(image_id)
    if row["license_status"] == "free":
        return
    conn.execute("UPDATE story_images SET license_status=?, license_note=? WHERE id=?", ("cleared" if cleared else "unknown", note[:300] if cleared else "", image_id))


def save_note(conn, name: str, note: str, kind: str = None) -> None:
    if not conn.execute("SELECT 1 FROM entities WHERE name=?", (name,)).fetchone():
        raise KeyError(name)
    conn.execute("UPDATE entities SET note=? WHERE name=?", (" ".join(str(note).split())[:200], name))
    if kind in ("person", "company", "place"):
        conn.execute("UPDATE entities SET kind=? WHERE name=?", (kind, name))

# ---------------------------------------------------------------- themes and history


def record_theme(conn, date: str, article_id: str, theme: dict, now=None) -> None:
    """A video's look, kept so later issues never repeat it: the recipe (or the preset) and the day it ran."""
    from . import check
    migrate(conn)
    if theme.get("recipe"):
        r = theme["recipe"]
        h = check.recipe_hash(r)
        conn.execute("INSERT OR IGNORE INTO theme_recipes (hash, name, recipe_json, created_at) VALUES (?,?,?,?)", (h, r.get("name", ""), json.dumps(r, sort_keys=True), stamp(now)))
        conn.execute("INSERT OR REPLACE INTO themes_used VALUES (?,?,?,?,?)", (date, article_id, h, r.get("name", ""), "new"))
    elif theme.get("preset"):
        conn.execute("INSERT OR REPLACE INTO themes_used VALUES (?,?,?,?,?)", (date, article_id, "preset:" + theme["preset"], theme["preset"], "preset"))


def save_posters(conn, recipe_hash: str, poster_9x16: str, poster_16x9: str) -> None:
    conn.execute("UPDATE theme_recipes SET poster_9x16=?, poster_16x9=? WHERE hash=?", (poster_9x16, poster_16x9, recipe_hash))


def published_dates(before: str, days: int) -> list:
    index = dk.public_dir() / "issues" / "index.json"
    dates = json.loads(index.read_text()).get("dates", []) if index.exists() else []
    first = (datetime.strptime(before, "%Y-%m-%d") - timedelta(days=days)).strftime("%Y-%m-%d")
    return sorted((d for d in dates if first <= d < before), reverse=True)


def _issue_stories(date: str) -> list:
    path = dk.public_dir() / "issues" / date / "issue.json"
    try:
        return json.loads(path.read_text()).get("stories", [])
    except (OSError, ValueError):
        return []


def history(conn, date: str, papers: dict = None, issues: int = 14) -> dict:
    """The last 14 issues, story by story (headline, section, names, theme, images used), plus every recipe of that time
    with its 12 comparison fields, the theme names already taken, and the presets used in the last 30 days.
    papers: {date: accepted paper file} from the desk, for the images each story used."""
    from . import check
    migrate(conn)
    papers = papers or {}
    out, recipes = [], []
    for d in published_dates(date, 60)[:issues]:
        used = {r["article_id"]: dict(r) for r in conn.execute("SELECT * FROM themes_used WHERE date=?", (d,))}
        paper = {s.get("id"): s for s in (papers.get(d) or {}).get("stories", []) if isinstance(s, dict)}
        rows = []
        for s in _issue_stories(d):
            uid = s.get("uid")
            names = [r[0] for r in conn.execute("SELECT name FROM story_entities WHERE article_id=?", (uid,))]
            th = used.get(uid)
            ps = paper.get(uid) or {}
            imgs = [x for x in [((ps.get("card_image") or {}).get("id"))] + [sc.get("id") for sc in ((ps.get("video") or {}).get("scenes") or []) if isinstance(sc, dict) and sc.get("kind") == "image"] if x]
            rows.append({"id": uid, "headline": s.get("t", ""), "section": s.get("cat", ""), "entities": names[:8],
                         "theme": {"name": th["name"], "hash": th["recipe_hash"][:16]} if th else None, "images": imgs})
        out.append({"date": d, "stories": rows})
    first = (datetime.strptime(date, "%Y-%m-%d") - timedelta(days=14 * 2)).strftime("%Y-%m-%d")
    for r in conn.execute("SELECT u.date, u.name, u.recipe_hash, t.recipe_json FROM themes_used u LEFT JOIN theme_recipes t ON t.hash=u.recipe_hash "
                          "WHERE u.source='new' AND u.date>=? AND u.date<? ORDER BY u.date DESC", (first, date)):
        if r["recipe_json"] and r["date"] in {i["date"] for i in out} | set(published_dates(date, 14)):
            recipe = json.loads(r["recipe_json"])
            recipes.append({"date": r["date"], "name": r["name"], "hash": r["recipe_hash"], "fields": check.recipe_fields(recipe)})
    names = [r[0] for r in conn.execute("SELECT DISTINCT name FROM themes_used WHERE source='new'")]
    month = (datetime.strptime(date, "%Y-%m-%d") - timedelta(days=30)).strftime("%Y-%m-%d")
    presets = [r[0] for r in conn.execute("SELECT DISTINCT name FROM themes_used WHERE source='preset' AND date>=? AND date<?", (month, date))]
    return {"issues": out, "recipes": recipes, "theme_names": names, "presets_used_30d": presets}


def related_past(conn, date: str, article_id: str, days: int = 30, need: int = 2) -> list:
    """Earlier stories (last 30 days) sharing 2 or more names with this one: follow-ups can say "as we reported on…"."""
    mine = {r[0] for r in conn.execute("SELECT name FROM story_entities WHERE article_id=?", (article_id,))}
    if len(mine) < need:
        return []
    out = []
    for d in published_dates(date, days):
        for s in _issue_stories(d):
            uid = s.get("uid")
            if uid == article_id:
                continue
            theirs = {r[0] for r in conn.execute("SELECT name FROM story_entities WHERE article_id=?", (uid,))}
            shared = mine & theirs
            if len(shared) >= need:
                out.append({"date": d, "headline": s.get("t", ""), "shared": sorted(shared)[:4]})
    return out[:5]

# ---------------------------------------------------------------- the brand block, read from the site itself


def brand(public=None) -> dict:
    """Section colours (dark and light), the weekday edition colours and the site's background and text, read from
    public/styles.css and public/js/data.template.js, the source of truth."""
    pub = Path(public or dk.public_dir())
    css = (pub / "styles.css").read_text()
    tpl = (pub / "js" / "data.template.js").read_text()
    root = css[css.index(":root{"):css.index("}", css.index(":root{"))]
    dark_at = css.index(':root[data-theme="dark"]{')
    dark = css[dark_at:css.index("}", dark_at)]
    var = lambda block, name: re.search(rf"--{re.escape(name)}:\s*(#[0-9a-fA-F]{{6}})", block).group(1).upper()
    names = {"AI": "c-ai", "Technology": "c-tech", "Business": "c-biz", "Founders": "c-found", "Launches": "c-launch", "Geopolitics": "c-geo", "Back page": "ink-2"}
    sections = {k: {"dark": var(dark, v), "light": var(root, v)} for k, v in names.items()}
    days = re.findall(r'\{day:"(\w+)",name:"[^"]*",short:"[^"]*",hue:"(#[0-9a-fA-F]{6})"', tpl)
    weekday = {d: h.upper() for d, h in days}
    site = {"dark": {"bg": var(dark, "page"), "ink": var(dark, "ink"), "mute": var(dark, "muted")},
            "light": {"bg": var(root, "page"), "ink": var(root, "ink"), "mute": var(root, "muted")}}
    return {"sections": sections, "weekday": weekday, "site": site}


def front_colour(b: dict, date: str) -> str:
    return b["weekday"].get(datetime.strptime(date, "%Y-%m-%d").strftime("%A"), "#5A4FA6")
