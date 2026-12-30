"""Public, read-only totals from the stored pool and indexed public archive."""
from datetime import date
import json
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


def totals(news, public, now):
    # One statement keeps these mutually exclusive buckets consistent while
    # intake is running. They describe current state, not historical events.
    row = news.execute("""SELECT COUNT(*) stored_items, COUNT(DISTINCT source) source_names,
      SUM(CASE WHEN reject_reason LIKE 'duplicate_of:%' THEN 1 ELSE 0 END) duplicates,
      SUM(CASE WHEN status IN ('rejected','expired') AND COALESCE(reject_reason,'') NOT LIKE 'duplicate_of:%' THEN 1 ELSE 0 END) filtered
      ,SUM(CASE WHEN status='expired' AND COALESCE(reject_reason,'') NOT LIKE 'duplicate_of:%' THEN 1 ELSE 0 END) expired,
      SUM(CASE WHEN status='rejected' AND COALESCE(reject_reason,'') NOT LIKE 'duplicate_of:%' THEN 1 ELSE 0 END) rejected
      FROM articles""").fetchone()
    pool = {key: int(row[key] or 0) for key in ('stored_items','source_names','duplicates','filtered','expired','rejected')}
    pool['remaining'] = pool['stored_items']-pool['duplicates']-pool['filtered']
    public = Path(public)
    index = json.loads((public/'issues/index.json').read_text())
    article_ids, story_videos, roundups, editions = set(), set(), set(), set()
    for day in index['dates']:
        if date.fromisoformat(day).isoformat()!=day:raise ValueError('Invalid public archive date')
        page = json.loads((public/'issues'/day/'issue.json').read_text())
        # Index membership is the publication record. An older owner-published
        # review edition may retain review_only to suppress newsletter sends.
        # Private studies are excluded by never appearing in this public index.
        if page.get('issue')!=day:raise ValueError('Mismatched public archive date')
        editions.add(day)
        for story in page['stories']:
            article_ids.add(story['uid'])
            # Landscape/portrait versions of one article are one video report.
            if story.get('video') or story.get('reel') or story.get('video_removed'):story_videos.add(story['uid'])
        for video in page.get('videos',[]):
            if video.get('video'):
                url=urlsplit(video['video'])
                roundups.add(urlunsplit((url.scheme,url.netloc,url.path,'','')))
    return dict(scope='all_public_history',as_of=now.isoformat(),pool=pool,
        published_articles=len(article_ids),editions=len(editions),
        video_reports=len(story_videos)+len(roundups),roundup_videos=len(roundups),
        single_story_videos=len(story_videos))
