"""Publish: turn a finished issue into what the site reads. Plain rules only; the same feed always gives the same page.

  out/issues/<date>/feed.json + media/   ->   public/issues/<date>/issue.json + media/ (+ podcast.mp3, translations/)
                                              public/issues/index.json   every published date, newest first
                                              public/s/<id>/             link-preview pages for stories with a video

Story videos are explainers (pipeline/explainer/): out/issues/<date>/explainers/<id>/{16x9,9x16}.mp4|.jpg, captions.vtt, plan.json.
With R2 configured (pipeline/r2.py) they go to Cloudflare R2 at issues/<date>/explainers/<id>/, the podcast to issues/<date>/media/,
and the issue points readers at R2_PUBLIC_URL. Share cards and the JSON stay on the site. The paper's video spots
play the 16:9 file, the clips rail the 9:16 one. A story the desk held is published without its video.

Card pictures are verified and copied into the issue's images folder. Their
original URLs and article links are retained; failed images become text stories.
The private reference library keeps the source context (pipeline/imagelib.py).

Safe to rerun at any time: the issue's numbers are kept from the first publish, and files that did not change are not copied again.
"""
from __future__ import annotations

import hashlib
from copy import deepcopy
import json
import logging
import os
import re
import shutil
from pathlib import Path

from .. import imagelib
from . import links as outlinks

log = logging.getLogger(__name__)
PKG = Path(__file__).resolve().parents[1]
ROOT = PKG.parent
PUBLIC = Path(os.environ.get("BOUGHT_PUBLIC") or ROOT / "public")
OUT = Path(os.environ.get("BOUGHT_OUT") or PKG / "out")
FIRST_PUBLIC_ISSUE = "2026-12-06"
FIVE_VIDEO_ISSUE = "2026-12-10"


def newspaper_video_count(date: str) -> int:
    """Keep historical editions' contract; five landscape stories from 10 December."""
    return 5 if date >= FIVE_VIDEO_ISSUE else 10


def public_issue_numbers(public: Path, date: str) -> dict:
    """Launch numbering excludes demo editions and stays stable when an issue is republished."""
    index = public / "issues" / "index.json"
    numbers = dict(json.loads(index.read_text()).get("issue_numbers") or {}) if index.exists() else {}
    numbers = {day: int(number) for day, number in numbers.items() if day >= FIRST_PUBLIC_ISSUE}
    for path in sorted((public / "issues").glob("*/issue.json")):
        day = path.parent.name
        if day < FIRST_PUBLIC_ISSUE or day in numbers:
            continue
        saved = json.loads(path.read_text()).get("issue_number")
        numbers[day] = int(saved) if saved else max(numbers.values(), default=0) + 1
    if date >= FIRST_PUBLIC_ISSUE and date not in numbers:
        numbers[date] = max(numbers.values(), default=0) + 1
    return numbers

SECTIONS = {"AI": "AI", "Technology": "Technology", "Tech business": "Business", "Founders & startups": "Founders",
            "Product launches": "Launches", "Tech geopolitics": "Geopolitics"}
ORDER = ("AI", "Technology", "Business", "Founders", "Launches", "Geopolitics")
KICKERS = (("IPO", r"\bIPOs?\b"), ("Funding", r"\b(raise[sd]?|raising|funding|series [a-f]|valuation|seed round)\b"),
           ("Earnings", r"\b(earnings|q[1-4] revenue|quarterly|revenue|profit|forecast)\b"), ("Deals", r"\b(acquir\w+|acquisition|merger|takeover|in talks)\b"),
           ("Jobs", r"\b(layoffs?|job cuts|hiring|cuts? [\w ]{0,12}team|closing its)\b"), ("Security", r"\b(hack\w*|breach\w*|cyber\w*|vulnerab\w+|malware|proxies|zero-day)\b"),
           ("Chips", r"\b(chips?|chipmakers?|semiconductors?|GPUs?|NAND|TSMC|Nvidia)\b"), ("Data centres", r"\bdata cent(er|re)s?\b"),
           ("Export controls", r"\b(export (curbs|controls?|bans?)|sanctions?|tariffs?)\b"), ("Courts", r"\b(court|judge|lawsuit|sued|ruling)\b"),
           ("Regulation", r"\b(regulat\w+|antitrust|ban(s|ned)?|Congress|midterms?)\b"), ("Launch", r"\b(launch\w*|unveil\w*|introduc\w+|releases?|previews?|announc\w+)\b"),
           ("Models", r"\b(LLMs?|models?|OpenAI|Anthropic|DeepSeek|Gemini)\b"))
NUMBER = re.compile(r"[$£€]\s?\d[\d,.]*\s?(?:trillion|billion|million|[TBMK]\b)?\+?|\b\d+(?:\.\d+)?%", re.I)
POLL = ("How much does this story matter to your work?", ["A lot", "A little", "Not at all"])
PULSE = "Which story matters most to your work today?"


def clean_headline(text: str, source: str = "") -> str:
    """Remove the reporter credit Techmeme adds. 'Sources: X' becomes 'X, sources say', so a report still reads as a report."""
    t = " ".join(str(text or "").split()).strip()
    t = re.sub(r"\s*\([^()]*/[^()]*\)$", "", t)
    if source == "Techmeme":                          # "(Financial Times)", "(XBOX Wire)": the outlet alone
        t = re.sub(r"\s*\([A-Z][^()]{1,40}\)$", "", t)
    t = t.rstrip(" .")
    m = re.match(r"^(Sources?):\s*(.+)$", t)
    if m:
        t = f"{m[2]}, {'sources say' if m[1] == 'Sources' else 'a source says'}"
    return t


def clean_summary(summary: str, headline: str) -> str:
    """The summary, without feed boilerplate or a repeat of the headline. Empty when nothing useful is left."""
    s = " ".join(str(summary or "").split()).strip()
    if s.startswith(("Article URL:", "Comments URL:")):
        return ""
    start = re.sub(r"\s*\([^()]*\)$", "", " ".join(str(headline or "").split()))[:40]
    at = s.find(start) if len(start) >= 12 else -1
    if at != -1 and at < 90:                          # "Tess Owen / Wired: <the headline> — the rest"
        dash = s.find(" — ", at)
        s = s[dash + 3:].strip() if dash != -1 else ""
    return s if len(s) >= 25 else ""


def split_sentences(text: str) -> list:
    parts = [x.strip() for x in re.split(r"(?<![A-Z]\.)(?<=[.!?])\s+(?=[A-Z“\"'])", text) if x.strip()]   # "T. Rowe Price" is not the end of a sentence
    while len(parts) > 1 and len(parts[0]) < 40:      # too short to stand alone as the summary line
        parts[:2] = [parts[0] + " " + parts[1]]
    return parts


def captions(script: str, size: int = 78) -> list:
    """The spoken script in caption-sized pieces, breaking at sentence ends first and between words otherwise."""
    pieces = []
    for sentence in re.split(r"(?<=[.!?…])\s+", " ".join(str(script or "").split())):
        line = ""
        for word in sentence.split():
            if line and len(line) + 1 + len(word) > size:
                pieces.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        if line:
            pieces.append(line)
    return pieces


def kicker(headline: str, section: str) -> str:
    for label, pattern in KICKERS:
        if re.search(pattern, headline, re.I):
            return label
    return section


def short_label(text: str, limit: int) -> str:
    text = text.rstrip(" .")
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:—-") + "…"


def sentence(text: str) -> str:
    return text if text.endswith(("…", ".", "!", "?")) else text + "."


def _seed(*parts) -> int:
    return int(hashlib.sha1("\x1f".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def _counts(key: str, n: int, low: int, high: int) -> list:
    """Sample counts for polls and reactions until there is a server to count them: the same story always gets the same numbers."""
    return [low + _seed(key, i) % (high - low) for i in range(n)]


def unique_items(feed: dict) -> list:
    """The stories, best first. The feed lists its top stories twice (prime and glance), so each is taken once."""
    seen, out = set(), []
    for slot in ("prime", "cards", "glance"):
        for item in feed.get(slot, []):
            if item["id"] not in seen:
                seen.add(item["id"])
                out.append(item)
    return out


def podcast_feed(feed: dict) -> dict:
    """The cleaned stories in the shape podcast.py and translate.py read, so listeners and translators get the same words as readers."""
    items = [{"id": i["id"], "headline": clean_headline(i["headline"], i.get("source", "")), "summary": clean_summary(i.get("summary"), i["headline"]),
              "category": SECTIONS.get(i["category"], i["category"]), "source": i.get("source", "")} for i in unique_items(feed)]
    return {"generated_at": feed.get("generated_at", ""), "prime": items, "cards": [], "glance": []}


def lay_out_editor(items: list) -> list:
    """The editor's placement (pipeline/editorial/): their lead and three tops, then each section in their rank. Sizes
    follow the same template rules as lay_out: xl first, m the next two, s the rest, b the last two of a full section."""
    ed = lambda i: i["editor"]
    lead = [i for i in items if ed(i)["front"] == "lead"][:1]
    tops = sorted((i for i in items if ed(i)["front"] == "top"), key=lambda i: ed(i)["rank"])[:3]
    stories = [(i, "lead") for i in lead] + [(i, "top") for i in tops]
    placed = {i["id"] for i, _ in stories}
    for name in ORDER:
        group = sorted((i for i in items if i["id"] not in placed and ed(i)["section"] == name), key=lambda i: ed(i)["rank"])
        for n, item in enumerate(group):
            brief = len(group) >= 5 and n >= len(group) - 2 and not item.get("video_url")
            stories.append((item, "b" if brief else "xl" if n == 0 else "m" if n < 3 else "s"))
    known = {i["id"] for i, _ in stories}
    stories += [(i, "s") for i in items if i["id"] not in known]
    return stories


def lay_out(feed: dict) -> list:
    """One entry per story: lead first, then the three top stories, then each section. Sizes follow the paper's template.
    With an accepted editor file (feed["editor_layout"]) the editor's placement is used instead."""
    items = unique_items(feed)
    if feed.get("editor_layout") and items and all(i.get("editor") for i in items):
        return lay_out_editor(items)
    rich = lambda i: 2 if i.get("video_url") else 1 if i.get("image_url") else 0
    lead = next((i for i in items if i.get("video_url")), items[0] if items else None)
    rest = [i for i in items if i is not lead]
    tops = sorted(rest, key=lambda i: -rich(i))[:3]
    tops = [i for i in rest if any(i is t for t in tops)]
    stories = [(lead, "lead")] + [(i, "top") for i in tops] if lead else []
    left = [i for i in rest if not any(i is t for t in tops)]
    for name in ORDER:
        group = sorted([i for i in left if SECTIONS.get(i["category"]) == name], key=lambda i: -rich(i))
        for n, item in enumerate(group):
            # the last two of a full section run as "In brief" headlines; a story with a video never does
            brief = len(group) >= 5 and n >= len(group) - 2 and not item.get("video_url")
            stories.append((item, "b" if brief else "xl" if n == 0 else "m" if n < 3 else "s"))
    known = {i["id"] for i, _ in stories}
    stories += [(i, "s") for i in left if i["id"] not in known]        # a section we do not know still gets printed
    return stories


def story_entry(index: int, item: dict, size: str, picture) -> dict:
    if item.get("editor"):
        return editor_entry(index, item, size, picture)
    section = SECTIONS.get(item["category"], "Technology")
    title = clean_headline(item["headline"], item.get("source", ""))
    summary = clean_summary(item.get("summary"), item["headline"])
    parts = split_sentences(summary)
    video = item.get("video_url")
    length = float(item.get("duration_s") or 0)
    media = "none"
    if video:
        media = "auto" if size in ("lead", "xl") or (size == "m" and index % 2) else "thumb"
    elif picture:
        media = "pic"
    return {"id": index, "uid": item["id"], "cat": section, "sz": size, "media": media, "len": round(length, 2), "min": max(1, round(length / 60)),
            "kick": kicker(title, section), "t": title, "dek": parts[0] if parts else "", "gist": parts[1:4] if len(parts) > 2 else [],
            "body": [" ".join(parts[1:])] if len(parts) == 2 else [], "why": "", "src": [item.get("outlet") or item.get("source", ""), item.get("link", "")], "picture": picture,
            "credit": item.get("image_credit") or item.get("source", "")}


def editor_entry(index: int, item: dict, size: str, picture) -> dict:
    """The same entry, written by the editor (checked at import: own words, every fact in the source, plain text)."""
    ed = item["editor"]
    section = ed["section"] if ed["section"] in ORDER else SECTIONS.get(item["category"], "Technology")
    video = item.get("video_url")
    length = float(item.get("duration_s") or 0)
    media = "none"
    if video:
        media = "auto" if size in ("lead", "xl") or (size == "m" and index % 2) else "thumb"
    elif picture:
        media = "pic"
    credit = (ed.get("card_image") or {}).get("credit") or item.get("image_credit") or item.get("source", "")
    return {"id": index, "uid": item["id"], "cat": section, "sz": size, "media": media, "len": round(length, 2), "min": max(1, round(length / 60)),
            "kick": ed.get("kick") or kicker(ed["t"], section), "t": ed["t"], "dek": ed.get("dek", ""), "gist": list(ed.get("gist") or []),
            "body": list(ed.get("body") or []), "why": ed.get("why", ""), "src": [item.get("outlet") or item.get("source", ""), item.get("link", "")], "picture": picture, "credit": credit}


def language_ok(items: list, translated: dict, need: float = 0.9) -> bool:
    """A language goes out only if its headlines keep their numbers and are not just the English again. A plain check, not a judge of style."""
    digits = lambda t: set(re.findall(r"\d+", t.replace(",", "")))
    words = lambda t: set(re.findall(r"[a-z]{3,}", t.lower()))
    numbers = kept = copied = total = 0
    for item in items:
        tr = (translated.get(item["id"]) or {}).get("headline", "")
        if not tr:
            continue
        english = clean_headline(item["headline"], item.get("source", ""))
        total += 1
        if digits(english):
            numbers += 1
            kept += digits(english) <= digits(tr)
        if words(english) and len(words(english) & words(tr)) / len(words(english)) > 0.7:
            copied += 1
    if not total or copied / total > 1 - need:
        return False
    return not numbers or kept / numbers >= need


def originals(base: Path, feed: dict) -> dict:
    """{story id: the source's picture}. The frozen list (issue.json) still has it for a story whose feed entry now
    carries its explainer's poster; a publisher whose pictures are switched off has none in either."""
    frozen = base / "issue.json"
    lists = ([json.loads(frozen.read_text())] if frozen.exists() else []) + [feed]
    out = {}
    for data in lists:
        for item in unique_items(data):
            url = imagelib.hotlink(item.get("image_url"))
            if url:
                out.setdefault(item["id"], url)
    return out


def newspaper_feed(date: str, feed: dict, base: Path) -> dict:
    """Convert surplus landscape assignments to source-image stories in a private copy.

    Frozen editorial order chooses the five retained assignments. Independent
    Clips stay unchanged; neither the frozen input nor existing media is deleted.
    """
    if date < FIVE_VIDEO_ISSUE:
        return feed
    feed = deepcopy(feed)
    wide = [item['id'] for item in unique_items(feed) if item.get('video_url')]
    surplus = set(wide[newspaper_video_count(date):])
    if not surplus:
        return feed
    # Reject invalid overlapping Clips instead of hiding an assignment mistake.
    clip_ids(feed)
    pictures = originals(base, feed)
    for slot in ('prime', 'cards', 'glance'):
        for item in feed.get(slot, []):
            if item['id'] not in surplus:
                continue
            picture = pictures.get(item['id'])
            if picture in {imagelib.hotlink(item.get('poster_url')), imagelib.hotlink(item.get('reel_poster_url'))}:
                picture = None
            for key in ('video_url', 'poster_url', 'reel_url', 'reel_poster_url',
                        'captions_url', 'plan_url', 'explainer', 'duration_s'):
                item.pop(key, None)
            item['image_url'] = picture
    if 'videos' in feed:
        feed['videos'] = [uid for uid in feed['videos'] if uid not in surplus]
    return feed


def picture_context(date: str, item: dict) -> dict:
    """What the library notes beside a picture: enough to find it again and to know what it shows."""
    headline = clean_headline(item["headline"], item.get("source", ""))
    section = SECTIONS.get(item.get("category"), "Technology")
    return {"issue": date, "article_id": item["id"], "article_url": item.get("link", ""), "source": item.get("source", ""),
            "credit": item.get("image_credit") or item.get("source", ""), "headline": headline,
            "summary": clean_summary(item.get("summary"), item["headline"]), "section": section, "kicker": kicker(headline, section),
            "published_at": item.get("published_at", "")}


def _copy(src: Path, dst: Path) -> None:
    if dst.exists() and dst.stat().st_size == src.stat().st_size and dst.stat().st_mtime >= src.stat().st_mtime:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    shutil.copy2(src, tmp)
    os.replace(tmp, dst)


def _versioned(path: Path, url: str) -> str:
    return f"{url}?v={int(path.stat().st_mtime)}"


def _md5(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _place(src: Path, date: str, target: Path, media, folder: str = "media") -> str:
    """Put one media file where readers will fetch it and return its address (versioned, so a changed file is never served stale).
    media is an R2 client or None: R2 gets the file (skipped when its copy is already identical) and the site's copy is removed;
    without R2 the file is copied into public/ as before. folder: media, or explainers/<story id> for a story's explainer."""
    key = f"issues/{date}/{folder}/{src.name}"
    if media is None:
        _copy(src, target / folder / src.name)
        return _versioned(src, key)
    from .. import r2
    have = media.head(key)
    if not have or have["etag"].strip('"') != _md5(src):
        media.put_file(key, src)
    (target / folder / src.name).unlink(missing_ok=True)
    return _versioned(src, r2.public_url(key))


def held(conn, date: str) -> set:
    """Stories whose explainer the desk held: they go out without a video."""
    try:
        return {r[0] for r in conn.execute("SELECT article_id FROM explainers WHERE issue=? AND decision='hold'", (date,))}
    except Exception:                                  # no explainers table yet
        return set()


def funnel_stats(conn, sources: int, feed: dict) -> dict:
    """The real counts behind the issue, for 'How this issue was made'."""
    count = lambda q, *a: conn.execute(q, a).fetchone()[0]
    read = count("SELECT COUNT(*) FROM articles")
    dupes = count("SELECT COUNT(*) FROM articles WHERE reject_reason LIKE 'duplicate_of%'")
    rules = count("SELECT COUNT(*) FROM articles WHERE reject_reason LIKE 'rules:%'")
    expired = count("SELECT COUNT(*) FROM articles WHERE status='expired'")
    items = unique_items(feed)
    return {"read": read, "sources": sources, "duplicates": dupes, "unique": read - dupes, "on_brief": read - dupes - rules - expired, "off_brief": rules,
            "expired": expired, "published": len(items), "videos": sum(1 for i in items if i.get("video_url") or i.get("reel_url"))}


CLIPS = 6    # legacy issues without an explicit independent Clips selection


def clip_ids(feed: dict) -> list:
    """Independent portrait stories when selected explicitly; legacy fallback otherwise."""
    if "clip_story_ids" in feed:
        selected = feed["clip_story_ids"]
        if not isinstance(selected, list) or any(not isinstance(uid, str) for uid in selected) or len(selected) != len(set(selected)):
            raise ValueError("clip_story_ids must be a list of unique story IDs")
        items = {item["id"]: item for item, _ in lay_out(feed)}
        for uid in selected:
            item = items.get(uid)
            if not item or not item.get("reel_url"):
                raise ValueError(f"Clip story {uid} has no portrait video")
            if item.get("video_url"):
                raise ValueError(f"Clip story {uid} duplicates a newspaper video")
        return selected
    return [item["id"] for item, _ in lay_out(feed) if item.get("video_url")][:CLIPS]


def build_page(date: str, feed: dict, pictures: dict, stats: dict, podcast, translations: list, share: set) -> dict:
    stories = []
    for n, (item, size) in enumerate(lay_out(feed)):
        entry = story_entry(n, item, size, pictures.get(item["id"]))
        geography = (item.get("editor") or {}).get("geography") or item.get("geography")
        if geography:
            entry["geography"] = geography
        if item.get("video_url"):
            entry["video"], entry["poster"] = pictures["video:" + item["id"]]
        if item.get("video_url") or item.get("reel_url"):
            entry["cc"] = captions(item.get("script", ""))
        if "reel:" + item["id"] in pictures:
            entry["reel"], entry["reel_poster"] = pictures["reel:" + item["id"]]
        entry["share"] = item["id"] in share
        stories.append(entry)
    by_size = lambda *sizes: [s for s in stories if s["sz"] in sizes]
    pool = [s for s in stories if s["sz"] != "b"]
    nums, used = [], set()
    for s in stories:
        m = NUMBER.search(s["t"])
        if m and m[0].lower() not in used and len(nums) < 5:
            used.add(m[0].lower())
            value = re.sub(r"\s+", "", m[0]).replace("billion", "B").replace("million", "M").replace("trillion", "T")
            nums.append([re.sub(r"(\d)([bmkt])\b", lambda x: x[1] + x[2].upper(), value), short_label(s["t"], 44), s["id"]])
    polls, rx = {}, {}      # no made-up vote or reaction counts: polls and reactions return when a server counts real ones
    if "clip_story_ids" in feed:
        selected_clip_ids = {s["uid"]: s["id"] for s in stories if s.get("reel")}
        clips = [selected_clip_ids[uid] for uid in clip_ids(feed) if uid in selected_clip_ids]
    else:
        clips = [s["id"] for s in stories if s.get("video")][:CLIPS]
    return {"issue": date, "generated_at": feed.get("generated_at", ""), "stories": stories, "brief": [[s["id"], sentence(short_label(s["t"], 96))] for s in pool[:3]], "nums": nums,
            "clips": clips, "polls": polls, "rx": {str(k): v for k, v in rx.items()},
            "podcast": podcast, "translations": translations, "stats": stats}


class SharePicture:
    """The article's own share picture (og:image), for a story whose feed picture is too small to show: aggregators such as
    Techmeme hand over a 117-pixel thumbnail of the outlet's photo. robots.txt and the per-host delay are respected
    (ingest.LiveFetcher), each page is read once, and a site that refuses us (Bloomberg) simply gives nothing."""

    def __init__(self, cfg):
        self.cfg, self.fetcher = cfg, None

    def __call__(self, link) -> str:
        if not str(link or "").startswith(("https://", "http://")):
            return ""
        try:
            if self.fetcher is None:
                from ..ingest import LiveFetcher
                self.fetcher = LiveFetcher(self.cfg)
            url = imagelib.hotlink(self.fetcher.page_meta(link)[1])
            return "" if re.search(r"logo|favicon|placeholder|default[-_.]", url, re.I) else url    # the site's badge, not the story's photo
        except Exception as e:
            log.warning("share picture not read %s: %s", link, str(e)[:160])
            return ""

    def close(self):
        if self.fetcher is not None:
            self.fetcher.close()


def mend_links(feed: dict, links) -> int:
    """Every story's link goes to the article itself, never an aggregator's list of headlines or an address cut at '?'
    (links.py). A story that moved from Techmeme to the outlet names the outlet. Returns how many links changed."""
    changed = 0
    for item in unique_items(feed):
        link, outlet = links.resolve(item["id"], item.get("link"))
        if item.get("source") == "Techmeme" and not outlet and link != item.get("link"):
            outlet = outlinks.outlet_from_headline(item.get("headline"))
        if link == item.get("link") and not outlet:
            continue
        changed += link != item.get("link")
        for slot in ("prime", "cards", "glance"):          # the top stories are listed twice
            for copy in feed.get(slot, []):
                if copy["id"] == item["id"]:
                    copy["link"] = link
                    if outlet:
                        copy["outlet"] = outlet
    return changed


def publish(cfg, date: str, conn, sources: int, out_root=None, public_root=None, keep=imagelib.keep, build_share=True, site=None, media=None,
            sharp=imagelib.sharp, share_picture=None, source_links=None) -> dict:
    """Write one issue into the site. Returns what was published. media: an R2 client for the videos, posters and podcast (r2.store()).
    A source picture too narrow to show sharply (sharp) is swapped for the article's own share picture when that one is sharp
    (share_picture: link -> picture address), else the story runs without a picture: never a blurry one.
    Every link is mended first (source_links: links.SourceLinks), so "Read the original" opens the article itself."""
    base = Path(out_root or OUT) / "issues" / date
    public = Path(public_root or PUBLIC)
    target = public / "issues" / date
    feed_path = base / "feed.json"
    if not feed_path.exists():
        raise FileNotFoundError(f"no feed for {date}: run the funnel build first")
    feed = newspaper_feed(date, json.loads(feed_path.read_text()), base)
    from ..edition_contract import require_count, require_explanations
    require_count(unique_items(feed), key='id')
    require_explanations([item.get('editor') or {} for item in unique_items(feed)])
    if not unique_items(feed):
        raise ValueError(f"issue {date} has no stories")
    hold = held(conn, date) if conn is not None else set()
    for item in unique_items(feed):
        if item["id"] in hold:
            for k in ("video_url", "poster_url", "reel_url", "reel_poster_url", "captions_url", "plan_url", "explainer"):
                item.pop(k, None)
            item["image_url"] = None if str(item.get("image_url", "")).startswith("explainers/") else item.get("image_url")
    if "clip_story_ids" in feed:
        feed["clip_story_ids"] = [uid for uid in feed["clip_story_ids"] if uid not in hold]
    links = source_links or outlinks.SourceLinks(cfg, conn)
    if mend_links(feed, links):
        log.info("issue %s: links mended to point at the articles themselves", date)
    if links is not source_links:
        links.close()
    page_path = target / "issue.json"
    old = json.loads(page_path.read_text()) if page_path.exists() else {}

    pictures, card_pictures = {}, []
    source_pictures = originals(base, feed)
    finder = share_picture or SharePicture(cfg)
    for item in unique_items(feed):
        card = (item.get("editor") or {}).get("card_image")
        if card is not None:                                  # the editor chose the card's picture
            if card.get("use") == "source" and imagelib.hotlink(card.get("url")):
                source_pictures[item["id"]] = imagelib.hotlink(card["url"])
            elif card.get("use") == "library" and card.get("path") and Path(card["path"]).exists():
                lib = target / "media" / f"lib-{Path(card['path']).name}"
                _copy(Path(card["path"]), lib)
                pictures[item["id"]] = f"issues/{date}/media/{lib.name}"
                source_pictures.pop(item["id"], None)
            else:
                source_pictures.pop(item["id"], None)
        url = source_pictures.get(item["id"])
        kept = bool(url) and keep(url, picture_context(date, item), cfg.user_agent)      # every source picture, with a video or not
        if kept and not item.get("video_url") and not sharp(url):                         # a thumbnail would be a blur in the frame
            better = finder(item.get("link"))
            if better and better != url and keep(better, picture_context(date, item), cfg.user_agent) and sharp(better):
                log.info("picture for %s too small; using the article's own share picture", item["id"])
                url = better
            else:
                log.info("picture for %s too small and no sharper one found; the story runs as text", item["id"])
                kept = False
        (target / "media" / f"{item['id']}.jpg").unlink(missing_ok=True)                 # a copy an earlier publish served
        if item.get("video_url"):
            folder = f"explainers/{item['id']}"
            put = lambda rel: _place(base / rel, date, target, media, folder)
            pictures["video:" + item["id"]] = (put(item["video_url"]), put(item["poster_url"]))
        elif kept:
            pictures[item["id"]] = url
            card_pictures.append({"article_id": item["id"], "picture": url, "article": item.get("link", ""), "credit": item.get("image_credit") or ""})
        if item.get("video_url") or item.get("reel_url"):
            folder = f"explainers/{item['id']}"
            put = lambda rel: _place(base / rel, date, target, media, folder)
            if item.get("reel_url") and (base / item["reel_url"]).exists() and (base / item["reel_poster_url"]).exists():
                pictures["reel:" + item["id"]] = (put(item["reel_url"]), put(item["reel_poster_url"]))
            for extra in ("captions_url", "plan_url"):          # captions and the plan beside the videos, for anyone who checks
                if item.get(extra) and (base / item[extra]).exists():
                    put(item[extra])
    if finder is not share_picture:
        finder.close()

    review_path = base / "rights_review.json"
    if review_path.exists():                          # the legal list covers every publisher picture shown, on cards too
        review = json.loads(review_path.read_text())
        review["card_pictures"] = card_pictures
        review_path.write_text(json.dumps(review, indent=2, ensure_ascii=False) + "\n")

    podcast = None
    mp3, meta = base / "media" / "podcast.mp3", base / "media" / "podcast.json"
    if mp3.exists() and meta.exists():
        info = json.loads(meta.read_text())
        podcast = {"audio_url": _place(mp3, date, target, media), "duration_s": info["duration_s"], "chapters": info["chapters"]}

    translations, refused = [], []
    for path in sorted((base / "translations").glob("*.json")) if (base / "translations").exists() else []:
        if language_ok(unique_items(feed), json.loads(path.read_text())):
            _copy(path, target / "translations" / path.name)
            translations.append(path.stem)
        else:                                         # never show a reader news the translator made up
            (target / "translations" / path.name).unlink(missing_ok=True)
            refused.append(path.stem)
            log.warning("translation %s refused: it fails the number and copy checks", path.stem)

    stats = old.get("stats") or funnel_stats(conn, sources, feed)
    if date >= FIVE_VIDEO_ISSUE:
        stats = {**stats, "videos": sum(bool(i.get("video_url") or i.get("reel_url")) for i in unique_items(feed))}
    share = {i["id"] for i in unique_items(feed) if i.get("video_url")} if build_share else set()
    page = build_page(date, feed, pictures, stats, podcast, translations, share)
    from ..source_images import cache_page
    cache_page(page, target, cfg.user_agent)
    require_count(page['stories'])
    require_explanations(page['stories'])
    numbers = public_issue_numbers(public, date)
    if date in numbers:
        page["issue_number"] = numbers[date]
    if build_share:
        from ..share_pages import issue_pages
        issue_pages(page, base, public, site=site)               # the posters as the funnel made them, wherever readers get them
    write_json(page_path, page)
    for item in unique_items(feed):                   # what ran today can't run again, however it was published
        conn.execute("UPDATE articles SET status='used', reject_reason=? WHERE id=?", (f"issue:{date}", item["id"]))

    dates = sorted({p.parent.name for p in (public / "issues").glob("*/issue.json")}, reverse=True)
    index = public / "issues" / "index.json"
    label = json.loads(index.read_text()).get("publish_label") if index.exists() else None
    write_json(index, {"latest": dates[0], "dates": dates, **({"publish_label": label} if label else {}),
                       **({"issue_numbers": numbers, "first_issue_date": FIRST_PUBLIC_ISSUE} if numbers else {})})
    return {"stories": len(page["stories"]), "videos": sum(1 for s in page["stories"] if s.get("video") or s.get("reel")), "pictures": sum(bool(s.get('picture')) for s in page['stories']), "media": "r2" if media else "site",
            "podcast": bool(podcast), "translations": translations, "translations_refused": refused, "path": str(page_path)}


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def build_audio(cfg, date: str, out_root=None) -> dict:
    """The day's episode: every story read aloud, with chapter marks. Segments are cached, so a rerun carries on where it stopped."""
    from ..podcast import build_podcast
    base = Path(out_root or OUT) / "issues" / date
    return build_podcast(cfg, podcast_feed(json.loads((base / "feed.json").read_text())), base / "media", PKG / "data" / "podcast")


def build_languages(cfg, date: str, out_root=None) -> dict:
    """Headlines and summaries in the picker's languages. Finished languages are cached; a language appears once all of it is done."""
    from ..translate import attach_translations, build_translations
    base = Path(out_root or OUT) / "issues" / date
    feed = podcast_feed(json.loads((base / "feed.json").read_text()))
    cache = PKG / "data" / "translations.json"
    stats = build_translations(cfg, feed, base, cache)
    stats["available"] = attach_translations(cfg, feed, base, cache)
    return stats
