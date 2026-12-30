import json
from datetime import datetime, timedelta, timezone

import pytest

from pipeline import daily_prepare as prep, daily_release, db, desk as dk
from pipeline.config import Config

DAY = '2026-12-19'
NOW = datetime(2026, 12, 19, 8, tzinfo=timezone.utc)


@pytest.fixture
def newsroom(tmp_path, monkeypatch):
    for key, folder in [('BOUGHT_DATA', 'data'), ('BOUGHT_OUT', 'out'), ('BOUGHT_PUBLIC', 'public')]:
        monkeypatch.setenv(key, str(tmp_path/folder))
    news = db.connect(dk.data_dir()/'news.db')
    desk = dk.connect()
    for n in range(65):
        news.execute('INSERT INTO articles (id,canonical_url,source,category,source_weight,title,summary,published_at,fetched_at,score) VALUES (?,?,?,?,?,?,?,?,?,?)',
                     (f'a{n:02}', f'https://source.test/report/{n}', 'Source', 'AI', 5,
                      f'Company {n} announces a product', 'Source summary.', '2026-12-18T17:00:00Z',
                      '2026-12-18T18:00:00Z', 100-n))
    calls = []
    def intake(*args, **kwargs):
        calls.append('intake')
        assert args[1].funnel_evaluator_command == ()
        return {'ingest': {'Source': {'seen': 65, 'new': 65, 'error': None}}}
    class Fetcher:
        def __init__(self, cfg):
            pass
        def page(self, url):
            calls.append(url)
            return ('<article><p>' + 'the original report describes a product and its documented limits. '*20 + '</p></article>').encode()
        def close(self):
            pass
    monkeypatch.setattr(prep, 'load_config', lambda: Config(funnel_evaluator_command=('do-not-call-a-model',)))
    monkeypatch.setattr(prep.sourcelist, 'effective', lambda desk: [])
    monkeypatch.setattr(prep.funnel, 'intake', intake)
    monkeypatch.setattr(prep, 'LiveFetcher', Fetcher)
    return news, desk, calls, tmp_path


def test_start_window_uses_utc_and_morning_catchup_keeps_today():
    assert prep.target_date(NOW) == DAY
    assert prep.target_date(NOW.replace(hour=17, minute=59)) == DAY
    assert prep.target_date(NOW.replace(hour=18)) == '2026-12-20'
    assert prep.target_date(NOW.astimezone(timezone(timedelta(hours=5, minutes=30)))) == DAY


def test_new_zealand_schedule_starts_twelve_hours_before_release_across_dst():
    settings = {**dk.DEFAULTS, 'publish_time': '09:00', 'publish_zone': 'NZ-CHAT'}
    assert dk.stamp(dk.due_at('2026-12-29', settings)) == '2026-12-28T19:15:00Z'
    assert prep.target_date(datetime(2026, 12, 28, 7, 14, tzinfo=timezone.utc), settings) == '2026-12-28'
    assert prep.target_date(datetime(2026, 12, 28, 7, 15, tzinfo=timezone.utc), settings) == '2026-12-29'
    assert dk.stamp(dk.due_at('2026-07-02', settings)) == '2026-07-01T20:15:00Z'
    assert prep.target_date(datetime(2026, 7, 1, 8, 14, tzinfo=timezone.utc), settings) == '2026-07-01'
    assert prep.target_date(datetime(2026, 7, 1, 8, 15, tzinfo=timezone.utc), settings) == '2026-07-02'
    # On the spring transition the previous evening has a different UTC offset.
    assert dk.stamp(dk.due_at('2026-09-27', settings)) == '2026-09-26T19:15:00Z'
    assert prep.target_date(datetime(2026, 9, 26, 7, 14, tzinfo=timezone.utc), settings) == '2026-09-26'
    assert prep.target_date(datetime(2026, 9, 26, 7, 15, tzinfo=timezone.utc), settings) == '2026-09-27'
    buffered = {**settings, 'publish_time': '08:55'}
    assert dk.stamp(dk.due_at('2026-12-30', buffered)) == '2026-12-29T19:10:00Z'
    assert prep.target_date(datetime(2026, 12, 29, 7, 9, tzinfo=timezone.utc), buffered) == '2026-12-29'
    assert prep.target_date(datetime(2026, 12, 29, 7, 10, tzinfo=timezone.utc), buffered) == '2026-12-30'


def test_candidate_window_uses_release_instant_across_utc_date_boundary():
    settings = {**dk.DEFAULTS, 'publish_time': '09:00', 'publish_zone': 'NZ-CHAT'}
    due = dk.due_at('2026-12-29', settings)
    story = {'canonical_url': 'https://source.test/report', 'published_at': '2026-12-27T19:15:00Z'}
    now = datetime(2026, 12, 28, 7, 15, tzinfo=timezone.utc)
    assert prep.eligible(story, '2026-12-29', now, due)
    assert not prep.eligible({**story, 'published_at': '2026-12-27T19:14:59Z'}, '2026-12-29', now, due)
    late = datetime(2026, 12, 29, 3, 0, tzinfo=timezone.utc)
    assert not prep.eligible(story, '2026-12-29', late, due)
    assert prep.eligible({**story, 'published_at': '2026-12-28T03:00:00Z'}, '2026-12-29', late, due)


def test_server_starts_private_fifty_article_draft_and_resumes_without_recut(newsroom):
    news, desk, calls, root = newsroom
    result = prep.run(DAY, now=NOW)
    base = daily_release.root_for(DAY)
    assert result['status'] == 'awaiting_editorial'
    assert result['selected_count'] == 50
    assert result['deadline_missed'] and result['release_missed']
    assert len(dk.final_list(desk, DAY)) == 50
    inputs = json.loads((base/'editorial-input.json').read_text())
    assert inputs['ranked_ids'] == [f'a{n:02}' for n in range(50)]
    assert all(s['source_words'] >= 120 for s in inputs['stories'])
    evidence = json.loads((base/'source-evidence/a00.json').read_text())
    assert evidence['source_accessible'] and not evidence['original_date_verified']
    original = (base/'issue.json').read_bytes()
    (base/'media').mkdir()
    (base/'media/podcast.mp3').write_bytes(b'cached listen')
    previous_calls = list(calls)
    again = prep.run(DAY, now=NOW+timedelta(minutes=10))
    assert again['status'] == 'awaiting_editorial'
    assert calls == previous_calls
    assert (base/'issue.json').read_bytes() == original
    assert (base/'media/podcast.mp3').read_bytes() == b'cached listen'
    assert not (root/'public').exists()
    assert desk.execute('SELECT COUNT(*) FROM email_log').fetchone()[0] == 0


def test_insufficient_fresh_sources_blocks_before_freezing(newsroom):
    news, desk, calls, root = newsroom
    news.execute("UPDATE articles SET published_at='2026-12-16T12:00:00Z' WHERE id>='a49'")
    with pytest.raises(ValueError, match='50'):
        prep.run(DAY, now=NOW)
    assert not (daily_release.root_for(DAY)/'issue.json').exists()
    assert not dk.final_list(desk, DAY)
    assert json.loads((daily_release.root_for(DAY)/'preparation.json').read_text())['status'] == 'blocked'


def test_thin_ranked_sources_are_replaced_before_freezing(newsroom, monkeypatch):
    news, desk, calls, root = newsroom
    original = prep.LiveFetcher.page
    def page(self, url):
        return b'<p>Only a snippet.</p>' if url.endswith('/0') else original(self, url)
    monkeypatch.setattr(prep.LiveFetcher, 'page', page)
    result = prep.run(DAY, now=NOW)
    assert result['thin_sources'] == 0
    assert 'a00' not in dk.final_list(desk, DAY) and 'a50' in dk.final_list(desk, DAY)


def test_fifty_headlines_without_source_text_cannot_be_frozen(newsroom, monkeypatch):
    monkeypatch.setattr(prep.LiveFetcher, 'page', lambda self, url: b'<p>A short source snippet.</p>')
    with pytest.raises(ValueError, match='substantial original-page text'):
        prep.run(DAY, now=NOW)
    assert not dk.final_list(newsroom[1], DAY)
    assert not (daily_release.root_for(DAY)/'issue.json').exists()


def test_resume_reuses_recent_completed_intake_instead_of_repolling_sources(newsroom):
    news, desk, calls, root = newsroom
    dk.save_settings(desk, {'auto_fetch_minutes': '120'})
    dk.record_run(desk, {'Source': {'seen': 65, 'new': 65}}, NOW-timedelta(minutes=40))
    assert prep.run(DAY, now=NOW)['status'] == 'awaiting_editorial'
    assert 'intake' not in calls


def test_owner_hold_and_finalized_choices_are_preserved(newsroom):
    news, desk, calls, root = newsroom
    dk.set_issue(desk, DAY, held=1)
    assert prep.run(DAY, now=NOW)['status'] == 'held'
    assert calls == []
    owner_ids = [f'a{n:02}' for n in reversed(range(50))]
    dk.set_issue(desk, DAY, held=0, state='finalized', list=json.dumps(owner_ids), finalized_at='2026-12-18T18:00:00Z')
    result = prep.run(DAY, now=NOW)
    assert result['status'] == 'awaiting_editorial'
    assert dk.final_list(desk, DAY) == owner_ids
    assert 'intake' not in calls


def test_public_and_other_reserved_reports_are_excluded(newsroom):
    news, desk, calls, root = newsroom
    old = dk.public_dir()/'issues/2026-12-18/issue.json'
    old.parent.mkdir(parents=True)
    old.write_text(json.dumps({'stories': [{'uid': 'old-id', 'src': ['Source', 'https://source.test/report/0'], 't': 'Rewritten headline'}]}))
    dk.set_issue(desk, '2026-12-20', state='finalized', list=json.dumps(['a01']))
    ids = prep.select_ids(news, desk, DAY, NOW)
    assert len(ids) == 50 and 'a00' not in ids and 'a01' not in ids


def test_ready_manifest_is_not_recut_or_sent_early(newsroom, monkeypatch):
    news, desk, calls, root = newsroom
    dk.set_issue(desk, DAY, state='ready', ready_at='2026-12-19T02:00:00Z')
    monkeypatch.setattr(prep.daily_release, 'pending', lambda date: True)
    result = prep.run(DAY, now=NOW)
    assert result['status'] == 'ready' and not result['deadline_missed']
    assert calls == []
    assert dk.stage(desk, DAY) == 'ready'
    assert not (root/'public').exists()


def test_ready_after_deadline_is_still_reported_late(newsroom, monkeypatch):
    news, desk, calls, root = newsroom
    dk.set_issue(desk, DAY, state='ready', ready_at='2026-12-19T04:00:00Z')
    monkeypatch.setattr(prep.daily_release, 'pending', lambda date: True)
    assert prep.run(DAY, now=NOW)['deadline_missed']


def test_completed_grouped_outputs_use_existing_readiness_gate(newsroom, monkeypatch):
    prep.run(DAY, now=NOW)
    base = daily_release.root_for(DAY)
    grouped_page = base/'grouped-public/issues'/DAY/'issue.json'
    grouped_page.parent.mkdir(parents=True)
    grouped_page.write_text('{}')
    staged = []
    def prepare(date, *, grouped_root):
        staged.append((date, grouped_root))
        raise ValueError('Roundups must cover the independently ranked top 30')
    monkeypatch.setattr(prep.daily_release, 'prepare', prepare)
    with pytest.raises(ValueError, match='top 30'):
        prep.run(DAY, now=NOW)
    assert staged == [(DAY, base/'grouped-public')]
    assert dk.stage(dk.connect(), DAY) != 'ready'


def test_editorial_source_blocker_is_persistent_and_preserves_the_frozen_list(newsroom, monkeypatch):
    prep.run(DAY, now=NOW)
    news, desk, calls, root = newsroom
    base=daily_release.root_for(DAY);ids=dk.final_list(desk,DAY)
    original=(base/'issue.json').read_bytes();before=list(calls)
    report=dict(issue=DAY,ranked_ids=ids,publication_blocked=True,detail='14 original reports are outside the current date window')
    (base/'editorial-source-review.json').write_text(json.dumps(report))
    # A later retry must retain the source-review diagnosis even after the
    # frozen feed timestamps themselves have aged out of the 24-hour window.
    news.execute("UPDATE articles SET published_at='2026-12-15T12:00:00Z' WHERE id='a00'")
    grouped=base/'grouped-public/issues'/DAY/'issue.json';grouped.parent.mkdir(parents=True);grouped.write_text('{}')
    monkeypatch.setattr(prep.daily_release,'prepare',lambda *a,**kw:pytest.fail('Blocked source review cannot stage a paper'))
    result=prep.run(DAY,now=NOW+timedelta(minutes=10))
    assert result['status']=='blocked_source_review' and '14 original' in result['detail']
    assert result['deadline_missed'] and dk.final_list(desk,DAY)==ids
    assert (base/'issue.json').read_bytes()==original and calls==before
    assert desk.execute('SELECT COUNT(*) FROM email_log').fetchone()[0]==0
    assert '14 original' in dk.issue_row(desk,DAY)['error']


def test_source_blocker_cannot_be_applied_to_a_different_frozen_list(newsroom):
    prep.run(DAY,now=NOW)
    base=daily_release.root_for(DAY)
    (base/'editorial-source-review.json').write_text(json.dumps(dict(issue=DAY,ranked_ids=['other-list'],publication_blocked=True,detail='Old review')))
    assert prep.run(DAY,now=NOW+timedelta(minutes=10))['status']=='awaiting_editorial'


def test_the_start_follows_the_owners_hours_in_every_zone():
    at = lambda *a: datetime(*a, tzinfo=timezone.utc)
    s = {**dk.DEFAULTS, 'publish_time': '08:55', 'publish_zone': 'NZ-CHAT', 'prepare_hours': '8'}      # online 19:10 UTC the day before its date
    assert prep.target_date(at(2026, 12, 30, 11, 9), s) == '2026-12-30'
    assert prep.target_date(at(2026, 12, 30, 11, 10), s) == '2026-12-31'
    s = {**dk.DEFAULTS, 'publish_time': '19:10'}                                                       # UTC, late in the day
    assert prep.target_date(at(2026, 12, 30, 7, 9), s) == '2026-12-29'                                 # not hours too early
    assert prep.target_date(at(2026, 12, 30, 7, 10), s) == '2026-12-30'
    for hour in range(24):                                                                             # 06:00 UTC, 12 hours: as it always was
        assert prep.target_date(at(2026, 12, 30, hour), dk.DEFAULTS) == prep.target_date(at(2026, 12, 30, hour))
