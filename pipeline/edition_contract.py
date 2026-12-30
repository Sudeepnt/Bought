"""Non-optional public newspaper requirements, shared by every publisher."""
from urllib.parse import urlsplit, urlunsplit

MIN_PUBLIC_STORIES = 50


def require_roundups(page):
    """The automatic paper's ranked top 30 appear once across three roundups."""
    from .roundup_selection import require_selection
    require_selection(page['issue'], page.get('videos') or [], page['stories'])
    from .front_page import require_complete_sections
    require_complete_sections(page)
    videos = page.get('videos') or []
    if len(videos) != 3 or page.get('clips') or any(s.get('video') for s in page['stories']):
        raise ValueError('Daily paper requires three issue-level roundups, without per-story videos or Clips')
    known = {s['uid'] for s in page['stories']}
    covered = []
    for video in videos:
        ids = [c['id'] for c in video.get('chapters', [])]
        if len(ids) != 10 or len(set(ids)) != 10 or not set(ids) <= known:
            raise ValueError('Each daily roundup requires ten distinct known stories')
        footage = video.get('footage_story_ids') or []
        if not set(footage) <= set(ids):
            raise ValueError('Source footage must belong to stories in its roundup')
        if page['issue'] < '2026-12-29' and len(set(footage)) < 5:
            raise ValueError('Each ten-story roundup needs genuine footage for at least five stories')
        covered += ids
    ranking = (page.get('video_selection') or {}).get('ranked_ids') or []
    if len(covered) != len(set(covered)) or len(ranking) != len(known) or set(ranking) != known or set(covered) != set(ranking[:30]):
        raise ValueError('Roundups must cover the independently ranked top 30 exactly once')
    if page['issue'] >= '2026-12-29':
        text_stories = [s for s in page['stories'] if s['uid'] not in set(covered)]
        if len(text_stories) < 20:
            raise ValueError('Require at least 20 additional stories outside the 30 video stories')
        sections = {'AI', 'Technology', 'Business', 'Founders', 'Launches', 'Geopolitics'}
        missing = sections - {s.get('cat') for s in text_stories}
        if missing:
            raise ValueError('Text sections need stories not covered by video: ' + ', '.join(sorted(missing)))
        if any(s['uid'] in set(covered) and s.get('sz') in ('lead', 'top') for s in page['stories']):
            raise ValueError('Front-page story cards must not repeat video-covered stories')


def require_count(stories, key="uid"):
    ids = [s.get(key) for s in stories]
    if len(ids) < MIN_PUBLIC_STORIES or any(not uid for uid in ids) or len(set(ids)) != len(ids):
        raise ValueError("Public newspaper requires at least 50 distinct news stories; smaller reviews must remain private")
    urls, titles = [], []
    for story in stories:
        url = (story.get('src') or ['', ''])[1] if story.get('src') else story.get('link') or story.get('canonical_url') or story.get('source_url')
        if url:
            parts = urlsplit(url)
            urls.append(urlunsplit(('https', parts.netloc.lower(), parts.path.rstrip('/'), parts.query, '')))
        title = story.get('t') or story.get('headline') or story.get('title')
        if title:
            titles.append(' '.join(title.casefold().split()))
    if len(urls) != len(set(urls)) or len(titles) != len(set(titles)):
        raise ValueError("Public newspaper requires distinct reports, not duplicate article URLs or headlines")


def require_explanations(stories):
    for story in stories:
        if not (story.get("dek") or "").strip() or not (story.get("why") or "").strip():
            raise ValueError("Every article requires What happened and Why it matters")
