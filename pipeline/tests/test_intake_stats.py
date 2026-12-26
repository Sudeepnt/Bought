import json
import pytest
from pipeline.intake_stats import scrape_run, require_recorded_snapshot


def test_feed_attempts_come_from_run_including_watchlist_children():
    row = dict(id=7, at='2026-12-26T18:03:00Z', stats=json.dumps({
        'ordinary': dict(seen=20, new=3, skipped=2, error=None),
        'failed': dict(seen=0, new=0, skipped=0, error='timeout'),
        'watchlist': dict(feeds=5, failed=2, seen=80, new=7, skipped=4, error='two failed')}))
    assert scrape_run(row) == dict(run_id=7, completed_at=row['at'], feeds_attempted=7,
                                   feeds_failed=3, items_seen=100, new_items=10, skipped_items=6)
    assert scrape_run(None) is None


def test_no_estimates_for_missing_or_invalid_counts():
    assert scrape_run(dict(id=1, at='now', stats='{}')) is None
    with pytest.raises(ValueError):
        scrape_run(dict(id=1, at='now', stats=json.dumps({'source': {'seen': 3}})))


def test_daily_stats_must_equal_saved_software_snapshot(tmp_path):
    path = tmp_path/'stats.json'
    stats = dict(read=100, sources=4, duplicates=5, unique=95, expired=60,
                 off_brief=15, on_brief=20, scope='source_pool', evidence=str(path))
    path.write_text(json.dumps(stats))
    require_recorded_snapshot({**stats, 'published': 50, 'videos': 3})
    with pytest.raises(ValueError, match='match the recorded'):
        require_recorded_snapshot({**stats, 'read': 1000})
    path.unlink()
    with pytest.raises(ValueError, match='evidence is missing'):
        require_recorded_snapshot(stats)


def test_enrich_uses_original_run_and_preserves_news_media_and_mail(tmp_path, monkeypatch):
    from pipeline import desk as dk
    from pipeline.intake_stats import enrich_issue
    for key, name in [('BOUGHT_DATA','data'),('BOUGHT_OUT','out'),('BOUGHT_PUBLIC','public')]:
        monkeypatch.setenv(key, str(tmp_path/name))
    d = dk.connect()
    rows = {'Feed': dict(seen=21,new=3,skipped=8,error=None)}
    d.execute('INSERT INTO runs (id,at,stats) VALUES (?,?,?)',(7,'2026-12-26T02:00:00Z',json.dumps(rows)))
    d.execute('INSERT INTO runs (id,at,stats) VALUES (?,?,?)',(8,'2026-12-26T03:00:00Z',json.dumps({'Other':dict(seen=999,new=999,error=None)})))
    base=tmp_path/'out/issues/2026-12-26';base.mkdir(parents=True)
    stats=dict(read=100,sources=4,duplicates=5,unique=95,expired=60,off_brief=15,on_brief=20,scope='source_pool',evidence=str(base/'intake-stats.json'),intake_job='intake-run:7',intake_at='2026-12-26T02:00:00Z')
    (base/'intake-stats.json').write_text(json.dumps(stats))
    path=tmp_path/'public/issues/2026-12-26/issue.json';path.parent.mkdir(parents=True)
    page=dict(issue='2026-12-26',issue_number=8,stats=stats,stories=[dict(uid=str(i),dek='news',why='impact') for i in range(50)],videos=[{'video':'unchanged.mp4'}],podcast={'audio_url':'unchanged.mp3'})
    path.write_text(json.dumps(page))
    result=enrich_issue('2026-12-26');assert result['changed'] and result['scrape']['run_id']==7 and result['scrape']['items_seen']==21
    updated=json.loads(path.read_text());updated.pop('statistics_revised_at');updated['stats'].pop('scrape')
    assert updated==page
    assert d.execute('SELECT COUNT(*) FROM email_log').fetchone()[0]==0
    assert enrich_issue('2026-12-26')['changed'] is False
