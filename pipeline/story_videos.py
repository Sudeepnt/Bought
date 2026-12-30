"""Deletes the old per-story ("explainer") videos for good: owner's decision, 30 December 2026.

They were made for issues up to 10 December 2026 and are no longer shown. The three daily films (issues/<date>/shot-*) and the
Listen audio (issues/<date>/media/) are something else and are never touched: only folders named explainers/ go.

The server's clock runs this once as a desk job (`python -m pipeline remove-story-videos`) and remembers it in the settings under
DONE. The order matters: Cloudflare R2 first, then this server's copies, then the published pages. So a published page without a
story video means that everything it pointed to is already gone. A run that stops part-way is simply run again.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from .funnel.publish import write_json

DONE = "story_videos_removed"
KIND = "story-videos"                  # the desk job's name
KEY = re.compile(r"^issues/\d{4}-\d{2}-\d{2}/explainers/.+")
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PAGE_FIELDS = ("video", "poster", "reel", "reel_poster", "cc")
FEED_FIELDS = ("video_url", "poster_url", "reel_url", "reel_poster_url", "captions_url", "plan_url", "explainer")
META = re.compile(r'[ \t]*<meta property="og:video[^>]*>\n?')


def _ours(value) -> bool:
    return isinstance(value, str) and bool(re.search(r"(^|/)explainers/", value))


def _days(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if DAY.match(p.name) and p.is_dir()) if folder.is_dir() else []


def _drop(folder: Path, res: dict) -> None:
    if folder.is_symlink():
        folder.unlink()
    elif folder.is_dir():
        files = [p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()]
        res["local_files"] += len(files)
        res["local_bytes"] += sum(p.stat().st_size for p in files)
        shutil.rmtree(folder)


def clean_page(page: dict) -> bool:
    """Take the story videos off one published page. The story, its text and its own picture stay. True when something changed."""
    changed = False
    for story in page.get("stories") or []:
        if not any(_ours(story.get(k)) for k in ("video", "poster", "reel", "reel_poster", "picture")):
            continue
        if story.get("video") or story.get("reel"):
            story["video_removed"] = True              # the all-time total in the footer still counts it (newsroom_stats.py)
        if _ours(story.get("picture")):
            story["picture"] = None                    # it was the video's still
        for k in PAGE_FIELDS:
            story.pop(k, None)
        story["media"] = "pic" if story.get("picture") else "none"
        story["len"], story["share"] = 0, False
        changed = True
    if changed:
        page["clips"] = []
    return changed


def _clean_feed(feed: dict) -> bool:
    changed = False
    for slot in ("prime", "cards", "glance"):
        for item in feed.get(slot) or []:
            if not any(_ours(item.get(k)) for k in (*FEED_FIELDS, "image_url")):
                continue
            for k in FEED_FIELDS:
                item.pop(k, None)
            if _ours(item.get("image_url")):
                item["image_url"] = None
            changed = True
    return changed


def remove(out: Path, public: Path, media, news) -> dict:
    """media: an R2 client (r2.store()) or None. Raises, leaving the pages as they are, when the storage could not be emptied."""
    res = {"r2_files": 0, "r2_bytes": 0, "local_files": 0, "local_bytes": 0, "pages": 0}
    pages = {p / "issue.json": json.loads((p / "issue.json").read_text()) for p in _days(public / "issues") if (p / "issue.json").is_file()}
    for path, page in pages.items():
        if '/explainers/' in json.dumps([page.get("videos"), page.get("podcast")]):
            raise RuntimeError(f"{path.parent.name}: a daily film or the audio is stored with the story videos; nothing was deleted")
    if media is not None:
        found = [f for f in media.list("issues/") if KEY.match(f["key"])]
        for f in found:
            media.delete(f["key"])
        left = [f for f in media.list("issues/") if KEY.match(f["key"])] if found else []
        if left:
            raise RuntimeError(f"{len(left)} story video files are still in R2")
        res["r2_files"], res["r2_bytes"] = len(found), sum(f["size"] for f in found)
    elif any(_ours(s.get(k)) and s[k].startswith("http") for page in pages.values() for s in page.get("stories") or [] for k in ("video", "reel")):
        raise RuntimeError("the videos are in R2, but its keys are not set here")

    for day in _days(out / "issues"):
        _drop(day / "explainers", res)
        _drop(day / "work" / "explainers", res)
        if (public / "issues" / day.name / "issue.json").is_file():      # staged copies of an issue that is already out
            for staged in day.glob("*ready*"):
                if staged.is_dir():
                    _drop(staged / "issues" / day.name / "explainers", res)
    for day in _days(public / "issues"):
        _drop(day / "explainers", res)

    for day in _days(out / "issues"):
        feed_path = day / "feed.json"
        if feed_path.is_file():
            feed = json.loads(feed_path.read_text())
            if _clean_feed(feed):
                write_json(feed_path, feed)
    for page in (public / "s").glob("*/index.html") if (public / "s").is_dir() else ():      # link previews that offered the video
        html = page.read_text(encoding="utf-8")
        if "/explainers/" in html:
            page.write_text(META.sub("", html), encoding="utf-8")
    news.execute("DROP TABLE IF EXISTS explainers")
    news.execute("DROP TABLE IF EXISTS story_media")
    news.commit()
    for path, page in pages.items():
        if clean_page(page):
            write_json(path, page)
            for suffix in (".br", ".gz"):
                path.with_name(path.name + suffix).unlink(missing_ok=True)
            res["pages"] += 1
    return res


def wanted(desk, retry_before: str) -> bool:
    """Not done yet, and not tried in the last hours (retry_before: a stamp)."""
    if desk.execute("SELECT 1 FROM settings WHERE key=?", (DONE,)).fetchone():
        return False
    last = desk.execute("SELECT MAX(started_at) m FROM jobs WHERE kind=?", (KIND,)).fetchone()["m"]
    return not last or last < retry_before


def run(desk, news, out, public, media, now_stamp: str) -> dict:
    res = remove(Path(out), Path(public), media, news)
    desk.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)", (DONE, json.dumps({"at": now_stamp, **res})))
    return res
