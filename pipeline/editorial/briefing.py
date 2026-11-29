"""The export bundle: everything the editor (Claude, in a chat) needs to write the paper file, and nothing it could break.

  bought-briefing-<date>.zip
    briefing.json        the stories with their context, the catalogue, the brand, history, the rules (brief.md)
    paper.schema.json    generated from the briefing: closed vocabulary, real length limits
    check_paper.py       check.py itself plus a main: the same checks the desk runs on import (standard library only)
    contact-sheets/*.jpg one numbered sheet of pictures per Video story, labelled with each picture's id
    FOR-CLAUDE.txt       three lines: read, write, check until OK

"Export in 2 parts" splits the stories evenly; the rest (catalogue, brand, history, rules) is repeated in each part.
Export is refused, with a plain reason, when the briefing would be incomplete.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
import zipfile
from pathlib import Path

from .. import desk as dk
from ..funnel import publish as fp
from . import check, store

HERE = Path(__file__).resolve().parent
FOR_CLAUDE = ("1. Read briefing.json (and look at the contact-sheets if attached).\n"
              "2. Write paper.json in the bought-paper/1 format, valid against paper.schema.json.\n"
              "3. Run: python check_paper.py briefing.json paper.json   Fix everything it reports until it prints OK.\n"
              "Return only paper.json, after OK.\n")
SECTION_IDS = {"AI": "ai", "Technology": "technology", "Business": "business", "Founders": "founders", "Launches": "launches", "Geopolitics": "geopolitics"}
SIZE_RULES = ("xl is the first story of a section, m the next two, s the rest, b the last two of a full section (briefs). "
              "A story with a video is never b. Front-page stories (one lead, three top) are not counted in their section.")


def section_of(category: str) -> str:
    return SECTION_IDS.get(fp.SECTIONS.get(category, category), "technology")


def layout(total: int, sizes: dict) -> dict:
    """The paper's shape for this many stories: each section's size from brief.yaml, and the range the editor may use."""
    front = {"lead": 1, "top": 3}
    rest = max(0, total - sum(front.values()))
    base = sum(sizes.values()) or 1
    sections = []
    for name, size in sizes.items():
        scaled = size * rest / base
        sections.append({"id": SECTION_IDS.get(name, name.lower()), "name": name, "size": size, "min": max(0, math.floor(scaled * 0.6)), "max": math.ceil(scaled * 1.5) + 1})
    return {"sections": sections, "front": front, "sizes": ["lead", "top", "xl", "m", "s", "b"], "rules": SIZE_RULES, "total": total}


def brief_sizes() -> dict:
    """Section sizes from pipeline/brief.yaml (the funnel's own source of truth), in the paper's names."""
    from ..funnel.brief import load_brief
    b = load_brief()
    out = {}
    for name, size in (b.sections or {}).items():
        out[fp.SECTIONS.get(name, name)] = int(size)
    order = ["AI", "Technology", "Business", "Founders", "Launches", "Geopolitics"]
    return {k: out[k] for k in order if k in out} or {"AI": 10, "Technology": 10, "Business": 10, "Founders": 10, "Launches": 5, "Geopolitics": 5}

# ---------------------------------------------------------------- facts and quotes, by plain rules


FACT_NUM = re.compile(r"(?:[$€£₹]\s?)?~?\d[\d,.]*(?:\s?(?:%|percent|per cent|million|billion|trillion|bn|[BMK])\b)?(?:\s?(?:hours?|minutes?|days?|weeks?|months?|years?|seconds?|h|min))?\+?", re.I)
FACT_DATE = re.compile(r"\b(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}(?:,\s*\d{4})?|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?(?:\s+\d{4})?|(?:19|20)\d{2})\b")
QUOTED = re.compile(r"[“\"]([^”\"]{20,320})[”\"]")
SAID_AFTER = re.compile(r"^[,\s]*(?:said|says|told|wrote|added)\s+((?:[A-Z][\w.'-]+\s?){1,4})(?:[^.,]{0,60},\s*((?:[A-Z][\w.'-]+\s?){1,3}))?")
SAID_BEFORE = re.compile(r"((?:[A-Z][\w.'-]+\s){0,3}[A-Z][\w.'-]+)\s+(?:said|says|told \w+|wrote|added)[,:]?\s*$")


def facts_of(text: str, names: list) -> dict:
    nums = []
    for m in FACT_NUM.finditer(text):
        v = m.group(0).strip(" ,.")
        if re.fullmatch(r"(19|20)\d{2}", v) or not re.search(r"\d", v):
            continue
        if v not in nums:
            nums.append(v)
    dates = []
    for m in FACT_DATE.finditer(text):
        if m.group(0) not in dates:
            dates.append(m.group(0))
    return {"numbers": nums[:30], "dates": dates[:15], "names": [n for n, k in names if k == "person"][:12], "orgs": [n for n, k in names if k == "company"][:12]}


def quote_candidates(text: str, source: str, most: int = 5) -> list:
    """Exact words from the source, each with who said them when the sentence says so. Quotes first, then sentences that
    carry a number (for a source card). Every text is a slice of the excerpt, so it is word for word by construction."""
    out = []
    for m in QUOTED.finditer(text):
        q = m.group(1).strip()
        after = SAID_AFTER.search(text[m.end():m.end() + 80])
        before = SAID_BEFORE.search(text[max(0, m.start() - 80):m.start()])
        speaker = (after.group(1) if after else before.group(1) if before else "").strip().rstrip(".")
        if after and (speaker.endswith(("'s", "’s")) or speaker.split()[0] in ("the", "The")) and after.group(2):
            speaker = after.group(2).strip().rstrip(".")       # "said Acme's operations head, Tom Becker": Tom Becker
        out.append({"text": q, "speaker": speaker or source})
        if len(out) >= most:
            break
    if len(out) < 2:
        for sent in re.split(r"(?<=[.!?])\s+", text):
            s = sent.strip()
            if 50 <= len(s) <= 260 and re.search(r"\d", s) and not any(s in o["text"] or o["text"] in s for o in out):
                out.append({"text": s, "speaker": source})
            if len(out) >= max(2, most // 2):
                break
    return [{"id": f"q{i}", **q} for i, q in enumerate(out, 1)]

# ---------------------------------------------------------------- the catalogue


def catalogue(cfg) -> dict:
    """The real library, compact: what exists, so every id the editor writes is one of these."""
    from ..explainer import images, library, voice
    cat = library.catalogue()
    return {
        "drawings": [{"id": o["id"], "family": o["family"], "tags": o["tags"][:6], "parts": sorted(o["parts"])} for o in cat["objects"]],
        "templates": [{"id": t["id"], "summary": t["summary"], "fields": t["fields"], "required": t["required"]} for t in cat["templates"]],
        "presets": [{"id": t["id"], "name": t["name"], "description": t["description"]} for t in cat["themes"]],
        "theme_kit": cat["kit"],
        "portraits": [{"id": p["slug"], "name": p["name"], "aliases": p.get("aliases", [])} for p in cat["portraits"]],
        "library_images": [{"id": m["id"], "about": m["about"], "tags": m.get("tags", []), "license": m["license"], "credit": m.get("credit", "")} for m in images.all_images()],
        "music": list(voice.MOODS),
        "media": cat.get("media", {}),
    }


def config_block(cfg) -> dict:
    return {"explainer_source_images": bool(cfg.explainer_source_images), "video_seconds": list(cfg.editorial_video_seconds), "scenes": list(cfg.editorial_scenes),
            "mix": cfg.editorial_mix, "min_seconds": cfg.editorial_min_seconds, "words_per_second": cfg.editorial_words_per_second, "video_max": cfg.funnel_video_count}

# ---------------------------------------------------------------- the briefing


def sha_of(briefing: dict) -> str:
    body = {k: v for k, v in briefing.items() if k not in ("sha", "accepted_shas")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def story_block(news, aid: str, date: str, videos: set) -> dict:
    a = news.execute("SELECT * FROM articles WHERE id=?", (aid,)).fetchone()
    ctx = news.execute("SELECT * FROM story_context WHERE article_id=?", (aid,)).fetchone()
    excerpt = ctx["excerpt"] if ctx else ""
    names = [(r["name"], r["kind"], r["note"], r["portrait_id"]) for r in news.execute(
        "SELECT e.* FROM story_entities s JOIN entities e ON e.name=s.name WHERE s.article_id=? ORDER BY e.seen DESC", (aid,))]
    title = a["title"]
    summary = fp.clean_summary(a["summary"], title)
    from .. import signals as sig
    also = [r[0] for r in news.execute("SELECT DISTINCT source FROM articles WHERE reject_reason=? AND source!=?", (f"duplicate_of:{aid}", a["source"]))]
    also = list(dict.fromkeys(also + sig.also_covered_by(news, aid)))
    keys = a.keys()
    tr = news.execute("SELECT url, type, language FROM transcripts WHERE article_id=?", (aid,)).fetchone() \
        if news.execute("SELECT 1 FROM sqlite_master WHERE name='transcripts'").fetchone() else None
    imgs = [{"id": r["id"], "alt": r["alt"], "caption": r["caption"], "credit": r["credit"] or a["source"], "w": r["w"] or 0, "h": r["h"] or 0, "license_status": r["license_status"]}
            for r in news.execute("SELECT * FROM story_images WHERE article_id=? ORDER BY id", (aid,))]
    text = excerpt or summary
    return {
        "id": aid,
        "source": {"name": a["source"], "url": a["canonical_url"], "published_at": a["published_at"]},
        "also_covered_by": also,
        "origin": a["origin"] if "origin" in keys else "newsroom",
        "confidence": a["confidence"] if "confidence" in keys else "reported",       # set by code: confirmed | reported | developing
        "first_seen_at": (a["first_seen_at"] if "first_seen_at" in keys else None) or a["fetched_at"],
        "sightings": sig.sightings_of(news, aid),
        "trend": sig.trend_for(news, aid) if news.execute("SELECT 1 FROM sqlite_master WHERE name='clusters'").fetchone() else None,
        "podcast_transcript": ({"url": tr["url"], "type": tr["type"], "language": tr["language"], "note": "private context: never quote or publish it"} if tr else None),
        "section_hint": fp.SECTIONS.get(a["category"], a["category"]),
        "title_original": title,
        "summary": summary,
        "text_excerpt": excerpt,
        "thin": bool(ctx["thin"]) if ctx else True,
        "facts": facts_of(f"{title}. {text}", [(n, k) for n, k, _, _ in names]),
        "quote_candidates": quote_candidates(excerpt, a["source"]) if excerpt else [],
        "entities": [{"name": n, "kind": k, "note": note, "portrait_id": pid} for n, k, note, pid in names],
        "related_past": [{"date": r["date"], "headline": r["headline"]} for r in store.related_past(news, date, aid)],
        "images": imgs,
        "video": aid in videos,
    }


def build(news, cfg, date: str, ids: list, videos: set, part=(1, 1), papers: dict = None, cat: dict = None, hist: dict = None) -> dict:
    """One briefing (or one part of it). ids: the final list in order; videos: the stories the owner chose for a video."""
    store.migrate(news)
    b = store.brand()
    sizes = brief_sizes()
    lay = layout(len(ids), sizes)
    lay["video_max"] = cfg.funnel_video_count
    index, of = part
    chunk = [ids[i] for i in range(len(ids)) if i * of // max(1, len(ids)) == index - 1] if of > 1 else list(ids)
    instructions = (HERE / "brief.md").read_text()
    if of > 1:
        instructions += (f"\n\nThis is part {index} of {of}: write paper.json for ONLY the {len(chunk)} stories in this file. The other part holds the rest; "
                         "the desk merges both files, so the front page and section counts are checked after the merge (choose `front` and `rank` as if for the whole paper).")
    briefing = {
        "format": check.BRIEFING, "date": date, "part": {"index": index, "of": of},
        "instructions": instructions,
        "brand": {"sections": {k: v for k, v in b["sections"].items()}, "front": store.front_colour(b, date), "site": b["site"]},
        "paper_layout": lay,
        "catalogue": cat or catalogue(cfg),
        "config": config_block(cfg),
        "history": hist if hist is not None else store.history(news, date, papers),
        "stories": [story_block(news, aid, date, videos) for aid in chunk],
    }
    briefing["sha"] = sha_of(briefing)
    return briefing


def blockers(news, cfg, date: str, ids: list, videos: set) -> list:
    """Why an export would be incomplete. Empty: it can go."""
    store.migrate(news)
    out = []
    if not ids:
        return ["there is no finalized list for this issue"]
    if len(videos) > cfg.funnel_video_count:
        out.append(f"{len(videos)} stories are marked Video; the most is {cfg.funnel_video_count}")
    lay = layout(len(ids), brief_sizes())
    counts = {}
    for aid in ids:
        a = news.execute("SELECT category FROM articles WHERE id=?", (aid,)).fetchone()
        if a:
            counts[section_of(a["category"])] = counts.get(section_of(a["category"]), 0) + 1
    for sec in lay["sections"]:
        n = counts.get(sec["id"], 0)
        if n < sec["min"] or n > sec["max"] + lay["front"]["lead"] + lay["front"]["top"]:
            out.append(f"{sec['name']} has {n} stories in the list; it needs {sec['min']} to {sec['max']} (plus up to 4 on the front page). Go back to review and change the list")
    missing = [aid for aid in ids if not news.execute("SELECT 1 FROM story_context WHERE article_id=?", (aid,)).fetchone()]
    if missing:
        out.append(f"the article text of {len(missing)} stories has not been fetched yet: click \"Fetch article text\" and wait for it to finish")
    for aid in videos:
        ctx = news.execute("SELECT words FROM story_context WHERE article_id=?", (aid,)).fetchone()
        a = news.execute("SELECT title, summary FROM articles WHERE id=?", (aid,)).fetchone()
        if ctx is not None and a and not ctx["words"] and len(fp.clean_summary(a["summary"], a["title"])) < 60:
            out.append(f"the Video story \"{fp.clean_headline(a['title'])[:70]}\" has no usable text (its page gave none and there is no summary): untick Video for it")
    return out

# ---------------------------------------------------------------- the files


def checker_source() -> str:
    body = (HERE / "check.py").read_text()
    return ("# check_paper.py: generated by the Bought desk at export from pipeline/editorial/check.py (version "
            f"{check.CHECK_VERSION}). The desk's importer runs exactly this code.\n"
            "# Usage: python check_paper.py briefing.json paper.json   (prints OK, or what to fix)\n" + body + '''

if __name__ == "__main__":
    import sys
    if len(sys.argv) != 3:
        print("usage: python check_paper.py briefing.json paper.json")
        sys.exit(2)
    with open(sys.argv[1], encoding="utf-8") as f:
        _briefing = json.load(f)
    try:
        with open(sys.argv[2], encoding="utf-8") as f:
            _paper = json.load(f)
    except ValueError as e:
        print(f"paper.json is not valid JSON: {e}")
        sys.exit(1)
    _report = check(_briefing, _paper)
    print(text_report(_report))
    sys.exit(0 if _report["ok"] else 1)
''')


def contact_sheet(story: dict, news) -> bytes:
    """One JPEG: the story's pictures in a numbered grid, each labelled with its id, size and licence."""
    from PIL import Image, ImageDraw, ImageFont
    rows = [news.execute("SELECT * FROM story_images WHERE id=?", (im["id"],)).fetchone() for im in story["images"]]
    rows = [r for r in rows if r]
    cols, cw, ch, lab = 3, 400, 300, 46
    n = max(1, len(rows))
    sheet = Image.new("RGB", (cols * cw, 56 + math.ceil(n / cols) * (ch + lab)), "#f3eee4")
    d = ImageDraw.Draw(sheet)
    try:
        font, small = ImageFont.load_default(size=20), ImageFont.load_default(size=15)
    except TypeError:
        font = small = ImageFont.load_default()
    d.text((14, 16), f"{story['id']} · {story['title_original'][:90]}", fill="#1d1b18", font=font)
    if not rows:
        d.text((14, 80), "No pictures for this story.", fill="#6f6a61", font=font)
    for i, r in enumerate(rows):
        x, y = (i % cols) * cw, 56 + (i // cols) * (ch + lab)
        cell = Image.new("RGB", (cw - 12, ch - 8), "#ddd6c8")
        try:
            with Image.open(r["thumb_path"]) as t:
                t = t.convert("RGB")
                t.thumbnail((cw - 12, ch - 8))
                cell.paste(t, ((cell.width - t.width) // 2, (cell.height - t.height) // 2))
        except Exception:
            ImageDraw.Draw(cell).text((12, 12), "picture not downloaded", fill="#6f6a61", font=small)
        sheet.paste(cell, (x + 6, y + 4))
        d.text((x + 8, y + ch), f"{i + 1}. {r['id']}  {r['w'] or '?'}×{r['h'] or '?'}  {r['license_status']}", fill="#1d1b18", font=small)
        d.text((x + 8, y + ch + 20), (r["alt"] or r["caption"] or "")[:52], fill="#6f6a61", font=small)
    out = io.BytesIO()
    sheet.save(out, "JPEG", quality=84)
    return out.getvalue()


def bundle_files(briefing: dict, news) -> dict:
    """{name: bytes} for one bundle (one part)."""
    files = {
        "briefing.json": json.dumps(briefing, ensure_ascii=False, indent=1).encode(),
        "paper.schema.json": json.dumps(check.build_schema(briefing), ensure_ascii=False, indent=1).encode(),
        "check_paper.py": checker_source().encode(),
        "FOR-CLAUDE.txt": FOR_CLAUDE.encode(),
    }
    for st in briefing["stories"]:
        if st["video"]:
            files[f"contact-sheets/{st['id']}.jpg"] = contact_sheet(st, news)
    return files


def folder(date: str) -> Path:
    return dk.data_dir() / "editorial" / date


def write_bundle(date: str, parts: list, news) -> Path:
    """Writes the files (unzipped, for the desk's links) and the zip. parts: one briefing, or two for "Export in 2 parts"."""
    base = folder(date)
    base.mkdir(parents=True, exist_ok=True)
    name = f"bought-briefing-{date}{'-2-parts' if len(parts) > 1 else ''}.zip"
    zpath = base / name
    tmp = zpath.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for b in parts:
            prefix = f"part-{b['part']['index']}/" if len(parts) > 1 else ""
            sub = base / ("bundle" if len(parts) == 1 else f"bundle-part-{b['part']['index']}")
            for fname, data in bundle_files(b, news).items():
                z.writestr(prefix + fname, data)
                (sub / fname).parent.mkdir(parents=True, exist_ok=True)
                (sub / fname).write_bytes(data)
    tmp.replace(zpath)
    return zpath
