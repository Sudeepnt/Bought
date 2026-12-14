"""Build an issue-level video edition from a frozen newspaper and three timelines.

The output is a separate copy. Article IDs and Listen chapter IDs stay stable.
No live publisher, client credentials, schedule or network access is involved.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import date
import json
import math
from pathlib import Path
import shutil
import subprocess

VIDEO_COUNT = 3
CHAPTER_COUNT = 10
STORY_COUNT = 50


def check_issue(page):
    stories, videos = page["stories"], page["videos"]
    lookup = {s["uid"]: s for s in stories}
    if len(stories) != STORY_COUNT or len(lookup) != STORY_COUNT:
        raise ValueError("Expected 50 distinct articles")
    if any(not s["uid"] or s["id"] != i or not s["t"].strip() or
           not (s.get("dek") or any(s.get("body", []))) or not s["src"][1]
           for i, s in enumerate(stories)):
        raise ValueError("Each article needs a stable ID, readable text and a source")
    if page.get("clips") or any(s.get("video") or s.get("reel") for s in stories):
        raise ValueError("Roundup issues cannot also contain single-story videos")
    if len(videos) != VIDEO_COUNT or len({v["video"] for v in videos}) != VIDEO_COUNT:
        raise ValueError("Expected three distinct videos")
    seen = set()
    for video in videos:
        chapters = video["chapters"]
        duration = video["duration_s"]
        if not video["title"].strip() or not video["video"] or not math.isfinite(duration) or duration <= 0:
            raise ValueError("Invalid video metadata")
        if len(chapters) != CHAPTER_COUNT:
            raise ValueError("Expected ten chapters in each video")
        previous = -1
        for chapter in chapters:
            uid, start = chapter["id"], chapter["start"]
            if uid not in lookup or uid in seen:
                raise ValueError(f"Unknown or repeated article {uid}")
            if not (0 <= start < duration and previous < start):
                raise ValueError("Chapter starts must increase within the video")
            seen.add(uid)
            previous = start
    podcast = page.get("podcast")
    ranking = page.get("video_ranking")
    if ranking:
        ranked = ranking["stories"]
        if len(ranked) != STORY_COUNT or {s["id"] for s in ranked} != lookup.keys():
            raise ValueError("Video ranking must cover the 50 articles")
        if [s["rank"] for s in ranked] != list(range(1, STORY_COUNT + 1)):
            raise ValueError("Video ranking must be ordered independently of layout")
        if seen != {s["id"] for s in ranked[:30]}:
            raise ValueError("The three Shots must cover exactly the ranked top 30")
    if podcast:
        ids = [c["id"] for c in podcast["chapters"]]
        if len(ids) != len(lookup) or set(ids) != lookup.keys():
            raise ValueError("Listen must cover all 50 articles")
    return lookup.keys() - seen


def assemble(original, videos):
    page = deepcopy(original)
    page["videos"] = deepcopy(videos)
    page["clips"] = []
    page["stats"] = {**(page.get("stats") or {}), "videos": len(videos)}
    for story in page["stories"]:
        if story.get("picture") in {story.get("poster"), story.get("reel_poster")}:
            story["picture"] = None
        for key in ("video", "poster", "reel", "reel_poster", "cc"):
            story.pop(key, None)
        story.update(media="pic" if story.get("picture") else "none", len=0, share=False)
    check_issue(page)
    return page


def probe(path):
    meta = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)
    ]))
    streams = {s["codec_type"]: s for s in meta["streams"]}
    video, audio = streams["video"], streams["audio"]
    duration = float(video["duration"])
    if video["width"] * 16 != video["height"] * 9 or abs(duration - float(audio["duration"])) > .1:
        raise ValueError(f"Check portrait format and audio sync in {path.name}")
    return duration


def build(source: Path, parts: list[Path], root: Path):
    """Write a private review tree only. Each timeline has sibling MP4 and JPG files."""
    original = json.loads(source.read_text())
    day = date.fromisoformat(original["issue"]).isoformat()
    rel = Path("issues") / day
    dest = root / rel
    if dest.resolve() == source.resolve().parent or root.resolve() == Path(__file__).resolve().parents[1] / "public":
        raise ValueError("Choose a separate preview directory")
    videos, files = [], []
    articles = {s["uid"]: s for s in original["stories"]}
    for path in parts:
        timeline = json.loads(path.read_text())
        mp4, poster = path.with_suffix(".mp4"), path.with_suffix(".jpg")
        duration = probe(mp4)
        if abs(duration - timeline["duration"]) > .1:
            raise ValueError(f"Timeline does not match {mp4.name}")
        chapters = []
        for chunk in timeline["chunks"]:
            if chunk.get("slug") == "intro":
                continue
            uid = chunk["uid"]
            if uid not in articles or articles[uid]["t"] != chunk["headline"]:
                raise ValueError(f"Timeline does not match the issue at {uid}")
            chapters.append({"id": uid, "start": round(chunk["start"], 3)})
        files.extend([mp4, poster])
        videos.append(dict(title=timeline["title"], video=str(rel / mp4.name),
                           poster=str(rel / poster.name), duration_s=duration, chapters=chapters))
    page = assemble(original, videos)
    if page.get("podcast"):
        audio = source.with_name("podcast.mp3")
        files.append(audio)
        page["podcast"]["audio_url"] = str(rel / audio.name)
    dest.mkdir(parents=True, exist_ok=True)
    for file in files:
        shutil.copyfile(file, dest / file.name)
    (dest / "issue.json").write_text(json.dumps(page, ensure_ascii=False, indent=1))
    index = dict(latest=day, dates=[day], issue_numbers={day: page["issue_number"]})
    (root / "issues/index.json").write_text(json.dumps(index))
    return page


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("issue", type=Path)
    parser.add_argument("parts", type=Path, nargs=VIDEO_COUNT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = build(args.issue, args.parts, args.output)
    print(f'{result["issue"]} · {len(result["videos"])} roundups · {len(check_issue(result))} additional articles')
