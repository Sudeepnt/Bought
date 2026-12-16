"""Non-optional public newspaper requirements, shared by every publisher."""
from urllib.parse import urlsplit, urlunsplit

MIN_PUBLIC_STORIES = 50


def require_count(stories, key="uid"):
    ids = [s.get(key) for s in stories]
    if len(ids) < MIN_PUBLIC_STORIES or any(not uid for uid in ids) or len(set(ids)) != len(ids):
        raise ValueError("Public newspaper requires at least 50 distinct news stories; smaller reviews must remain private")
    urls, titles = [], []
    for story in stories:
        url = (story.get('src') or ['', ''])[1] if story.get('src') else story.get('link') or story.get('canonical_url')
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
