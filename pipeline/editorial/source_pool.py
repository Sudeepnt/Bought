"""Check the ranked pool against publishers before freezing a private edition."""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import urlsplit

from . import report_overlap, store
from .source_dates import PublicationTime, instant, in_window
from ..output import write_feed
from ..urls import canonicalize_url

BATCH = 200


def balanced(stories):
    """Visit each desk section in score order so a busy feed cannot crowd out the others."""
    queues = defaultdict(deque)
    for s in stories:
        queues[s.get('section') or s.get('category')].append(s)
    while queues:
        for key in list(queues):
            yield queues[key].popleft()
            if not queues[key]:
                del queues[key]


def inspect(fetcher, row, directory, now):
    """A problem at one publisher is not a failure of the whole intake."""
    uid, url = row['id'], row['link']
    path = directory / (uid + '.json')
    if path.is_file():
        try:
            saved = json.loads(path.read_text())
            age = now - instant(saved['checked'])
            ttl = timedelta(hours=2) if saved.get('published') else timedelta(minutes=30)
            if saved['url'] == url and timedelta(0) <= age < ttl:
                return saved
        except (ValueError, KeyError, TypeError, OverflowError):
            pass
    result = dict(id=uid, url=url, checked=now.isoformat(), words=0)
    try:
        raw = fetcher.page(url, max_bytes=4*1024*1024)
        if not raw:
            result['reason'] = 'unavailable'
        else:
            if isinstance(raw, str):
                raw = raw.encode()
            article = store.read_article(raw, url)
            result['words'] = article['words']
            if article['words'] < store.THIN_WORDS:
                result['reason'] = 'thin_source'
            else:
                dates = PublicationTime()
                dates.feed(raw.decode('utf-8', 'replace'))
                dates.close()
                published, field = dates.result()
                if not published:
                    result['reason'] = field
                else:
                    text = ' '.join(article['text'].casefold().split())
                    result.update(published=published, field=field, article=article,
                                  text_hash=hashlib.sha256(text.encode()).hexdigest())
    except Exception as exc:
        result['reason'] = 'page_error:' + type(exc).__name__
    # Storage failures must be visible, unlike a single broken publisher page.
    write_feed(result, path)
    return result


def check_batch(fetcher, batch, directory, now):
    # LiveFetcher checks robots and spaces requests. Only different hosts run in parallel.
    groups = defaultdict(list)
    for row in batch:
        groups[urlsplit(row['link']).hostname].append(row)

    def one_host(rows):
        return [inspect(fetcher, row, directory, now) for row in rows]

    with ThreadPoolExecutor(max_workers=8) as pool:
        return {item['id']: item for group in pool.map(one_host, groups.values()) for item in group}


def screen(fetcher, candidates, base, date, now, due, *, needed=50, already=(), recent=(), preferred=(), audit=None):
    """Keep going past the first batch. Reject duplicate reports only after a usable source wins."""
    directory = base / 'source-screen'
    directory.mkdir(parents=True, exist_ok=True)
    rows = list(balanced(candidates))
    # Desk suggestions change priority only. All checks still apply.
    priority = {uid: i for i, uid in enumerate(preferred)}
    if priority:
        rows.sort(key=lambda s: priority.get(s['id'], len(preferred)))
    accepted, checked, substantial, skipped = {}, [], [], {}
    prior, overlaps = list(recent), {}
    urls, titles, hashes = set(), set(), set()
    for s in already:
        urls.add(canonicalize_url(s['link']))
        titles.add(' '.join(s['title'].casefold().split()))
        if s.get('text_hash'):
            hashes.add(s['text_hash'])
        prior.append(report_overlap.describe(s.get('id') or s['link'], s['title'], s.get('text')))
    for start in range(0, max(1, len(rows)), BATCH):
        batch = rows[start:start+BATCH]
        results = check_batch(fetcher, batch, directory, now)
        reports = {s['id']: report_overlap.describe(s['id'], s['title'], results[s['id']]['article']['text'])
                   for s in batch if results[s['id']].get('published')
                   and in_window(instant(results[s['id']]['published']), now, due)}
        events = report_overlap.EventCheck([*prior, *reports.values()])
        for row in batch:
            uid = row['id']
            checked.append(uid)
            r = results[uid]
            if r['words'] >= store.THIN_WORDS:
                substantial.append(uid)
            if r.get('reason'):
                skipped[uid] = r['reason']
                continue
            if not in_window(instant(r['published']), now, due):
                skipped[uid] = 'outside_original_date_window'
                continue
            url = canonicalize_url(row['link'])
            title = ' '.join(row['title'].casefold().split())
            if url in urls or title in titles or r['text_hash'] in hashes:
                skipped[uid] = 'duplicate_report'
                continue
            match = events.match(reports[uid], prior)
            if match:
                skipped[uid] = 'possible_repeated_event'
                overlaps[uid] = match
                continue
            prior.append(reports[uid])
            accepted[uid] = r
            urls.add(url)
            titles.add(title)
            hashes.add(r['text_hash'])
        write_feed(dict(issue=date, checked_at=now.isoformat(), available=len(rows),
                        ranked_candidates=checked, substantial_context_ids=substantial,
                        dated_candidate_ids=list(accepted), excluded=skipped, event_matches=overlaps,
                        exclusion_counts=dict(Counter(skipped.values()))), audit or base/'candidate-check.json')
        if len(accepted) >= needed:
            break
    return accepted
