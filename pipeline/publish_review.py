"""Publish the owner's reviewed full newspaper, without bypassing public gates.

Validation is the default. --publish is an explicit manual publication, with a
backup and the public index written last. No email, social or ad action occurs.
"""
from datetime import datetime, timedelta, timezone
import argparse
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile

from .review_edition import english, validate_article
from .roundups import probe
from .funnel.publish import public_issue_numbers, write_json
from .edition_contract import require_count, require_explanations
from .editorial.currency import has_dollars, require_dollar_labels
from .editorial.source_dates import STRICT_FROM, require_dates
from .video_delivery import prepare as prepare_video_delivery


def validate(root, issue, now, *, chapter_count=5):
    root = Path(root)
    page = json.loads((root / 'issues' / issue / 'issue.json').read_text())
    evidence = json.loads((root / 'review-evidence.json').read_text())
    stories = {s['uid']: s for s in page['stories']}
    require_count(page['stories'])
    require_explanations(page['stories'])
    from .front_page import require_complete_sections
    require_complete_sections(page)
    if page['issue'] != issue:
        raise ValueError('Reviewed issue date does not match')
    stats = page.get('stats')
    if not isinstance(stats, dict) or any(type(stats.get(k)) is not int or stats[k] < 0
            for k in ('read', 'sources', 'duplicates', 'unique', 'on_brief', 'off_brief', 'expired')):
        raise ValueError('Recorded newsroom statistics are required for public editions')
    if stats.get('published') != len(stories) or stats.get('videos') != len(page.get('videos', [])):
        raise ValueError('Newsroom output counts must match the actual edition')
    if chapter_count == 10:
        from .intake_stats import require_recorded_snapshot
        require_recorded_snapshot(stats)
    if not evidence.get('english_reviewed') or any(not english(s['t']) for s in stories.values()):
        raise ValueError('English headline review is required')
    if any(s['id'] != n or not (s.get('dek') or any(s.get('body', []))) or not s.get('geography') or not s['src'][1].startswith('https://')
           for n, s in enumerate(page['stories'])):
        raise ValueError('Each article needs stable IDs, text, geography and its source')
    for story in stories.values():
        validate_article(story)
    dates = evidence['source_dates']
    if set(dates) != set(stories):
        raise ValueError('Original source dates must cover the issue')
    if issue >= STRICT_FROM:
        require_dates(dates, stories, now, now)
        # Check the assembled text too, including a resumed or edited private review.
        for uid, story in stories.items():
            fields = [story["t"], story["dek"], *story["body"], story["why"], *story.get("gist", [])]
            fields.extend(part for value, context, i in page["nums"] if i == story["id"] for part in (value, context))
            fields.extend(text for i, text in page["brief"] if i == story["id"])
            if not has_dollars(fields):
                continue
            refs = evidence.get("source_evidence", {}).get(uid, {})
            if not refs.get("primary"):
                raise ValueError(f"Missing original source evidence for {uid}")
            source = json.loads(Path(refs["primary"]).read_text())
            if source.get("id") != uid:
                raise ValueError(f"Wrong original source evidence for {uid}")
            original = source.get("excerpt", "")
            if not source.get("source_accessible") and refs.get("secondary"):
                support = json.loads(Path(refs["secondary"]).read_text())
                if support.get("id") == uid:
                    original = support["summary"]
            require_dollar_labels(uid, original, *fields)
    else:
        for value in dates.values():
            stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            if not now - timedelta(hours=48) <= stamp <= now + timedelta(minutes=5):
                raise ValueError('Original reporting is stale or future-dated')
    if page.get('clips') or any(s.get('video') or s.get('reel') for s in stories.values()):
        raise ValueError('Only issue-level video is allowed')
    files = []

    def local(url):
        path = (root / url).resolve()
        if not url.startswith(f'issues/{issue}/') or not path.is_relative_to((root/'issues'/issue).resolve()) or not path.is_file():
            raise ValueError('Missing or unsafe review media path')
        files.append((url, path))
        return path

    from .source_images import validate_picture
    for story in stories.values():
        if story.get('picture'):
            local(story['picture'])
            validate_picture(story['picture'], root/'issues'/issue, issue)

    seen = set()
    if len(page.get('videos', [])) != 3 or len({v['video'] for v in page['videos']}) != 3:
        raise ValueError('Three distinct Shots are required')
    for video in page['videos']:
        path = local(video['video'])
        local(video['poster'])
        for key in ('playback', 'preview'):
            if video.get(key):
                local(video[key])
        if video.get('hls'):
            assets = video.get('hls_assets') or []
            if video['hls'] not in assets:
                raise ValueError('Adaptive stream master is missing')
            for asset in assets:
                local(asset)
        duration = probe(path)
        if abs(duration - video['duration_s']) > .1:
            raise ValueError('Video duration does not match its chapters')
        streams = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
            '-show_entries', 'stream=width,height', '-of', 'json', str(path)]))['streams']
        if (streams[0]['width'], streams[0]['height']) != (1440, 2560):
            raise ValueError('The reviewed native portrait 2K video is required')
        if len(video['chapters']) != chapter_count:
            raise ValueError(f'Each Shot needs {chapter_count} stories')
        previous = -1
        for chapter in video['chapters']:
            uid, start = chapter['id'], chapter['start']
            if uid not in stories or uid in seen or not previous < start < duration:
                raise ValueError('Repeated, missing or invalid Shot chapter')
            seen.add(uid); previous = start
    if not seen <= set(stories):
        raise ValueError('Shot chapters must refer to readable articles')
    podcast = page.get('podcast')
    if not podcast or len(podcast['chapters']) != len(stories) or {c['id'] for c in podcast['chapters']} != set(stories):
        raise ValueError('LISTEN AUDIO MISSING or incomplete')
    path = local(podcast['audio_url'])
    duration = float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)]))
    if abs(duration - podcast['duration_s']) > .15:
        raise ValueError('Listen audio does not match the issue')
    if any(not 0 <= c['start'] < c['end'] <= duration for c in podcast['chapters']):
        raise ValueError('Invalid Listen chapter timing')
    return page, files


def publish(root, public, issue, now, desk=None):
    page, files = validate(root, issue, now)
    public = Path(public)
    conn = sqlite3.connect(desk, timeout=30) if desk else None
    try:
        if conn:
            row = conn.execute('SELECT held,finalized_at,list FROM issues WHERE date=?', (issue,)).fetchone()
            if row and (row[0] or row[1] and set(json.loads(row[2] or '[]')) != {s['uid'] for s in page['stories']}):
                raise ValueError('Respect the held or separately finalized desk issue')
        index_path = public/'issues/index.json'
        index = json.loads(index_path.read_text())
        number = public_issue_numbers(public, issue)[issue]
        page.update(issue_number=number, review_only=True, review_label='Reviewed edition')
        previous_path = public/'issues'/issue/'issue.json'
        previous = json.loads(previous_path.read_text()) if previous_path.exists() else {}
        # A withdrawn incomplete review keeps its original publication identity.
        if not previous and page.get('preparation', {}).get('published_at'):
            previous = page
        first_published = previous.get('preparation', {}).get('published_at') or now.isoformat()
        page['preparation'].update(status='published_reviewed', published_at=first_published,
                                   updated_at=now.isoformat(), deadline_met=False, production_staged=False)
        backup = public.parent/'backups'/('review-release-'+now.strftime('%Y%m%dT%H%M%SZ'))
        backup.mkdir(parents=True)
        shutil.copy2(index_path, backup/'index.json')
        for suffix in ('.br', '.gz'):
            compressed = index_path.with_name(index_path.name+suffix)
            if compressed.exists():
                shutil.copy2(compressed, backup/compressed.name)
        dest = public/'issues'/issue
        with tempfile.TemporaryDirectory(prefix='.review-', dir=public/'issues') as tmp:
            stage = Path(tmp)/issue
            stage.mkdir()
            if dest.exists():
                # Keep earlier media URLs usable for readers who opened this
                # edition before a text/Listen revision.
                shutil.copytree(dest, stage, dirs_exist_ok=True)
            for url, source in files:
                target = stage/Path(url).relative_to(f'issues/{issue}')
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            for suffix in ('.br', '.gz'):
                (stage/('issue.json'+suffix)).unlink(missing_ok=True)
            page['videos'] = prepare_video_delivery(stage, issue, page.get('videos', []))
            write_json(stage/'issue.json', page)
            existed = dest.exists()
            if existed:
                dest.rename(backup/issue)
            try:
                os.replace(stage, dest)
                index['dates'] = sorted(set(index['dates']) | {issue}, reverse=True)
                index['latest'] = index['dates'][0]
                index.setdefault('issue_numbers', {})[issue] = number
                index['publish_label'] = '06:00 UTC'
                write_json(index_path, index)
                # Caddy prefers these over the JSON; stale copies would conceal
                # the new issue. Let its normal response compression take over.
                for suffix in ('.br', '.gz'):
                    index_path.with_name(index_path.name+suffix).unlink(missing_ok=True)
            except Exception:
                if dest.exists():
                    shutil.rmtree(dest)
                if existed:
                    (backup/issue).rename(dest)
                shutil.copy2(backup/'index.json', index_path)
                raise
        if conn:
            stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
            stats = json.dumps(dict(published=len(page['stories']), videos=len(page['videos']), podcast=True, format='reviewed-edition'))
            conn.execute("INSERT OR IGNORE INTO issues(date,state) VALUES (?, 'review')", (issue,))
            conn.execute("UPDATE issues SET state='live',list=?,stats=?,live_at=coalesce(live_at,?),publish_clicked_at=?,error=NULL WHERE date=?",
                         (json.dumps([s['uid'] for s in page['stories']]), stats, stamp, stamp, issue))
            conn.commit()
        return dict(issue=issue, issue_number=number, stories=len(page['stories']), shots=len(page['videos']), listen_audio=True, backup=str(backup), published_at=first_published, updated_at=now.isoformat())
    finally:
        if conn:
            conn.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review-root', type=Path, required=True)
    parser.add_argument('--public', type=Path, required=True)
    parser.add_argument('--issue', required=True)
    parser.add_argument('--desk', type=Path)
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    if args.publish:
        print(json.dumps(publish(args.review_root, args.public, args.issue, now, args.desk), indent=2))
    else:
        validate(args.review_root, args.issue, now)
        print('Reviewed full newspaper validated; no publication performed')
