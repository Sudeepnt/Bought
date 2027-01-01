"""No network requests, public pages, or email sends in these tests."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from pipeline import daily_prepare as prep, daily_release, db, desk as dk
from pipeline.config import Config
from pipeline.editorial import source_dates as dates
from pipeline.output import write_feed

DAY = '2026-12-31'
NOW = datetime(2026, 12, 30, 10, tzinfo=timezone.utc)
DUE = datetime(2026, 12, 30, 19, 10, tzinfo=timezone.utc)
TS = '2026-12-30T08:00:00+00:00'
TAG = '<meta property="article:published_time" content="' + TS + '">'


def original(html):
    parser = dates.PublicationTime()
    parser.feed(html)
    parser.close()
    return parser.result()


def test_distinguish_article_from_updates_embedded_videos_and_relative_links():
    ld = '<script type="application/ld+json">{"@graph":[' \
         '{"@type":"NewsArticle","datePublished":"2026-12-30T13:30:00+05:30",' \
         '"dateModified":"2026-12-30T11:00:00Z","relatedLink":{"@type":"Article","datePublished":"2020-01-01T00:00:00Z"}},' \
         '{"@type":"VideoObject","datePublished":"2023-12-29T00:00:00Z"}]}</script>'
    assert original(ld)[0] == TS
    assert original(TAG + ld)[0] == TS
    assert original(TAG + ld.replace('13:30', '14:30'))[1] == 'conflicting_original_timestamps'
    assert original('<time itemprop="datePublished" datetime="' + TS + '"></time>')[0] == TS
    for value in ['<meta property="article:modified_time" content="' + TS + '">',
                  '<time datetime="' + TS + '"></time>', TAG.replace(TS, '2026-12-30'),
                  TAG.replace(TS, '2026-12-30T08:00:00'), '<script type="application/ld+json">{</script>']:
        assert original(value)[1] == 'no_original_timestamp'


def test_final_gate_checks_due_instant_and_late_release_again():
    edge = DUE - timedelta(days=1)
    dates.require_dates({'a': edge.isoformat()}, ['a'], NOW, DUE)
    with pytest.raises(ValueError, match='24 hours'):
        dates.require_dates({'a': edge.isoformat()}, ['a'], DUE + timedelta(seconds=1), DUE)
    for stamp in [edge-timedelta(seconds=1), NOW+timedelta(seconds=1)]:
        with pytest.raises(ValueError, match='24 hours'):
            dates.require_dates({'a': stamp.isoformat()}, ['a'], NOW, DUE)
    with pytest.raises(ValueError, match='cover'):
        dates.require_dates({}, ['missing'], NOW, DUE)


def body(n):
    return '<article><p>Original article ' + str(n) + '. ' + (
        'The company documented the release and identified limits on its initial use. ' * 13) + '</p></article>'


@pytest.fixture
def pool(tmp_path, monkeypatch):
    for key in ('DATA', 'OUT', 'PUBLIC'):
        monkeypatch.setenv('BOUGHT_' + key, str(tmp_path/key))
    news = db.connect(dk.data_dir()/'news.db')
    desk = dk.connect()
    dk.save_settings(desk, dict(publish_time='08:55', publish_zone='NZ-CHAT', auto_fetch_minutes='120'))
    rows = {}
    visits = []

    def add(n):
        news.execute('INSERT INTO articles (id,canonical_url,source,category,source_weight,title,summary,'
                     'published_at,fetched_at,score) VALUES (?,?,?,?,?,?,?,?,?,?)',
                     (f'a{n:03}', f'https://publisher.test/news/{n}', 'Outlet', 'Technology', 4,
                      f'Product number {n} goes on sale', 'Source summary', TS, TS, 1000-n))
        rows[n] = TAG + body(n)

    for i in range(65):
        add(i)

    class FakeFetcher:
        def __init__(self, cfg):
            pass
        def page(self, url, **kwargs):
            i = int(url.split('/')[-1])
            visits.append(i)
            if isinstance(rows[i], Exception):
                raise rows[i]
            return rows[i]
        def close(self):
            pass

    monkeypatch.setattr(prep, 'LiveFetcher', FakeFetcher)
    monkeypatch.setattr(prep, 'load_config', Config)
    monkeypatch.setattr(prep.sourcelist, 'effective', lambda desk: [])
    monkeypatch.setattr(prep.funnel, 'intake', lambda *a, **kw: {'ingest': {'test': {'new': 0, 'seen': len(rows)}}})
    dk.record_run(desk, {'test': {'new': 65, 'seen': 65}}, NOW-timedelta(minutes=1))
    return news, desk, daily_release.root_for(DAY), rows, add, visits


def test_goes_past_200_without_images_or_a_date_in_the_headline(pool):
    news, desk, base, rows, add, visits = pool
    for i in range(65, 256):
        add(i)
    for i in range(200):
        rows[i] = TAG.replace(TS, '2025-12-30T08:00:00Z') + body(i)
    rows.update({200: None, 201: TimeoutError('no response'), 202: TAG+'<p>Too thin</p>',
                 203: body(203), 204: TAG.replace(TS, '2026-12-30T11:00:00Z')+body(204), 205: rows[206]})
    assert prep.run(DAY, now=NOW)['status'] == 'awaiting_editorial'
    assert len(visits) == 256
    ids = dk.final_list(desk, DAY)
    assert len(ids) == 50 and ids[0] == 'a205' and 'a206' not in ids and ids[-1] == 'a255'
    report = json.loads((base/'candidate-check.json').read_text())
    assert report['exclusion_counts'] == dict(outside_original_date_window=201,
        unavailable=1, thin_source=1, no_original_timestamp=1, duplicate_report=1, **{'page_error:TimeoutError': 1})
    inputs = json.loads((base/'editorial-input.json').read_text())
    assert all(s['source_published_at'] == TS and s['requires_original_date_verification'] for s in inputs['stories'])
    assert not dk.public_dir().exists()
    assert not daily_release.pending(DAY)


def test_shortfall_keeps_selection_private_then_recovers_a_transient_page(pool):
    news, desk, base, rows, add, visits = pool
    for i in range(49, 65):
        rows[i] = None
    with pytest.raises(ValueError, match='Only 49'):
        prep.run(DAY, now=NOW)
    assert not dk.final_list(desk, DAY) and not (base/'issue.json').exists()
    rows[49] = TAG+body(49)
    with pytest.raises(ValueError, match='Only 49'):
        prep.run(DAY, now=NOW+timedelta(minutes=5))
    assert len(visits) == 65
    assert prep.run(DAY, now=NOW+timedelta(minutes=31))['status'] == 'awaiting_editorial'
    assert len(visits) == 81 and len(dk.final_list(desk, DAY)) == 50
    assert not dk.public_dir().exists()


def test_private_repair_keeps_good_order_stats_and_media_and_requires_new_review(pool):
    news, desk, base, rows, add, visits = pool
    prep.run(DAY, now=NOW)
    ids = dk.final_list(desk, DAY)
    snapshot = (base/'intake-stats.json').read_bytes()
    audio = base/'media/podcast.mp3'
    audio.parent.mkdir()
    audio.write_bytes(b'original')
    old = (base/'issue.json').read_bytes()
    path = base/'editorial-source-review.json'
    write_feed(dict(issue=DAY, ranked_ids=ids, publication_blocked=True,
                    source_inaccessible_ids=[ids[0]], invalid_source_ids=[ids[40]]), path)
    outcome = prep.run(DAY, now=NOW+timedelta(minutes=5))
    assert outcome['status'] == 'blocked_source_review'
    revised = dk.final_list(desk, DAY)
    assert revised == ['a050', *ids[1:40], 'a051', *ids[41:]]
    assert (base/'intake-stats.json').read_bytes() == snapshot and audio.read_bytes() == b'original'
    assert next((base/'selection-revisions').glob('*/issue.json')).read_bytes() == old
    assert json.loads((base/'editorial-input.json').read_text())['ranked_ids'] == revised
    review = json.loads(path.read_text())
    assert review['publication_blocked'] and [r['recheck_video'] for r in review['replacements']] == [True, False]
    assert prep.run(DAY, now=NOW+timedelta(minutes=10))['status'] == 'blocked_source_review'
    assert dk.final_list(desk, DAY) == revised and len(visits) == 65
    assert not dk.public_dir().exists() and not daily_release.pending(DAY)


@pytest.mark.parametrize('state', ['held', 'live'])
def test_private_recovery_never_touches_live_or_held_issues(pool, state):
    news, desk, base, rows, add, visits = pool
    prep.run(DAY, now=NOW)
    before = (base/'issue.json').read_bytes()
    ids = dk.final_list(desk, DAY)
    write_feed(dict(issue=DAY, ranked_ids=ids, publication_blocked=True,
                    invalid_source_ids=ids), base/'editorial-source-review.json')
    dk.set_issue(desk, DAY, **({'held': 1} if state == 'held' else {'state': 'live'}))
    assert prep.run(DAY, now=NOW+timedelta(minutes=1))['status'] == state
    assert (base/'issue.json').read_bytes() == before and dk.final_list(desk, DAY) == ids
    assert len(visits) == 65


def test_approved_changes_do_not_allow_publication_of_an_old_selection(pool):
    news, desk, base, rows, add, visits = pool
    prep.run(DAY, now=NOW)
    ids = dk.final_list(desk, DAY)
    write_feed(dict(issue=DAY, ranked_ids=ids, publication_blocked=True, invalid_source_ids=[ids[0]]),
               base/'editorial-source-review.json')
    grouped = base/'grouped-public'
    write_feed(dict(issue=DAY), grouped/'issues'/DAY/'issue.json')
    write_feed(dict(source_dates=dict.fromkeys(ids, TS)), grouped/'review-evidence.json')
    prep.run(DAY, now=NOW+timedelta(minutes=1))
    with pytest.raises(ValueError, match='corrected private selection'):
        daily_release.prepare(DAY, grouped_root=grouped, now=NOW+timedelta(minutes=2))
    assert not daily_release.pending(DAY)


def test_failed_replacement_preserves_existing_draft(pool):
    news, desk, base, rows, add, visits = pool
    dk.save_settings(desk, dict(engine_mode='shadow'))        # the usual ranking's replacements; the engine's are in test_engine.py
    prep.run(DAY, now=NOW)
    ids = dk.final_list(desk, DAY)
    write_feed(dict(issue=DAY, ranked_ids=ids, publication_blocked=True, invalid_source_ids=ids[:20]),
               base/'editorial-source-review.json')
    before = {f: (base/f).read_bytes() for f in ('issue.json', 'editorial-input.json',
                                                'intake-stats.json', 'editorial-source-review.json')}
    with pytest.raises(ValueError, match='Only 15'):
        prep.run(DAY, now=NOW+timedelta(minutes=2))
    assert dk.final_list(desk, DAY) == ids and not daily_release.pending(DAY)
    assert all((base/f).read_bytes() == value for f, value in before.items())
    for n in range(65, 70):
        add(n)
    assert prep.run(DAY, now=NOW+timedelta(minutes=8))['status'] == 'blocked_source_review'
    assert dk.final_list(desk, DAY) == [f'a{n:03}' for n in range(50, 70)] + ids[20:]


def test_rejected_source_does_not_return_after_another_review(pool):
    _, desk, base, _, _, _ = pool
    prep.run(DAY, now=NOW)
    for i in range(2):
        ids = dk.final_list(desk, DAY)
        write_feed(dict(issue=DAY, ranked_ids=ids, publication_blocked=True,
                        invalid_source_ids=[ids[i]]), base/'editorial-source-review.json')
        prep.run(DAY, now=NOW+timedelta(minutes=5*(i+1)))
    assert dk.final_list(desk, DAY)[:3] == ['a050', 'a051', 'a002']


def test_preserves_relevant_query_strings_and_skips_duplicate_urls(pool):
    news, desk, base, rows, add, visits = pool
    assert prep.identity({'link': 'https://source.test/article?idxno=45&utm_campaign=1'})[1] == 'https://source.test/article?idxno=45'
    assert not prep.eligible({'link': 'https://source.test:invalid/article', 'published_at': TS}, DAY, NOW, DUE)
    assert not prep.eligible({'link': 'https://source.test/article', 'published_at': 'bad date'}, DAY, NOW, DUE)
    news.execute("UPDATE articles SET title='Product number 0 goes on sale' WHERE id='a001'")
    rows[0] = None
    prep.run(DAY, now=NOW)
    assert dk.final_list(desk, DAY)[0] == 'a001'


def test_rejects_stale_or_tampered_date_evidence_at_actual_release(pool, monkeypatch):
    from pipeline import publish_review, video_delivery
    news, desk, base, rows, add, visits = pool
    prep.run(DAY, now=NOW)
    ids = dk.final_list(desk, DAY)
    grouped = base/'grouped-public'
    sections = ['AI', 'Technology', 'Launches', 'Geopolitics', 'Business', 'Founders']
    stories = [dict(uid=uid, id=n, src=['Outlet', f'https://publisher.test/news/{n}'], cat=sections[n%6],
                    dek=f'Development {n}', why='It changes the choice of tools.', t=f'Product {n} shipped')
               for n, uid in enumerate(ids)]
    videos = []
    for i, (bucket, kind) in enumerate([('geopolitics', 'tech_geopolitics'),
                                         ('technology', 'product_launch'), ('business', 'company_development')]):
        group = stories[10*i:10*i+10]
        videos.append(dict(bucket=bucket, chapters=[dict(id=s['uid']) for s in group], selection_review=[
            dict(id=s['uid'], source_url=s['src'][1], kind=kind,
                 reason='This test fixture supplies the required source and order fields.') for s in group]))
    page = dict(issue=DAY, stories=stories, videos=videos, video_selection=dict(ranked_ids=ids),
                brief=[[n, 'Brief'] for n in range(3)], nums=[[str(n), 'Figure', n] for n in range(5)],
                podcast=dict(chapters=[dict(id=uid) for uid in ids]))
    write_feed(page, grouped/'issues'/DAY/'issue.json')
    edge = (DUE-timedelta(hours=24)).isoformat()
    write_feed(dict(source_dates=dict.fromkeys(ids, edge)), grouped/'review-evidence.json')
    # Exercise the staging and release clocks independently of FFmpeg.
    monkeypatch.setattr(publish_review, 'validate', lambda *a, **kw: (page, []))
    monkeypatch.setattr(video_delivery, 'prepare', lambda *args: videos)
    daily_release.prepare(DAY, now=NOW, grouped_root=grouped)
    with pytest.raises(ValueError, match='24 hours'):
        daily_release.release(DAY, now=DUE+timedelta(seconds=1))
    write_feed(dict.fromkeys(ids, TS), base/'ready-source-dates.json')
    with pytest.raises(ValueError, match='changed after staging'):
        daily_release.release(DAY, now=DUE)
    assert not (dk.public_dir()/'issues/index.json').exists()


def failed_manifest(desk, base, *, stale=True):
    ids = dk.final_list(desk, DAY)
    dates = dict.fromkeys(ids, TS)
    if stale:
        dates[ids[12]] = (DUE - timedelta(hours=24)).isoformat()
    write_feed(dates, base / 'ready-source-dates.json')
    manifest = dict(issue=DAY, state='ready', format='roundups',
                    source_dates_sha256=daily_release.digest(base/'ready-source-dates.json'))
    write_feed(manifest, base / 'edition-ready.json')
    dk.set_issue(desk, DAY, state='failed', ready_at=dk.stamp(NOW), error='Publishing failed')
    return ids


def test_failed_late_release_replaces_expired_id_and_keeps_old_media(pool):
    news, desk, base, rows, add, visits = pool
    prep.run(DAY, now=NOW)
    ids = failed_manifest(desk, base)
    old = (base/'edition-ready.json').read_bytes()
    (base/'ready-public').mkdir()
    (base/'ready-public'/'film.mp4').write_bytes(b'previously checked')
    result = prep.run(DAY, now=DUE+timedelta(seconds=5))
    assert result['status'] == 'blocked_source_review'
    assert dk.final_list(desk, DAY) == ids[:12] + ['a050'] + ids[13:]
    assert not daily_release.pending(DAY)
    assert dk.issue_row(desk, DAY)['state'] == 'finalized'
    assert not dk.issue_row(desk, DAY)['ready_at']
    assert (base/'ready-public'/'film.mp4').read_bytes() == b'previously checked'
    assert next((base/'selection-revisions').glob('*-expired/edition-ready.json')).read_bytes() == old
    assert not dk.public_dir().exists()


@pytest.mark.parametrize('kind', ['other', 'held', 'public', 'tampered'])
def test_failed_release_does_not_reset_unrelated_or_unverified_states(pool, kind):
    news, desk, base, rows, add, visits = pool
    prep.run(DAY, now=NOW)
    ids = failed_manifest(desk, base, stale=kind != 'other')
    if kind == 'held':
        dk.set_issue(desk, DAY, held=1)
    if kind == 'public':
        write_feed(dict(issue=DAY), dk.public_dir() / 'issues' / DAY / 'issue.json')
    if kind == 'tampered':
        write_feed(dict.fromkeys(ids, TS), base / 'ready-source-dates.json')
        with pytest.raises(ValueError, match='changed after staging'):
            prep.run(DAY, now=DUE+timedelta(minutes=2))
    else:
        status = dict(other='release_failed', held='held', public='live')[kind]
        assert prep.run(DAY, now=DUE+timedelta(minutes=2))['status'] == status
    assert daily_release.pending(DAY) and dk.final_list(desk, DAY) == ids
    assert not (base/'selection-revisions').exists()


@pytest.mark.parametrize("desk_state", ["due", "running", "missed"])
def test_intake_coordinates_with_regular_scrape_and_never_freezes_old_results(pool, monkeypatch, desk_state):
    news, desk, base, rows, add, visits = pool
    desk.execute('UPDATE runs SET at=?', (dk.stamp(NOW-timedelta(minutes=107)),))
    desk.execute("INSERT INTO jobs(kind,status,started_at) VALUES ('intake',?,?)",
                 ('running' if desk_state=='running' else 'done',
                  dk.stamp(NOW-timedelta(minutes=120)+timedelta(seconds=15))))
    calls = []
    def intake(*args, **kwargs):
        calls.append('daily')
        return {'ingest': {'test': {'new': 0, 'seen': len(rows)}}}
    monkeypatch.setattr(prep.funnel, 'intake', intake)
    assert prep.run(DAY, now=NOW)['status'] == 'collecting'
    assert not calls and not visits and not dk.final_list(desk, DAY)
    if desk_state != 'missed':
        desk.execute("UPDATE jobs SET status='done'")
        dk.record_run(desk, {'test': {'seen': 65, 'new': 1}}, NOW+timedelta(minutes=2))
    assert prep.run(DAY, now=NOW+timedelta(minutes=5))['status']=='awaiting_editorial'
    assert calls == (['daily'] if desk_state=='missed' else [])
    assert len(visits)==65 and len(dk.final_list(desk,DAY))==50


def describe_event(news, rows, n, title, opening):
    news.execute('UPDATE articles SET title=? WHERE id=?', (title, f'a{n:03}'))
    rows[n] = TAG + body(n).replace('<p>', '<p>' + opening + ' ')


def test_distinct_coverage_across_publishers_and_recent_editions(pool):
    news, desk, base, rows, add, visits = pool
    first = 'Cirrus launches 605 satellites for lunar communications network'
    details = ('Cirrus filed with the Orbit Commission for approval of LunaLink, a 605 satellite '
               'communications network orbiting the Moon to support lunar exploration.')
    second = 'Cirrus seeks approval for LunaLink satellite network near the Moon'
    rewrite = ('The Orbit Commission received a Cirrus application for 605 satellites near the Moon. '
               'LunaLink would provide lunar communications for exploration.')
    describe_event(news, rows, 0, first, details)
    describe_event(news, rows, 1, second, rewrite)
    describe_event(news, rows, 2, 'Cirrus opens a battery factory in Thailand',
                   'Cirrus expects its plant in Thailand to make batteries for electric trucks.')
    published = dict(uid='historic', t='Helix recalls the Zebra tablet over battery fires',
                     dek='Helix warned Zebra tablet owners in Australia of a serious battery fire risk.',
                     src=['Company', 'https://helix.test/recall'])
    write_feed(dict(stories=[published]), dk.public_dir()/'issues/2026-12-30/issue.json')
    describe_event(news, rows, 3, 'Zebra tablet fires prompt Helix recall in Australia',
                   'The Helix recall warns of a fire risk in the Zebra tablet battery for owners in Australia.')
    prep.run(DAY, now=NOW)
    ids = dk.final_list(desk, DAY)
    assert ids[:2] == ['a000', 'a002'] and len(ids) == 50
    assert 'a001' not in ids and 'a003' not in ids
    matches = json.loads((base/'candidate-check.json').read_text())['event_matches']
    assert matches['a001']['id'] == 'a000' and matches['a003']['id'] == 'historic'


def test_replacement_preference_cannot_bypass_checks_or_repeat_a_kept_event(pool):
    news, desk, base, rows, add, visits = pool
    dk.save_settings(desk, dict(engine_mode='shadow'))        # the usual ranking's replacements; the engine's are in test_engine.py
    describe_event(news, rows, 4, 'Meridian acquires Helsinki robotics group Argo for $30 million',
                   'Meridian will buy the robotics firm Argo in Helsinki for $30 million in cash.')
    describe_event(news, rows, 60, 'Argo robotics team joins Meridian in $30 million Helsinki deal',
                   'Meridian and Argo announced a $30 million cash deal for the Helsinki robotics firm.')
    rows[61] = None
    prep.run(DAY, now=NOW)
    ids = dk.final_list(desk, DAY)
    write_feed(dict(issue=DAY, ranked_ids=ids, publication_blocked=True, invalid_source_ids=ids[:2],
                    preferred_candidate_ids=['nobody', 'a003', 'a060', 'a061', 'a063', 'a062']),
               base/'editorial-source-review.json')
    prep.run(DAY, now=NOW+timedelta(minutes=1))
    assert dk.final_list(desk, DAY) == ['a063', 'a062', *ids[2:]]
    check = json.loads((base/'candidate-check.json').read_text())
    assert check['excluded']['a061'] == 'unavailable'
    assert check['event_matches']['a060']['id'] == 'a004'
    assert not dk.public_dir().exists()


def _shortfall(pool):
    news, desk, base, rows, add, visits = pool
    prep.run(DAY, now=NOW)
    ids = dk.final_list(desk, DAY)
    review = dict(issue=DAY, ranked_ids=ids, publication_blocked=True, checked_at=dk.stamp(NOW),
                  source_shortfall='not enough distinct events', detail='Event review is incomplete.')
    write_feed(review, base/'editorial-source-review.json')
    add(75)
    return desk, base, review


def _completed_intake(desk, *, status='done', start=NOW + timedelta(minutes=10)):
    desk.execute("INSERT INTO jobs(kind,status,started_at,ended_at) VALUES ('intake',?,?,?)",
                 (status, dk.stamp(start), dk.stamp(start+timedelta(minutes=2)) if status != 'running' else None))


def test_review_shortfall_sees_new_intake_once_without_replacing_or_releasing(pool, monkeypatch):
    desk, base, review = _shortfall(pool)
    _completed_intake(desk)
    monkeypatch.setattr(prep.funnel, 'intake', lambda *a, **kw: pytest.fail('already collected'))
    before = {p: (base/p).read_bytes() for p in ('editorial-source-review.json', 'issue.json',
              'editorial-input.json', 'intake-selection.json', 'intake-stats.json')}
    check = base/'candidate-check.json'
    old = check.read_bytes()
    assert 'a075' not in json.loads(old)['dated_candidate_ids']
    result = prep.run(DAY, now=NOW+timedelta(minutes=15))
    assert result['status'] == 'blocked_source_review'
    assert 'a075' in json.loads(check.read_bytes())['dated_candidate_ids']
    assert all((base/p).read_bytes() == snapshot for p, snapshot in before.items())
    assert dk.final_list(desk, DAY) == review['ranked_ids'] and not daily_release.pending(DAY)
    assert not (base/'editorial-plan.json').exists() and not dk.is_live_on_site(DAY)
    monkeypatch.setattr(prep.source_pool, 'screen', lambda *a, **kw: pytest.fail('same intake screened twice'))
    assert prep.run(DAY, now=NOW+timedelta(minutes=20))['status'] == 'blocked_source_review'


@pytest.mark.parametrize('reason', ['no_signal', 'earlier', 'failed', 'running', 'held', 'live', 'approved',
                                    'stale_review', 'plan', 'future', 'untimed'])
def test_no_recheck_without_active_shortfall_and_new_complete_intake(pool, monkeypatch, reason):
    desk, base, review = _shortfall(pool)
    if reason == 'no_signal':
        review.pop('source_shortfall')
    if reason == 'untimed':
        review.pop('checked_at')
    if reason == 'approved':
        review['publication_blocked'] = False
    if reason == 'stale_review':
        review['ranked_ids'] = review['ranked_ids'][::-1]
    if reason in ('held', 'live'):
        dk.set_issue(desk, DAY, **({'held': 1} if reason == 'held' else {'state': 'live'}))
    if reason == 'plan':
        write_feed({'issue': DAY}, base/'editorial-plan.json')
    write_feed(review, base/'editorial-source-review.json')
    start = NOW + timedelta(minutes={'earlier': -20, 'future': 30}.get(reason, 5))
    _completed_intake(desk, status=reason if reason in ('failed', 'running') else 'done', start=start)
    check = base/'candidate-check.json'
    old = check.read_bytes()
    monkeypatch.setattr(prep.source_pool, 'screen', lambda *a, **kw: pytest.fail('unexpected source check'))
    prep.run(DAY, now=NOW+timedelta(minutes=15))
    assert check.read_bytes() == old


def test_review_recheck_does_not_expose_a_partial_batch_or_overwrite_a_new_review(pool, monkeypatch):
    desk, base, review = _shortfall(pool)
    _completed_intake(desk)
    before = (base/'candidate-check.json').read_bytes()
    original = prep.source_pool.check_batch
    calls = []
    def during_check(*args, **kw):
        calls.append(True)
        assert (base/'candidate-check.json').read_bytes() == before
        if len(calls) == 2:
            write_feed({**review, 'detail': 'Updated by the editor'}, base/'editorial-source-review.json')
        return original(*args, **kw)
    monkeypatch.setattr(prep.source_pool, 'BATCH', 40)
    monkeypatch.setattr(prep.source_pool, 'check_batch', during_check)
    prep.run(DAY, now=NOW+timedelta(minutes=15))
    assert len(calls) == 2
    assert json.loads((base/'editorial-source-review.json').read_text())['detail'] == 'Updated by the editor'
    assert (base/'candidate-check.json').read_bytes() == before
    assert not daily_release.pending(DAY)


def test_interrupted_review_scan_keeps_prior_audit_and_retries_with_next_pass(pool, monkeypatch):
    desk, base, review = _shortfall(pool)
    _completed_intake(desk)
    before = (base/'candidate-check.json').read_bytes()
    original = prep.source_pool.check_batch
    calls = []
    def stop_halfway(*args, **kw):
        calls.append(True)
        if len(calls) == 2:
            raise OSError('disk unavailable')
        return original(*args, **kw)
    monkeypatch.setattr(prep.source_pool, 'BATCH', 40)
    monkeypatch.setattr(prep.source_pool, 'check_batch', stop_halfway)
    with pytest.raises(OSError, match='disk unavailable'):
        prep.run(DAY, now=NOW+timedelta(minutes=15))
    assert (base/'candidate-check.json').read_bytes() == before
    assert not (base/'.shortfall-check.json').exists()
    assert json.loads((base/'editorial-source-review.json').read_text()) == review
    assert prep.run(DAY, now=NOW+timedelta(minutes=20))['status'] == 'blocked_source_review'
    assert next((base/'source-rechecks').glob('before-intake-*.json')).read_bytes() == before
    assert 'a075' in json.loads((base/'candidate-check.json').read_text())['dated_candidate_ids']
    assert dk.final_list(desk, DAY) == review['ranked_ids'] and not daily_release.pending(DAY)
