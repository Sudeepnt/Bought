"""Server-owned daily intake, frozen selection and private editorial handoff.

Unlike the desktop heartbeat, this runs under systemd with no open chat or Mac.
It never invents article copy or falls back to obsolete per-story video builds.
The bounded editorial/video worker supplies editorial-plan.json and its media;
software then assembles Listen, validates, compresses and stages the edition.
"""
from __future__ import annotations

import argparse
import dataclasses
import fcntl
import hashlib
import json
import logging
import shutil
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from . import daily_release, db, desk as dk, sourcelist
from .config import load_config
from .edition_contract import require_count
from .editorial import report_overlap, source_pool, store as context
from .editorial.currency import RULE as DOLLAR_RULE
from .editorial.source_dates import STRICT_FROM, in_window, instant
from .engine import flow as engine
from . import verify
from .funnel import issue as funnel
from .funnel.publish import unique_items
from .ingest import LiveFetcher
from .output import write_feed
from .production import switch, timing
from .urls import canonicalize_url

log = logging.getLogger(__name__)


EDITOR_POOL = 100       # checked reports the editor may choose from; fifty are enough to continue


def editor_pool():
    """The wider pool is for the production worker. Until it makes this edition, the checks stop at fifty as before."""
    return EDITOR_POOL if switch.makes_this_edition() else None


def target_date(now, settings=None):
    """The issue being prepared: the latest one whose start (the desk's hours before its release, DST included) has come."""
    now = now.astimezone(timezone.utc)
    if not settings:
        return (now + timedelta(days=int(now.hour >= 18))).date().isoformat()
    day = now.astimezone(ZoneInfo(dk.ZONES[settings['publish_zone']])).date()
    for date in ((day + timedelta(days=n)).isoformat() for n in (1, 0)):
        if now >= dk.start_at(date, settings):
            return date
    return (day - timedelta(days=1)).isoformat()


def identity(story):
    link = ((story.get('src') or ['', ''])[1] if story.get('src') else
            story.get('canonical_url') or story.get('link'))
    try:
        link = canonicalize_url(link)
    except ValueError:
        link = None
    return (story.get('uid') or story.get('id'),
            link,
            ' '.join((story.get('t') or story.get('title') or story.get('headline') or '').casefold().split()))


def occupied(desk, date):
    """Don't repeat a public report or borrow another frozen edition's choices."""
    ids, urls, titles = set(), set(), set()
    for path in (dk.public_dir() / 'issues').glob('*/issue.json'):
        page = json.loads(path.read_text())
        for story in page.get('stories', []):
            uid, url, title = identity(story)
            ids.add(uid); urls.add(url); titles.add(title)
    for row in desk.execute('SELECT list FROM issues WHERE date!=? AND list IS NOT NULL', (date,)):
        ids.update(json.loads(row['list']))
    return ids, urls, titles


def eligible(story, date, now, due=None):
    url = story.get('canonical_url') or story.get('link') or ''
    try:
        published = instant(story.get('published_at'))
        parts = urlsplit(url)
        canonicalize_url(url)
    except (ValueError, OverflowError):
        return False
    start = (due.astimezone(timezone.utc) - timedelta(days=1) if due else
             datetime.fromisoformat(date).replace(tzinfo=timezone.utc) - timedelta(days=1))
    if due:
        start = max(start, now.astimezone(timezone.utc) - timedelta(days=1))
    end = min(now, start + timedelta(days=2))
    return (start <= published <= end and parts.scheme == 'https' and bool(parts.netloc)
            and not parts.username and not parts.password and bool(parts.hostname)
            and parts.hostname not in ('news.ycombinator.com', 'news.google.com', 'bsky.app')
            and not (parts.hostname == 'techmeme.com' or parts.hostname.endswith('.techmeme.com')))


def ranked_pool(news, desk, date, now, hold=True):
    used_ids, used_urls, used_titles = occupied(desk, date)
    if hold:
        used_ids = set(used_ids) | verify.held(desk, date)   # a story a fact-checker disputes, while that check is on
    board = dk.board(news, desk, date)
    candidates = board['chosen'] + board['left']
    candidates.sort(key=lambda s: (-(s.get('score') or 0), s['id']))
    due = dk.due_at(date, dk.get_settings(desk))
    for story in candidates:
        uid, url, title = identity(story)
        if uid in used_ids or url in used_urls or title in used_titles or not eligible(story, date, now, due):
            continue
        yield story


def select_ids(news, desk, date, now, limit=50):
    selected, urls, titles = [], set(), set()
    for story in ranked_pool(news, desk, date, now):
        uid, url, title = identity(story)
        if url in urls or title in titles:
            continue
        selected.append(story)
        urls.add(url); titles.add(title)
        if len(selected) == limit:
            break
    require_count(selected, key='id')
    return [s['id'] for s in selected]


def source_backed_selection(news, desk, cfg, sources, date, now, *, exclude=(), keep=(), needed=50, preferred=(), wanted=None):
    """Check a wider ranked pool before freezing; snippets aren't article evidence."""
    if date >= STRICT_FROM:
        base = daily_release.root_for(date)
        excluded = set(exclude)
        candidates = [s for s in ranked_pool(news, desk, date, now) if s['id'] not in excluded]
        save_state(desk, date, 'checking_sources',
                   f'Checking original timestamps and full text across {len(candidates)} candidates', now)
        fetcher = LiveFetcher(cfg)
        try:
            valid = source_pool.screen(fetcher, candidates, base, date, now,
                                       dk.due_at(date, dk.get_settings(desk)), needed=max(needed, wanted or 0), already=keep,
                                       recent=report_overlap.recent_reports(dk.public_dir(), date),
                                       preferred=preferred)
            if len(valid) < needed:
                raise ValueError(f'Only {len(valid)} of {len(candidates)} candidates have current, distinct '
                                 f'original reporting with substantial original-page text. Need {needed} '
                                 'to complete 50. Continuing collection on the next intake.')
            ids = list(valid)[:needed]
            context.ensure_context(news, fetcher, ids, sources, date, now=now,
                                   checked_articles={uid: valid[uid]['article'] for uid in ids})
            return ids
        finally:
            fetcher.close()
    # Archive tooling has no original timestamp records for the old candidate caches.
    candidates = select_ids(news, desk, date, now, limit=200)
    save_state(desk, date, 'checking_sources', f'Checking original-page context for {len(candidates)} ranked candidates before freezing 50', now)
    fetcher = LiveFetcher(cfg)
    try:
        context.ensure_context(news, fetcher, candidates, sources, date, now=now)
    finally:
        fetcher.close()
    enough = {r['article_id'] for r in news.execute('SELECT article_id FROM story_context WHERE words>=120')}
    minimum = 50
    ids = [uid for uid in candidates if uid in enough][:minimum]
    write_feed(dict(issue=date, ranked_candidates=candidates, substantial_context_ids=[i for i in candidates if i in enough]),
               daily_release.root_for(date)/'candidate-check.json')
    if len(ids) < minimum:
        raise ValueError(f'Only {len(ids)} of {len(candidates)} fresh ranked candidates have substantial original-page text; require {minimum} before freezing')
    return ids


def screen_pool(news, desk, cfg, date, now, candidates, *, needed=50, keep=(), preferred=(), report=None):
    """The source checks alone: every candidate that passed, {id: result}. A small extra check names its own report file,
    so candidate-check.json stays the record of the full pool."""
    base = daily_release.root_for(date)
    path = base/'candidate-check.json'
    audit = base/report if report and path.exists() else path
    fetcher = LiveFetcher(cfg)
    try:
        return source_pool.screen(fetcher, candidates, base, date, now,
                                  dk.due_at(date, dk.get_settings(desk)), needed=needed, already=keep, audit=audit,
                                  recent=report_overlap.recent_reports(dk.public_dir(), date), preferred=preferred)
    finally:
        fetcher.close()


def store_context(news, cfg, sources, date, now, ids, valid):
    fetcher = LiveFetcher(cfg)
    try:
        context.ensure_context(news, fetcher, ids, sources, date, now=now,
                               checked_articles={uid: valid[uid]['article'] for uid in ids})
    finally:
        fetcher.close()


def engine_selection(news, desk, cfg, sources, date, now):
    """The engine's 50 (pipeline/engine/) plus its spares. Same eligibility, original-page, date and duplicate checks as
    source_backed_selection: its bucket of 200 is only checked first. Fewer than 65 passing means fewer spares; fewer
    than 50 keeps the issue private, as always. Returns the 50 and the record of the choice."""
    candidates = list(ranked_pool(news, desk, date, now))
    try:
        plan = engine.plan_for(news, desk, candidates, date, now)
    except Exception:                           # a fault in the learning must not cost an issue: pick the usual way
        log.exception('engine: could not plan %s, using the usual selection', date)
        engine.save_spares(daily_release.root_for(date), date, now, [])
        return source_backed_selection(news, desk, cfg, sources, date, now, wanted=editor_pool()), dict(chosen_by='rules')
    save_state(desk, date, 'checking_sources',
               f'Checking original timestamps and full text across {len(candidates)} candidates', now)

    def screen(wanted, only=False):
        chosen = set(wanted)
        rows = [s for s in candidates if s['id'] in chosen] if only else candidates
        return screen_pool(news, desk, cfg, date, now, rows, preferred=wanted, needed=len(rows) if only else 50,
                           report='category-check.json' if only else None)

    try:
        ids, spares, valid = engine.select(news, desk, cfg, sources, plan, date, now, screen)
    except IntakeInProgress:
        raise
    except Exception:                           # a fault in the picking must not cost an issue either. Too few passing reports
                                                # fail the usual selection in the same way, so that refusal stays what it was
        log.exception('engine: could not pick %s, using the usual selection', date)
        engine.save_spares(daily_release.root_for(date), date, now, [])
        return source_backed_selection(news, desk, cfg, sources, date, now, wanted=editor_pool()), dict(chosen_by='rules')
    if len(ids) < 50:
        raise ValueError(f'Only {len(valid)} of {len(candidates)} candidates have current, distinct '
                         'original reporting with substantial original-page text. Need 50. '
                         'Continuing collection on the next intake.')
    store_context(news, cfg, sources, date, now, ids + [s['id'] for s in spares], valid)
    engine.save_spares(daily_release.root_for(date), date, now, spares)
    # What the editor may choose from, best first: the paper, its spares, then whatever else passed the same checks.
    first = [*ids, *(s['id'] for s in spares)]
    return ids, dict(chosen_by='engine', spares=first[len(ids):], least=engine.minimum(desk),
                     order=[*first, *(s['id'] for s in plan['ranked'] if s['id'] in valid and s['id'] not in first)])


def swap_from_spares(news, desk, cfg, sources, date, now, bad, inputs, keep, exclude):
    """{bad id: prepared spare of the same category}, each checked again now. Empty when the engine is off or no spare fits."""
    base = daily_release.root_for(date)
    spares = [s for s in engine.load_spares(base, date) if s['id'] not in exclude]
    if not engine.on(desk) or not spares:
        return {}
    wanted = {s['id'] for s in spares}
    rows = [s for s in ranked_pool(news, desk, date, now) if s['id'] in wanted]
    good = screen_pool(news, desk, cfg, date, now, rows, needed=max(1, len(rows)), keep=keep,
                       preferred=[s['id'] for s in spares], report='spare-check.json')
    changes = engine.match_spares(bad, {s['id']: engine.category(s['category']) for s in inputs['stories']}, spares, good)
    store_context(news, cfg, sources, date, now, list(changes.values()), good)
    return changes


def replacements_for(news, desk, cfg, sources, date, now, bad, inputs, keep, exclude, preferred):
    """{bad id: new id}. Prepared spares first, then the wider pool, category by category, so no section shrinks."""
    if not engine.on(desk):
        found = source_backed_selection(news, desk, cfg, sources, date, now,
                                        exclude=exclude, keep=keep, needed=len(bad), preferred=preferred)
        return dict(zip(bad, found))
    changes = swap_from_spares(news, desk, cfg, sources, date, now, bad, inputs, keep, exclude)
    texts = {r['article_id']: r['excerpt'] for r in news.execute('SELECT article_id, excerpt FROM story_context')} if changes else {}
    rows = {r['id']: r for r in news.execute('SELECT id, canonical_url, title FROM articles')}
    known = lambda uid: dict(id=uid, link=rows[uid]['canonical_url'], title=rows[uid]['title'], text=texts.get(uid))
    keep, exclude = [*keep, *map(known, changes.values())], set(exclude) | set(changes.values())
    old = {s['id']: engine.category(s['category']) for s in inputs['stories']}
    left = {}
    for uid, why in bad.items():
        if uid not in changes and why not in engine.SOFT:
            left.setdefault(old[uid], []).append(uid)
    for section, uids in left.items():
        same = [s['id'] for s in ranked_pool(news, desk, date, now) if engine.category(s['section']) == section]
        found = source_backed_selection(news, desk, cfg, sources, date, now, exclude=exclude, keep=keep,
                                        needed=len(uids), preferred=[*(i for i in preferred if i in same), *same])
        changes.update(zip(uids, found))
        texts.update({r['article_id']: r['excerpt'] for r in news.execute('SELECT article_id, excerpt FROM story_context')})
        keep, exclude = [*keep, *map(known, found)], exclude | set(found)
    return changes


def snapshot(news, desk, date, now, evidence):
    from .intake_stats import scrape_run
    total = news.execute('SELECT COUNT(*) FROM articles').fetchone()[0]
    duplicates = news.execute("SELECT COUNT(*) FROM articles WHERE reject_reason LIKE 'duplicate_of:%'").fetchone()[0]
    expired = news.execute("SELECT COUNT(*) FROM articles WHERE status='expired' AND COALESCE(reject_reason,'') NOT LIKE 'duplicate_of:%'").fetchone()[0]
    off_brief = news.execute("SELECT COUNT(*) FROM articles WHERE status='rejected' AND COALESCE(reject_reason,'') NOT LIKE 'duplicate_of:%'").fetchone()[0]
    run = desk.execute('SELECT id,at,stats FROM runs ORDER BY id DESC LIMIT 1').fetchone()
    if run:
        # Intake may take minutes: its completed snapshot cannot predate the
        # recorded collection pass, even though selection used its start clock.
        now = max(now, datetime.fromisoformat(run['at'].replace('Z', '+00:00')))
    return dict(read=total, sources=news.execute('SELECT COUNT(DISTINCT source) FROM articles').fetchone()[0],
                duplicates=duplicates, unique=total-duplicates, expired=expired, off_brief=off_brief,
                on_brief=total-duplicates-expired-off_brief, scope='source_pool',
                snapshot_at=dk.stamp(now), intake_job=f"intake-run:{run['id']}" if run else None,
                intake_at=run['at'] if run else None, evidence=str(evidence), scrape=scrape_run(run))


def save_state(desk, date, status, detail, now, **fields):
    base = daily_release.root_for(date)
    path = base / 'preparation.json'
    previous = json.loads(path.read_text()) if path.exists() else {}
    due = dk.due_at(date, dk.get_settings(desk))
    row = dk.issue_row(desk, date)
    ready_at = datetime.fromisoformat(row['ready_at'].replace('Z', '+00:00')) if row and row['ready_at'] else None
    state = dict(previous, issue=date, status=status, detail=detail,
                 started_at=previous.get('started_at', dk.stamp(now)), checked_at=dk.stamp(now),
                 ready_by=dk.stamp(due-timedelta(hours=3)), release_at=dk.stamp(due),
                 deadline_missed=(ready_at or now) > due-timedelta(hours=3),
                 release_missed=now > due and status != 'live', **fields)
    write_feed(state, path)
    if status != 'release_failed' and (not row or row['state'] not in ('ready', 'live')):
        dk.set_issue(desk, date, error=None if status == 'ready' else f'{status}: {detail}'[:300])
    print(json.dumps(state), flush=True)
    return state


class IntakeInProgress(Exception):
    """The desk is refreshing the same feeds. Resume on the next preparation pass."""


def collect_if_due(news, desk, cfg, sources, date, now):
    recent = desk.execute('SELECT at FROM runs ORDER BY id DESC LIMIT 1').fetchone()
    automatic = int(dk.get_settings(desk)['auto_fetch_minutes'])
    interval = max(10, automatic or 120)
    if date >= STRICT_FROM:
        # A previous issue's scrape can still be inside the ordinary two-hour
        # polling interval. Don't freeze that old pool as the new day begins.
        interval = min(30, interval)
        job = desk.execute("SELECT status,started_at FROM jobs WHERE kind='intake' ORDER BY id DESC LIMIT 1").fetchone()
        if job and job['status'] == 'running':
            raise IntakeInProgress('The desk is collecting feeds. The next pass will use the completed run.')
        if automatic and job and job['started_at'] and (not recent or instant(recent['at']) <= now-timedelta(minutes=interval)):
            next_job = instant(job['started_at']) + timedelta(minutes=automatic)
            if timedelta(0) <= next_job-now <= timedelta(minutes=2):
                raise IntakeInProgress('The regular feed refresh is due within two minutes. Waiting for its results.')
    if not recent or instant(recent['at']) <= now-timedelta(minutes=interval):
        save_state(desk, date, 'collecting', 'Collecting and ranking configured sources on the VPS', now)
        if engine.on(desk):
            sources = engine.order_sources(sources)
        with timing.Log(daily_release.root_for(date)).stage('scraping', 'collect'):
            result = funnel.intake(news, cfg, sources, now, settings=dk.get_settings(desk), desk=desk)
        dk.record_run(desk, result['ingest'], datetime.now(timezone.utc))


def freeze(news, desk, cfg, sources, date, now):
    base = daily_release.root_for(date)
    frozen = base / 'issue.json'
    ids = dk.final_list(desk, date)
    if frozen.exists():
        feed = json.loads(frozen.read_text())
        if feed.get('issue') != date:
            raise ValueError('Frozen draft date does not match')
        items = unique_items(feed)
        require_count(items, key='id')
        frozen_ids = [s['id'] for s in items]
        if ids and ids != frozen_ids:
            raise ValueError('Desk choices and frozen draft differ; refusing to replace either')
        ids = frozen_ids
    elif not ids:
        # Rules only: routine intake/ranking has no model or desktop dependency.
        collect_if_due(news, desk, cfg, sources, date, now)
        try:                                    # the fact-checkers' verdicts, before anything is picked. Trouble there never stops the paper
            verify.run(news, desk, cfg, date, now, list(ranked_pool(news, desk, date, now, hold=False)))      # all of them, also those already held
        except Exception:
            log.exception('verify: the fact-check for %s could not run', date)
        # A wider checked pool than fifty lets the editor choose, and gives spares for a report that fails its review.
        with timing.Log(base).stage('source_checks', 'screen'):
            if date >= STRICT_FROM and engine.on(desk):
                ids, chosen = engine_selection(news, desk, cfg, sources, date, now)
            else:
                ids, chosen = source_backed_selection(news, desk, cfg, sources, date, now, wanted=editor_pool()), dict(chosen_by='rules')
                if date >= STRICT_FROM:
                    engine.shadow(news, desk, list(ranked_pool(news, desk, date, now)), ids, base, date, now)
        write_feed(dict(issue=date, ids=ids, **chosen), base/'intake-selection.json')
    rows = {r['id']: dict(r) for r in news.execute('SELECT * FROM articles')}
    items = [rows[i] for i in ids]
    require_count(items, key='id')
    due = dk.due_at(date, dk.get_settings(desk))
    if any(not eligible(s, date, now, due) for s in items):
        raise ValueError('Frozen list has a stale, future or unresolved source; editorial repair required')
    reserved_ids, reserved_urls, reserved_titles = occupied(desk, date)
    if any(i in reserved_ids or identity(rows[i])[1] in reserved_urls or identity(rows[i])[2] in reserved_titles for i in ids):
        raise ValueError('A frozen story already belongs to another edition')
    # A retry must never recut: that would delete cached Listen/translation assets.
    if not frozen.exists():
        funnel.cut_list(news, cfg, date, ids, now, sources, out_root=dk.out_dir())
    row = dk.issue_row(desk, date)
    dk.set_issue(desk, date, state='finalized', list=json.dumps(ids),
                 finalized_at=row['finalized_at'] if row and row['finalized_at'] else dk.stamp(now))
    stats_path = base / 'intake-stats.json'
    if not stats_path.exists():
        write_feed(snapshot(news, desk, date, now, stats_path), stats_path)
    return ids


def prepare_inputs(news, desk, cfg, sources, date, ids, now, *, revision=None):
    base = daily_release.root_for(date)
    path = base / 'editorial-input.json'
    if path.exists() and revision is None:
        saved = json.loads(path.read_text())
        if saved['ranked_ids'] != ids:
            raise ValueError('Editorial input does not match the frozen list')
        return saved
    save_state(desk, date, 'fetching_context', f'Fetching original-page context for {len(ids)} frozen articles', now)
    fetcher = LiveFetcher(cfg)
    try:
        with timing.Log(base).stage('source_checks', 'context'):
            context.ensure_context(news, fetcher, ids, sources, date, now=now)
    finally:
        fetcher.close()
    previous = {s['id']: {k: v for k, v in s.items() if k != 'picture'}
                for s in [*revision['stories'], *revision.get('spares', [])]} if revision else {}

    def handoff(uid):
        if uid in previous:
            return previous[uid]
        article = dict(news.execute('SELECT * FROM articles WHERE id=?', (uid,)).fetchone())
        ctx = news.execute('SELECT * FROM story_context WHERE article_id=?', (uid,)).fetchone()
        images = [dict(r) for r in news.execute('SELECT * FROM story_images WHERE article_id=?', (uid,))]
        evidence = dict(id=uid, canonical_url=article['canonical_url'], source=article['source'],
                        reported_published_at=article['published_at'], original_date_verified=False,
                        source_accessible=bool(ctx and ctx['words'] >= 120),
                        excerpt=ctx['excerpt'] if ctx else '', words=ctx['words'] if ctx else 0,
                        fetched_at=ctx['fetched_at'] if ctx else None, images=images)
        check = base/'source-screen'/f'{uid}.json'
        if check.is_file():
            checked = json.loads(check.read_text())
            if checked.get('url') == article['canonical_url'] and checked.get('published'):
                evidence.update(source_published_at=checked['published'], timestamp_field=checked['field'],
                                source_checked_at=checked['checked'], source_text_hash=checked['text_hash'])
        evidence_path = base / 'source-evidence' / f'{uid}.json'
        write_feed(evidence, evidence_path)
        return dict(id=uid, title=article['title'], source_url=article['canonical_url'],
                    source=article['source'], reported_published_at=article['published_at'],
                    summary=article['summary'], category=article['category'], score=article['score'],
                    evidence=str(evidence_path), source_words=evidence['words'],
                    source_published_at=evidence.get('source_published_at'),
                    requires_original_date_verification=True)

    stories = [handoff(uid) for uid in ids]
    result = dict(issue=date, edition_type='daily', language='en', ranked_ids=ids, stories=stories,
                  intake_stats=json.loads((base/'intake-stats.json').read_text()),
                  output_plan=str(base/'editorial-plan.json'),
                  instructions='Verify original publication dates and evidence. Paraphrase substantive English articles with subject-first headlines, country/economy tags, What happened and Why it matters. '
                               f'{DOLLAR_RULE} Follow VIDEO_RULES.md for three rendered roundups of the top 30. Do not publish or send mail from the editorial worker.')
    spares = [s for s in engine.load_spares(base, date) if s['id'] not in ids]
    if spares:
        # Not part of the edition: ranked_ids and stories stay exactly the paper's 50.
        result['spares'] = [dict(handoff(s['id']), picture=s.get('picture')) for s in spares]
        result['spares_instructions'] = ('Private spares. Verify and paraphrase each one like a story and keep it under spare_stories '
            'in the editorial plan, never in stories, the paper, Listen, films or email. See DAILY_EDITION.md, Prepared spares.')
    if revision is None:
        write_feed(result, path)
    return result


def replace_invalid_sources(news, desk, cfg, sources, date, now):
    """Replace identified bad private sources only. A new review is mandatory afterwards."""
    base = daily_release.root_for(date)
    ids = dk.final_list(desk, date)
    if not ids or not (base/'editorial-input.json').is_file():
        return
    def load(name):
        return json.loads((base/name).read_text())
    inputs = load('editorial-input.json')
    if inputs.get('ranked_ids') != ids or inputs.get('issue') != date:
        raise ValueError('Private editorial input and desk choices differ')
    prior_review = load('editorial-source-review.json') if (base/'editorial-source-review.json').exists() else {}
    review = prior_review
    if review.get('issue') != date or review.get('ranked_ids') != ids:
        review = {}
    bad = {}
    if review.get('publication_blocked'):
        for key in ('invalid_source_ids', 'original_date_metadata_missing_ids', 'source_inaccessible_ids',
                    'examples_outside_24h_ids', 'stale_source_ids', 'duplicate_report_ids'):
            bad.update({uid: key for uid in review.get(key, []) if uid in ids})
        if engine.on(desk):                     # the story is sound but its picture or clip is not: only a prepared spare replaces it
            for key in engine.SOFT:
                bad.update({uid: key for uid in review.get(key, []) if uid in ids and uid not in bad})
    due = dk.due_at(date, dk.get_settings(desk))
    for s in inputs['stories']:
        stamp = s.get('source_published_at')
        if stamp and not in_window(instant(stamp), now, due):
            bad[s['id']] = 'outside_original_date_window'
    bad = {uid: bad[uid] for uid in ids if uid in bad}
    if not bad:
        return
    frozen = load('issue.json')
    if frozen.get('issue') != date or [s['id'] for s in unique_items(frozen)] != ids:
        raise ValueError('Frozen draft differs from the list under review')
    previous = set(review.get('previously_rejected_ids', []))
    for record in (base/'selection-revisions').glob('*/replacement-record.json'):
        previous.update(json.loads(record.read_text()).get('previously_rejected_ids', []))
    keep = []
    for s in inputs['stories']:
        uid = s['id']
        if uid not in bad:
            evidence = base/'source-evidence'/f'{uid}.json'
            saved = json.loads(evidence.read_text()) if evidence.exists() else {}
            keep.append(dict(id=uid, link=s['source_url'], title=s['title'], text=saved.get('excerpt'),
                             text_hash=saved.get('source_text_hash')))
    collect_if_due(news, desk, cfg, sources, date, now)
    changes = replacements_for(news, desk, cfg, sources, date, now, bad, inputs, keep, previous.union(ids),
                               review.get('preferred_candidate_ids', ()))
    if not changes:
        return
    spares = engine.load_spares(base, date)
    from_spares = {s['id'] for s in spares}.intersection(changes.values())
    unchanged = [uid for uid in bad if uid not in changes]         # no spare with a picture: it stays and runs as text
    bad = {uid: why for uid, why in bad.items() if uid in changes}
    revised = [changes.get(uid, uid) for uid in ids]
    handoff = prepare_inputs(news, desk, cfg, sources, date, revised, now, revision=inputs)
    records = [dict(old_id=uid, new_id=changes[uid], reason=bad[uid], position=i+1,
                    recheck_video=i<30) for i, uid in enumerate(ids) if uid in bad]
    if engine.on(desk):
        for r in records:
            r.update(prepared_spare=r['new_id'] in from_spares, films_to_render_again=engine.films_with(base, r['old_id']))
    pending = dict(issue=date, ranked_ids=revised, original_ranked_ids=ids, replacements=records,
                   previously_rejected_ids=sorted(previous.union(bad)), checked_at=dk.stamp(now),
                   publication_blocked=True, detail=f'Replaced {len(bad)} private reports. Review the updated '
                   'sources, text, category fit, affected film chapters and Listen before staging.')
    if unchanged:
        pending['kept_as_text_ids'] = unchanged
    commit_list(news, desk, cfg, sources, date, revised, now, was=ids, inputs=inputs, frozen=frozen, prior_review=prior_review,
                handoff=handoff, review=pending,
                spares=[s for s in spares if s['id'] not in from_spares] if from_spares else None)


def commit_list(news, desk, cfg, sources, date, revised, now, *, was, inputs, frozen, prior_review, handoff, review, spares=None):
    """Swap the private list, its draft and its editorial input together, or not at all."""
    base = daily_release.root_for(date)
    def load(name):
        return json.loads((base/name).read_text())
    # Never run cut_list on an existing issue: it clears translations and cached audio.
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        fresh = funnel.cut_list(news, cfg, date, revised, now, sources, out_root=tmp)
        items = unique_items(fresh)
        require_count(items, key='id')
        if [s['id'] for s in items] != revised:
            raise ValueError('Candidate changed during source repair')
    with db.transaction(desk):
        row = dk.issue_row(desk, date)
        current_review = load('editorial-source-review.json') if (base/'editorial-source-review.json').exists() else {}
        if (row['held'] or row['state'] != 'finalized' or dk.is_live_on_site(date)
                or daily_release.pending(date) or dk.final_list(desk, date) != was
                or load('editorial-input.json') != inputs or load('issue.json') != frozen
                or current_review != prior_review):
            raise ValueError('Desk or issue changed while finding alternatives. Recheck the private draft.')
        backup = base/'selection-revisions'/now.strftime('%Y%m%dT%H%M%S%fZ')
        backup.mkdir(parents=True)
        for name in ('issue.json', 'editorial-input.json', 'editorial-source-review.json', 'intake-stats.json', 'spares.json'):
            if (base/name).is_file():
                shutil.copy2(base/name, backup/name)
        write_feed(review, backup/'replacement-record.json')
        try:
            # Old editorial and media inputs remain intact for reuse and inspection.
            # Their list cannot be staged until it matches the revised handoff.
            write_feed(review, base/'editorial-source-review.json')
            write_feed(fresh, base/'issue.json')
            write_feed(handoff, base/'editorial-input.json')
            if spares is not None:
                engine.save_spares(base, date, now, spares)
            dk.set_issue(desk, date, list=json.dumps(revised))
        except BaseException:
            for name in ('issue.json', 'editorial-input.json', 'editorial-source-review.json', 'spares.json'):
                if (backup/name).exists():
                    write_feed(json.loads((backup/name).read_text()), base/name)
                else:
                    (base/name).unlink(missing_ok=True)
            raise


@contextmanager
def preparation_lock(wait=0):
    """One process at a time changes a private issue. wait: seconds to try before giving up with BlockingIOError."""
    dk.data_dir().mkdir(parents=True, exist_ok=True)
    with (dk.data_dir()/'.daily-preparation.lock').open('a') as lock:
        end = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    raise
                time.sleep(1)
        yield


def choose_selection(date, ids, now, *, rejected=(), detail='Chosen and reviewed by the editor'):
    """Put the editor's reviewed fifty in the place of the rules' draft, in the editor's order.

    Every story must come from the checked pool. A list the owner chose may be put in order but never exchanged.
    """
    with preparation_lock(wait=900):
        desk, base = dk.connect(), daily_release.root_for(date)
        def load(name, default=None):
            return json.loads((base/name).read_text()) if (base/name).exists() else default
        was, inputs, frozen = dk.final_list(desk, date), load('editorial-input.json'), load('issue.json')
        prior = load('editorial-source-review.json', {})
        if was == ids and inputs['ranked_ids'] == ids and not prior.get('publication_blocked'):
            return False
        if not was or not inputs or inputs['ranked_ids'] != was:
            raise ValueError('The private list and its editorial input differ')
        if len(ids) != len(set(ids)) or len(ids) < 50:
            raise ValueError('The editor must choose at least 50 different stories')
        marker = load('intake-selection.json', {})
        if marker.get('chosen_by') not in ('rules', 'engine') and set(ids) != set(was):
            raise ValueError('The owner chose this list; the editor may only put it in order')
        pool = set(load('candidate-check.json', {}).get('dated_candidate_ids', [])) | set(marker.get('order', [])) | set(was)
        if not set(ids) <= pool:
            raise ValueError('The editor chose a story outside the checked pool')
        cfg = dataclasses.replace(load_config(), funnel_evaluator_command=())
        sources, news = sourcelist.effective(desk), db.connect(dk.data_dir()/'news.db')
        due = dk.due_at(date, dk.get_settings(desk))
        used_ids, used_urls, used_titles = occupied(desk, date)
        checked = {}
        for uid in ids:
            row = dict(news.execute('SELECT * FROM articles WHERE id=?', (uid,)).fetchone())
            _, url, title = identity(row)
            if uid in used_ids or url in used_urls or title in used_titles or not eligible(row, date, now, due):
                raise ValueError(f'A chosen story is no longer current or already used: {uid}')
            saved = load(f'source-screen/{uid}.json', {})
            if uid not in was and saved.get('article'):
                checked[uid] = saved['article']
        if checked:
            fetcher = LiveFetcher(cfg)
            try:
                context.ensure_context(news, fetcher, list(checked), sources, date, now=now, checked_articles=checked)
            finally:
                fetcher.close()
        handoff = prepare_inputs(news, desk, cfg, sources, date, ids, now, revision=inputs)
        review = dict(issue=date, ranked_ids=ids, original_ranked_ids=was, checked_at=dk.stamp(now), publication_blocked=False,
                      previously_rejected_ids=sorted(set(prior.get('previously_rejected_ids', [])).union(rejected)), detail=detail)
        commit_list(news, desk, cfg, sources, date, ids, now, was=was, inputs=inputs, frozen=frozen, prior_review=prior,
                    handoff=handoff, review=review)
        return True


def refresh_shortfall(news, desk, cfg, date, now, review):
    """Screen newly collected alternatives for the editor, never approve or replace the paper."""
    if date < STRICT_FROM or not review.get('source_shortfall') or not review.get('checked_at'):
        return
    base = daily_release.root_for(date)
    report = base/'candidate-check.json'
    if not report.is_file() or (base/'editorial-plan.json').exists() or (base/'edition-ready.json').exists():
        return
    job = desk.execute("SELECT id, status, started_at, ended_at FROM jobs WHERE kind='intake' ORDER BY id DESC LIMIT 1").fetchone()
    if not job or job['status'] != 'done' or not job['started_at'] or not job['ended_at']:
        return
    before = json.loads(report.read_text())
    if before.get('issue') != date or not before.get('checked_at'):
        return
    try:
        checked = max(instant(review['checked_at']), instant(before['checked_at']))
        if not checked < instant(job['started_at']) <= instant(job['ended_at']) <= now:
            return
    except (ValueError, OverflowError):
        return

    # A full pass can take minutes. Keep the previous audit readable until
    # every batch is complete. The normal preparation lock serializes passes.
    rejected = set(review.get('previously_rejected_ids') or ())
    candidates = [r for r in ranked_pool(news, desk, date, now) if r['id'] not in rejected]
    if not candidates:
        return
    staged = base/'.shortfall-check.json'
    try:
        with timing.Log(base).stage('source_checks', 'new intake during source review'):
            screen_pool(news, desk, cfg, date, now, candidates, needed=EDITOR_POOL, report=staged.name)
        row = dk.issue_row(desk, date)
        if (not row or row['held'] or row['state'] != 'finalized' or dk.is_live_on_site(date)
                or (base/'editorial-plan.json').exists() or (base/'edition-ready.json').exists()
                or dk.final_list(desk, date) != review['ranked_ids']
                or json.loads((base/'editorial-source-review.json').read_text()) != review
                or json.loads(report.read_text()) != before):
            return
        write_feed(before, base/'source-rechecks'/f"before-intake-{job['id']}.json")
        staged.replace(report)
    finally:
        staged.unlink(missing_ok=True)


def widen_pool(date, now, *, exclude=()):
    """Look for more checked reports when the pool cannot fill the paper. The list and its draft stay as they are."""
    with preparation_lock(wait=900):
        desk = dk.connect()
        cfg = dataclasses.replace(load_config(), funnel_evaluator_command=())
        sources, news = sourcelist.effective(desk), db.connect(dk.data_dir()/'news.db')
        collect_if_due(news, desk, cfg, sources, date, now)
        with timing.Log(daily_release.root_for(date)).stage('source_checks', 'more reports'):
            source_backed_selection(news, desk, cfg, sources, date, now, exclude=exclude, needed=1, wanted=EDITOR_POOL)


def flag_sources(date, bad, now, detail):
    """Tell daily preparation which reports of an owner-chosen list failed. It replaces only those (replace_invalid_sources)."""
    with preparation_lock(wait=900):
        desk, base = dk.connect(), daily_release.root_for(date)
        path = base/'editorial-source-review.json'
        prior = json.loads(path.read_text()) if path.exists() else {}
        write_feed(dict(issue=date, ranked_ids=dk.final_list(desk, date), publication_blocked=True, detail=detail,
                        checked_at=dk.stamp(now), invalid_source_ids=sorted(bad),
                        previously_rejected_ids=prior.get('previously_rejected_ids', [])), path)


def recover_expired_release(desk, date, now):
    """A late, failed release must not leave a stale private manifest stuck on 'ready'."""
    base = daily_release.root_for(date)
    manifest_path, review_path = base/'edition-ready.json', base/'editorial-source-review.json'
    with (dk.data_dir()/'daily-release.lock').open('a') as lock, db.transaction(desk):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        row = dk.issue_row(desk, date)
        if (not row or date < STRICT_FROM or row['state'] != 'failed' or row['held']
                or dk.is_live_on_site(date) or not daily_release.pending(date)):
            return False
        manifest = json.loads(manifest_path.read_text())
        source_path = base/'ready-source-dates.json'
        source_bytes = source_path.read_bytes()
        if hashlib.sha256(source_bytes).hexdigest() != manifest.get('source_dates_sha256'):
            raise ValueError('Original publication evidence changed after staging')
        ids = dk.final_list(desk, date)
        inputs = json.loads((base/'editorial-input.json').read_text())
        dates = json.loads(source_bytes)
        if (not ids or set(dates) != set(ids) or inputs.get('issue') != date
                or inputs.get('ranked_ids') != ids or manifest.get('format') != 'roundups'):
            raise ValueError('Release evidence does not match the frozen selection')
        old = json.loads(review_path.read_text()) if review_path.exists() else {}
        if old and (old.get('issue') != date or old.get('ranked_ids') != ids):
            raise ValueError('Source review changed after staging')
        due = dk.due_at(date, dk.get_settings(desk))
        expired = [uid for uid in ids if not in_window(instant(dates[uid]), now, due)]
        if not expired:
            return False
        backup = base/'selection-revisions'/now.strftime('%Y%m%dT%H%M%S%fZ-expired')
        backup.mkdir(parents=True)
        for path in (manifest_path, source_path, review_path):
            if path.exists():
                shutil.copy2(path, backup/path.name)
        flagged = dict(old, issue=date, ranked_ids=ids, publication_blocked=True,
                       stale_source_ids=sorted(set(expired).union(old.get('stale_source_ids', []))),
                       detail='Original reports expired before release. Recheck replacements and affected media.')
        try:
            write_feed(flagged, review_path)
            write_feed(dict(manifest, state='expired', expired_at=dk.stamp(now)), manifest_path)
            dk.set_issue(desk, date, state='finalized', ready_at=None, go_now=0)
        except BaseException:
            write_feed(manifest, manifest_path)
            if old:
                write_feed(old, review_path)
            else:
                review_path.unlink(missing_ok=True)
            raise
        return True


def run(date=None, *, now=None):
    fixed_clock = now is not None
    now = now or datetime.now(timezone.utc)
    current = lambda: now if fixed_clock else datetime.now(timezone.utc)
    date = date or target_date(now)
    datetime.strptime(date, '%Y-%m-%d')
    dk.data_dir().mkdir(parents=True, exist_ok=True)
    with (dk.data_dir()/'.daily-preparation.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return dict(issue=date, status='busy', detail='Another preparation pass is running')
        desk = dk.connect()
        base = daily_release.root_for(date)
        row = dk.issue_row(desk, date)
        if dk.is_live_on_site(date) or row and row['state'] == 'live':
            return dict(issue=date, status='live')
        if row and row['held']:
            return save_state(desk, date, 'held', 'Owner hold; no collection or draft changes', now)
        try:
            if daily_release.pending(date):
                if row and row['state'] == 'failed' and date >= STRICT_FROM:
                    if not recover_expired_release(desk, date, now):
                        return save_state(desk, date, 'release_failed',
                                          row['error'] or 'Release failed. Review the private manifest.', now)
                    row = dk.issue_row(desk, date)
                else:
                    return save_state(desk, date, 'ready', 'Validated manifest is waiting for the release clock', now)
            if row and row['state'] in ('ready', 'building'):
                raise ValueError('Existing ready/building desk job has no grouped manifest; refusing to replace it')
            cfg = dataclasses.replace(load_config(), funnel_evaluator_command=())
            sources = sourcelist.effective(desk)
            news = db.connect(dk.data_dir()/'news.db')
            review_path = base/'editorial-source-review.json'
            if date >= STRICT_FROM:
                replace_invalid_sources(news, desk, cfg, sources, date, now)
            if review_path.exists():
                review = json.loads(review_path.read_text())
                frozen_ids = dk.final_list(desk, date)
                if (len(frozen_ids) >= 50 and review.get('issue') == date
                        and review.get('ranked_ids') == frozen_ids and review.get('publication_blocked') is True):
                    refresh_shortfall(news, desk, cfg, date, now, review)
                    return save_state(desk, date, 'blocked_source_review',
                        str(review.get('detail') or 'Original-source review has unresolved publication blockers')[:500],
                        current(), source_review=str(review_path), selected_count=len(frozen_ids))
            ids = freeze(news, desk, cfg, sources, date, now)
            inputs = prepare_inputs(news, desk, cfg, sources, date, ids, current())
            if review_path.exists():
                review = json.loads(review_path.read_text())
                if (review.get('issue') == date and review.get('ranked_ids') == ids
                        and review.get('publication_blocked') is True):
                    return save_state(desk, date, 'blocked_source_review',
                        str(review.get('detail') or 'Original-source review has unresolved publication blockers')[:500],
                        current(), source_review=str(review_path), selected_count=len(ids))
            grouped = base/'grouped-public'
            plan = base/'editorial-plan.json'
            if not (grouped/'issues'/date/'issue.json').exists() and plan.exists():
                from .review_edition import build
                authored = json.loads(plan.read_text())
                if authored.get('issue') != date or authored.get('edition_type') != 'daily' or [s['id'] for s in authored['stories']] != ids:
                    raise ValueError('Editorial plan must preserve the frozen dated ranking')
                save_state(desk, date, 'assembling', 'Building newspaper and full Listen from editorial/video outputs', current())
                with timing.Log(base).stage('assembly', 'paper'):
                    build(plan, grouped)
            if (grouped/'issues'/date/'issue.json').exists():
                save_state(desk, date, 'validating', 'Checking the complete paper, Listen, roundups and compressed delivery', current())
                with timing.Log(base).stage('validation', 'release checks'):
                    daily_release.prepare(date, grouped_root=grouped)
                timing.Log(base).milestone('ready')
                return save_state(desk, date, 'ready', 'Validated private manifest staged for the release clock', current())
            thin = sum(s['source_words'] < 120 for s in inputs['stories'])
            return save_state(desk, date, 'awaiting_editorial',
                              f'{len(ids)} articles frozen; {len(ids)-thin} have substantial original-page context. '
                              'Editorial paraphrasing, original-date verification and rendered roundups are pending. '
                              + ('The production worker (bought-production) continues from here.' if switch.makes_this_edition()
                                 else 'No server editorial/video worker is configured.'), current(),
                              selected_count=len(ids), thin_sources=thin,
                              **({'spares': len(inputs['spares'])} if inputs.get('spares') else {}), editorial_input=str(base/'editorial-input.json'))
        except IntakeInProgress as pending:
            return save_state(desk, date, 'collecting', str(pending), current())
        except Exception as exc:
            save_state(desk, date, 'blocked', f'{type(exc).__name__}: {exc}'[:500], current())
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['run', 'status'])
    parser.add_argument('--issue')
    args = parser.parse_args()
    if args.action == 'status':
        date = args.issue or target_date(datetime.now(timezone.utc), dk.get_settings(dk.connect()))
        path = daily_release.root_for(date)/'preparation.json'
        result = json.loads(path.read_text()) if path.exists() else dict(issue=date, status='not_started')
    else:
        now = datetime.now(timezone.utc)
        settings = dk.get_settings(dk.connect())
        dates = [args.issue or target_date(now, settings)]
        today = now.astimezone(ZoneInfo(dk.ZONES[settings['publish_zone']])).date().isoformat()
        # An unfinished late edition still gets assembly/retry passes after
        # tomorrow's collection window opens. One must not starve the other.
        if not args.issue and dates[0] != today and daily_release.root_for(today).exists():
            dates.insert(0, today)
        results = []
        for date in dates:
            try:
                results.append(run(date))
            except Exception as exc:
                results.append(dict(issue=date, status='blocked', detail=str(exc)))
        print(json.dumps(results), flush=True)
        return 0 if all(r['status'] in ('ready', 'live', 'held', 'busy', 'collecting') for r in results) else 2
    print(json.dumps(result), flush=True)
    return 0 if result['status'] in ('ready', 'live', 'held', 'busy') else 2


if __name__ == '__main__':
    raise SystemExit(main())
