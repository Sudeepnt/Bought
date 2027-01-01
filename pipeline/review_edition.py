"""Assemble an isolated reviewed newspaper with the normal reader, Shots and Listen.

    python -m pipeline.review_edition PLAN.json --output /private/review

The editorial plan is the only AI-assisted input. Source evidence, existing
rendered category timelines and the normal publisher/podcast software do the
rest. This command never touches the desk, public tree, R2 or release staging.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import json
import math
from pathlib import Path
import re
import shutil
import unicodedata
from zoneinfo import ZoneInfo

from .editorial.currency import require_dollar_labels
from .editorial.source_dates import STRICT_FROM, instant
from .funnel.publish import build_page
from .roundups import probe


def english(text):
    """Reject non-Latin headline scripts; editorial language attestation is also required."""
    return bool(text and text.strip()) and all(
        not c.isalpha() or "LATIN" in unicodedata.name(c, "") for c in text)


def article_text(article):
    return " ".join([article.get("dek", ""), *article.get("body", []), article.get("why", "")]).strip()


def validate_article(article):
    if not isinstance(article, dict) or len(article.get("body", [])) < 2 or len(article_text(article).split()) < 120:
        raise ValueError("Full article detail is required; a short video script is not an article")
    if not (article.get('dek') or '').strip() or not (article.get('why') or '').strip():
        raise ValueError("Every article requires What happened and Why it matters")
    for ref in article.get("references", []):
        if not ref.get("title") or not ref.get("url", "").startswith("https://"):
            raise ValueError("Article references need an HTTPS source")


def review_stats(plan):
    """Keep an attributed intake snapshot distinct from this preview's output."""
    stats = plan.get("intake_stats")
    if stats is None:
        return None
    keys = ("read", "sources", "duplicates", "unique", "on_brief", "off_brief", "expired")
    if any(type(stats.get(k)) is not int or stats[k] < 0 for k in keys):
        raise ValueError("Intake statistics need nonnegative recorded counts")
    if (stats["unique"] != stats["read"] - stats["duplicates"] or
            stats["on_brief"] != stats["unique"] - stats["off_brief"] - stats["expired"]):
        raise ValueError("Intake statistics do not reconcile")
    try:
        snapshot_day = date.fromisoformat(stats.get('snapshot_at', '')[:10])
    except ValueError:
        raise ValueError("Intake statistics need dated source-pool evidence") from None
    issue_day = date.fromisoformat(plan['issue'])
    if (stats.get("scope") != "source_pool" or not stats.get("intake_job") or
            not stats.get("evidence") or not issue_day-timedelta(days=1) <= snapshot_day <= issue_day):
        raise ValueError("Intake statistics need dated source-pool evidence")
    return {**stats, "published": len(plan["stories"]), "videos": len(plan["episodes"])}


def stable_ids(page, previous_order):
    """Adding articles must not move an existing reader's saved read marks."""
    if not previous_order:
        return
    stories = {s['uid']: s for s in page['stories']}
    order = [uid for uid in previous_order if uid in stories]
    order += [s['uid'] for s in page['stories'] if s['uid'] not in order]
    previous = {s['id']: s['uid'] for s in page['stories']}
    numbers = {uid: n for n, uid in enumerate(order)}
    for uid, n in numbers.items():
        stories[uid]['id'] = n
    page['stories'] = [stories[uid] for uid in order]
    for row in page['brief']:
        row[0] = numbers[previous[row[0]]]
    for row in page['nums']:
        row[2] = numbers[previous[row[2]]]
    page['clips'] = [numbers[previous[n]] for n in page['clips']]


def layout_reader_pages(page, items, video_ids, figures=None):
    """Size the visible newspaper independently of chapters in the three films."""
    from .funnel.publish import lay_out_editor, sentence, short_label
    from .front_page import require_complete_sections

    by_uid = {story['uid']: story for story in page['stories']}
    visible = [item for item in items if item['id'] not in video_ids]
    for item, size in lay_out_editor(visible):
        by_uid[item['id']]['sz'] = size
    # A section whose only text story was taken by the front page is empty.
    sections = {s['cat'] for uid, s in by_uid.items()
                if uid not in video_ids and s['sz'] not in ('lead', 'top', 'b')}
    missing = {'AI', 'Technology', 'Business', 'Founders', 'Launches', 'Geopolitics'} - sections
    if missing:
        raise ValueError('Missing visible section lead: ' + ', '.join(sorted(missing)))
    page['brief'] = [[by_uid[item['id']]['id'], sentence(short_label(by_uid[item['id']]['t'], 96))]
                     for item in visible[:3]]
    if figures is not None:
        rows = []
        for entry in figures:
            story = by_uid[entry['uid']]
            figure, label = entry['value'].strip(), entry['context'].strip()
            original = ' '.join([story['t'], story['dek'], *story['body'], story['why']])
            if not figure or not label or not re.search(r'(?<![\w.,])' + re.escape(figure) + r'(?!\w|[.,]\d)', original):
                raise ValueError('Front-page figure missing from the linked story')
            rows.append([figure, label, story['id']])
        page['nums'] = rows
    require_complete_sections(page)


def validate(plan):
    day = date.fromisoformat(plan["issue"])
    if plan.get("language") != "en" or not plan.get("english_reviewed"):
        raise ValueError("An English editorial review is required")
    stories, episodes = plan["stories"], plan["episodes"]
    daily = plan.get('edition_type') == 'daily'
    if daily:
        from .edition_contract import require_count
        require_count(stories, key='id')
        if plan.get('intake_stats') is None:
            raise ValueError('Recorded newsroom statistics are required before daily newspaper creation')
        from .intake_stats import require_recorded_snapshot
        require_recorded_snapshot(plan['intake_stats'])
    chapter_count = 10 if daily else 5
    lookup = {s["id"]: s for s in stories}
    if len(stories) < 15 or len(lookup) != len(stories):
        raise ValueError("This private review needs at least 15 distinct stories")
    if daily and len(stories) < 50:
        raise ValueError('A daily paper needs at least 50 distinct stories')
    review_stats(plan)
    for s in stories:
        if not english(s["title"]) or not s.get("subject") or s["subject"].casefold() not in s["title"].casefold():
            raise ValueError(f"English headline must name its subject: {s['id']}")
        if not s.get("text") or not s.get("geography"):
            raise ValueError("Every story needs readable text and a country/economy tag")
        # The first part of a Chatham news day falls two UTC dates before
        # the issue. The release gate checks the exact rolling 24 hours.
        published = (instant(s["source_date"]).astimezone(ZoneInfo("Pacific/Chatham")).date()
                     if daily and plan["issue"] >= STRICT_FROM
                     else date.fromisoformat(s["source_date"][:10]))
        if not day - timedelta(days=1) <= published <= day:
            raise ValueError("Stale or future original source date")
        if not s["source_url"].startswith("https://") or re.search(r"techmeme.com/\d{6}/p\d+", s["source_url"]):
            raise ValueError("Use the original article URL")
        validate_article(s.get("article"))
    if len(episodes) != 3:
        raise ValueError("Three category Shots are required")
    seen = set()
    for episode in episodes:
        if not english(episode["title"]):
            raise ValueError("Shot title must be English")
        chapters = json.loads(Path(episode["timeline"]).read_text())["chunks"][1:]
        ids = [c.get("id") or c["slug"] for c in chapters]
        if len(ids) != chapter_count or len(set(ids)) != chapter_count or seen.intersection(ids) or not set(ids) <= lookup.keys():
            raise ValueError(f"Each Shot must cover {chapter_count} different known stories")
        if len({c["world_id"] for c in chapters}) < episode.get("distinct_themes", 5):
            raise ValueError("Category theme variation is missing")
        for c, uid in zip(chapters, ids):
            if c["title"] != lookup[uid]["title"]:
                raise ValueError("Video headline differs from the English article headline")
        seen.update(ids)
    if daily:
        from .roundup_selection import require_selection
        require_selection(plan['issue'], [dict(e, chapters=json.loads(Path(e['timeline']).read_text())['chunks'][1:]) for e in episodes], stories)
    if not seen <= lookup.keys():
        raise ValueError("Shots must refer to known readable articles")
    if daily and day.isoformat() >= '2026-12-29':
        text_stories = [s for s in stories if s['id'] not in seen]
        if len(text_stories) < 20:
            raise ValueError('Require at least 20 additional stories outside the videos')
        missing = {'AI', 'Technology', 'Business', 'Founders', 'Launches', 'Geopolitics'} - {s.get('section') for s in text_stories}
        if missing:
            raise ValueError('Text sections need stories not covered by video: ' + ', '.join(sorted(missing)))


def feed_items(stories, video_ids, issue):
    """The publisher's story records in the editor's order, and their pictures. Listen is written from the same records."""
    items, pictures = [], {}
    first_text = next((s['id'] for s in stories if s['id'] not in video_ids), None)
    for n, s in enumerate(stories):
        article = s["article"]
        editor = dict(section=s["section"], front="lead" if (s["id"] == first_text if issue >= "2026-12-29" else n == 0) else "none", rank=n,
                      t=s["title"], dek=article["dek"], gist=article.get("gist", []),
                      body=article["body"], why=article.get("why", ""),
                      geography=[{"label": s["geography"]}])
        items.append(dict(id=s["id"], headline=s["title"], summary=article_text(article),
                          category=s["section"], source=s["publisher"], outlet=s["publisher"],
                          image_credit=s.get("image_credit") or s["publisher"],
                          link=s["source_url"], editor=editor, published_at=s["source_date"]))
        if s.get("image_url") and s.get("image_width", 0) >= 480 and not re.search(r"/logos?/|favicon|placeholder", s["image_url"], re.I):
            pictures[s["id"]] = s["image_url"]
    return items, pictures


def build_listen(stories, feed, dest, cache):
    """Every story read out. Segments are cached by their exact text, so an interrupted or early run is never repeated."""
    from dataclasses import replace
    from .config import load_config
    from .podcast import build_podcast
    cfg = replace(load_config(), podcast_stories=len(stories), script_max_chars=8000,
                  podcast_enabled=True, podcast_time_budget_seconds=7200)
    result = build_podcast(cfg, feed, dest, cache)
    if not result["complete"]:
        raise ValueError("LISTEN AUDIO MISSING: resume this same command")
    meta = json.loads((Path(dest) / "podcast.json").read_text())
    if {c["id"] for c in meta["chapters"]} != {s["id"] for s in stories}:
        raise ValueError("Listen does not cover every story")
    return cfg, meta


def build(plan_path, output, *, audio=True):
    plan = json.loads(Path(plan_path).read_text())
    validate(plan)
    root = Path(output).resolve()
    public = Path(__file__).resolve().parents[1] / "public"
    # Reject both the production tree and its descendants before writing anything.
    if root == public or public in root.parents or root in public.parents:
        raise ValueError("Choose an isolated private review directory")
    issue = plan["issue"]
    dest = root / "issues" / issue
    dest.mkdir(parents=True, exist_ok=True)
    chapters = {c.get('id') or c.get('slug'): c for episode in plan['episodes']
                for c in json.loads(Path(episode['timeline']).read_text())['chunks'][1:]}
    video_ids = set(chapters)
    for s in plan["stories"]:
        source = json.loads(Path(s["evidence"]).read_text())
        if issue >= STRICT_FROM and plan.get('edition_type') == 'daily':
            from .urls import canonicalize_url
            if (source.get('id', s['id']) != s['id'] or
                    canonicalize_url(source['canonical_url']) != canonicalize_url(s['source_url'])):
                raise ValueError(f"Article does not match the dated source evidence: {s['id']}")
            if source.get('source_published_at') and instant(source['source_published_at']) != instant(s['source_date']):
                raise ValueError(f"Article date differs from its original publication time: {s['id']}")
        original = source.get("excerpt", "")
        if not source.get("source_accessible"):
            secondary = Path(s.get("secondary_evidence") or "")
            if not secondary.is_file():
                raise ValueError(f"Source evidence missing: {s['id']}")
            supporting = json.loads(secondary.read_text())
            if supporting.get("id") != s["id"] or not supporting.get("summary"):
                raise ValueError("Secondary evidence does not support this story")
            original = supporting["summary"]
        if s["source_url"].split("?")[0].rstrip("/") != source["canonical_url"].split("?")[0].rstrip("/"):
            raise ValueError("Source URL does not match intake evidence")
        if plan.get("edition_type") == "daily":
            a, chapter = s["article"], chapters.get(s["id"], {})
            figures = [f for f in plan.get("front_figures") or [] if f["uid"] == s["id"]]
            require_dollar_labels(s["id"], original, s["title"], a["dek"], *a["body"], a["why"],
                                  *a.get("gist", []), *(f[key] for f in figures for key in ("value", "context")),
                                  *(chapter.get(key) for key in ("headline", "text", "fact", "caveat", "evidence_text")))
    items, pictures = feed_items(plan["stories"], video_ids, issue)
    feed = dict(generated_at=datetime.now(timezone.utc).isoformat(), editor_layout=True,
                prime=items, cards=[], glance=[])
    (dest / "feed.json").write_text(json.dumps(feed, indent=2))
    podcast = None
    if audio:
        cfg, meta = build_listen(plan["stories"], feed, dest, root / "podcast-cache")
        revision = meta["manifest"][:12]
        audio_name = f"podcast-{revision}.mp3"
        shutil.copy2(dest / "podcast.mp3", dest / audio_name)
        podcast = dict(audio_url=f"issues/{issue}/{audio_name}", duration_s=meta["duration_s"], chapters=meta["chapters"])
    else:
        raise ValueError("Listen is required for a complete review")
    videos = []
    for i, episode in enumerate(plan["episodes"], 1):
        movie = Path(episode["video"])
        timeline = json.loads(Path(episode["timeline"]).read_text())
        duration = probe(movie)
        if abs(duration - timeline["duration"]) > .1:
            raise ValueError("Movie/timeline duration mismatch")
        name = f"shot-{i}.mp4"
        shutil.copy2(movie, dest / name)
        import subprocess
        poster = f"shot-{i}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(timeline["chunks"][1]["start"] + 3),
                        "-i", str(movie), "-frames:v", "1", "-update", "1", str(dest / poster)], check=True)
        videos.append(dict(title=episode["title"], video=f"issues/{issue}/{name}",
                           poster=f"issues/{issue}/{poster}", duration_s=duration,
                           chapters=[dict(id=c["id"], start=c["start"]) for c in timeline["chunks"][1:]]))
        if plan.get('edition_type') == 'daily':
            for key in ('bucket', 'selection_review'):
                if key in episode: videos[-1][key] = episode[key]
            videos[-1]['footage_story_ids'] = [c['id'] for c in timeline['chunks'][1:] if c.get('footage')]
    # Use only the recorded source-pool snapshot; never fabricate intake counts
    # or substitute the preview's 15 stories for the number the pipeline read.
    page = build_page(issue, feed, pictures, review_stats(plan), podcast, [], set())
    if plan.get('edition_type') == 'daily' and issue >= '2026-12-30':
        layout_reader_pages(page, items, video_ids, plan.get('front_figures'))
    stable_ids(page, plan.get('stable_story_order', []))
    by_uid = {s["id"]: s for s in plan["stories"]}
    for story in page["stories"]:
        article = by_uid[story["uid"]]["article"]
        story["min"] = max(1, math.ceil(len(article_text(article).split()) / 200))
        story["references"] = article.get("references", [])
    from .source_images import cache_page
    cache_page(page, dest, cfg.user_agent)
    page.update(videos=videos, clips=[], language="en", review_only=True,
                review_label="Private preview", shots_interval=5,
                preparation={"status": "private_review", "ready_by": issue + "T03:00:00Z",
                             "deadline_met": False, "production_staged": False})
    if plan.get('edition_type') == 'daily':
        page['video_selection'] = dict(ranked_ids=[s['id'] for s in plan['stories']],
                                      method=plan.get('ranking_method', 'Editorial ranking of the scraped source pool'))
    if plan.get('publication_record'):
        page['preparation']['published_at'] = plan['publication_record']['published_at']
    # A preview is not a newly published edition and consumes no issue number.
    (dest / "issue.json").write_text(json.dumps(page, ensure_ascii=False, indent=2))
    (root / "issues/index.json").write_text(json.dumps(dict(latest=issue, dates=[issue],
        issue_numbers={issue: "Preview"}, publish_label="Private preview")))
    for entry in public.iterdir():
        if entry.name in {"issues", "s"} or entry.suffix in {".br", ".gz"}:
            continue
        target = root / entry.name
        if entry.is_dir():
            shutil.copytree(entry, target, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("*.br", "*.gz"))
        elif entry.is_file():
            shutil.copy2(entry, target)
    index = root / "index.html"
    html = index.read_text()
    notice = f'<aside style="padding:12px 20px;background:#152b2b;color:#fff;font:15px system-ui;text-align:center">{issue} · Private review · {len(plan["stories"])} stories · 3 Shots · Full Listen</aside>'
    html = re.sub(r"(<body\b[^>]*>)", r"\1" + notice, html, count=1)
    index.write_text(html)
    report = dict(issue=issue, stories=len(plan['stories']), shots=3, listen_audio=True,
                  english_reviewed=True, production_staged=False,
                  footage_stories=[sum(bool(c.get("footage")) for c in json.loads(Path(e["timeline"]).read_text())["chunks"][1:]) for e in plan["episodes"]])
    # The release validator consumes the reviewed original dates, not the
    # assembly date. Export this handoff only after source/media checks pass.
    evidence = dict(issue=issue, english_reviewed=plan['english_reviewed'],
                    source_dates={s['id']: s['source_date'] for s in plan['stories']},
                    source_evidence={s['id']: dict(primary=s['evidence'],
                        secondary=s.get('secondary_evidence')) for s in plan['stories']},
                    assembled_at=datetime.now(timezone.utc).isoformat())
    (root / "review-evidence.json").write_text(json.dumps(evidence, indent=2))
    (root / "review-report.json").write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.plan, args.output), indent=2))
