import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from pipeline import daily_release as daily, desk as dk, server

DAY='2026-12-06'
REAL_EPISODE=daily.episode
def at(hour):return datetime(2026,12,6,hour,tzinfo=timezone.utc)

@pytest.fixture
def ready(tmp_path,monkeypatch):
    for key,folder in [('BOUGHT_DATA','data'),('BOUGHT_OUT','out'),('BOUGHT_PUBLIC','public')]:
        monkeypatch.setenv(key,str(tmp_path/folder))
    monkeypatch.setattr(daily,'episode',lambda *a:{'complete':True,'stubbed':True})
    desk=dk.connect();dk.save_settings(desk,{'publish_time':'06:00','publish_zone':'UTC','reader_hours':'0','fast_lane':'0'})
    base=daily.root_for(DAY);base.mkdir(parents=True);(base/'feed.json').write_text('{}')
    draft=base/'ready-public';page=draft/'issues'/DAY/'issue.json';page.parent.mkdir(parents=True)
    daily.write(page,{'issue':DAY,'stories':[{'uid':str(i),'dek':'A source-backed development.','why':'It changes the available options.'} for i in range(50)],'clips':[]})
    public=dk.public_dir();daily.write(public/'issues/index.json',{'latest':'2026-12-05','dates':['2026-12-05'],'publish_label':'06:00 UTC'})
    daily.write(base/'edition-ready.json',dict(issue=DAY,state='ready',prepared_at='2026-12-06T03:00:00Z',feed_sha256=daily.digest(base/'feed.json'),files={str(page.relative_to(draft)):daily.digest(page)}))
    dk.set_issue(desk,DAY,state='ready',ready_at='2026-12-06T03:00:00Z')
    return SimpleNamespace(base=base,page=page,public=public,desk=desk)

def test_three_hour_ready_window_and_clock_release(ready,monkeypatch):
    # The real server tick releases an already staged issue without rendering or re-uploading it.
    now=[at(3)];app=server.App(clock=lambda:now[0]);app.cfg=lambda:SimpleNamespace(translate_languages=())
    app.busy=lambda:False;app.backend_call=lambda *a:None
    monkeypatch.setattr(app,'send_emails',lambda *a:pytest.fail('New video schedule must not send subscriber mail'))
    app.tick();assert dk.stage(ready.desk,DAY)=='ready'
    assert not (ready.public/'issues'/DAY/'issue.json').exists()
    now[0]=at(6);app.tick()
    assert dk.stage(ready.desk,DAY)=='live'
    index=json.loads((ready.public/'issues/index.json').read_text())
    assert index['latest']==DAY and index['dates']==[DAY,'2026-12-05']
    assert index['issue_numbers']=={DAY:1}
    assert json.loads((ready.public/'issues'/DAY/'issue.json').read_text())['issue_number']==1
    app.tick();assert daily.release(DAY,now=at(7))['already_live']

def test_does_not_publish_before_release(ready):
    with pytest.raises(PermissionError):daily.release(DAY,now=at(5))
    assert json.loads((ready.public/'issues/index.json').read_text())['latest']=='2026-12-05'

def test_even_an_older_staged_small_preview_cannot_be_released(ready):
    page = json.loads(ready.page.read_text())
    page['stories'] = page['stories'][:15]
    page['review_only'] = True
    daily.write(ready.page, page)
    manifest = json.loads((ready.base/'edition-ready.json').read_text())
    manifest['files'][f'issues/{DAY}/issue.json'] = daily.digest(ready.page)
    daily.write(ready.base/'edition-ready.json', manifest)
    with pytest.raises(ValueError, match='at least 50 distinct'):
        daily.release(DAY, now=at(6))
    assert not (ready.public/'issues'/DAY/'issue.json').exists()

@pytest.mark.parametrize('changed',['feed','page'])
def test_changes_after_validation_block_release(ready,changed):
    (ready.base/'feed.json' if changed=='feed' else ready.page).write_text('{"tampered":true}')
    with pytest.raises(AssertionError,match='changed'):daily.release(DAY,now=at(6))
    assert not (ready.public/'issues'/DAY/'issue.json').exists()
    assert json.loads((ready.public/'issues/index.json').read_text())['latest']=='2026-12-05'

def test_failed_index_switch_restores_previous_site(ready,monkeypatch):
    original=daily.os.replace
    def broken(src,dest):
        if str(dest).endswith('issues/index.json'):raise OSError('disk failure')
        return original(src,dest)
    monkeypatch.setattr(daily.os,'replace',broken)
    with pytest.raises(OSError):daily.release(DAY,now=at(6))
    assert json.loads((ready.public/'issues/index.json').read_text())['latest']=='2026-12-05'
    assert not (ready.public/'issues'/DAY/'issue.json').exists()

def test_readiness_deadline_uses_completion_time(ready,monkeypatch):
    times=iter([at(2),at(4)])
    monkeypatch.setattr(daily,'clock',lambda:next(times))
    monkeypatch.setattr(daily,'validate',lambda *a:{})
    monkeypatch.setattr(daily.r2,'store',lambda:None)
    def publish(*a,**kw):
        stories=[{'uid':str(i),'dek':'A source-backed development.','why':'It changes the options available.','video':'video' if i<10 else ''} for i in range(15)]
        daily.write(kw['public_root']/'issues'/DAY/'issue.json',{'stories':stories,'clips':list(range(10,15))})
        return {'stories':15}
    monkeypatch.setattr(daily.fp,'publish',publish)
    result=daily.prepare(DAY)
    assert result['started_at']=='2026-12-06T02:00:00Z'
    assert result['prepared_at']=='2026-12-06T04:00:00Z'
    assert result['deadline_met'] is False
    assert json.loads((ready.public/'issues/index.json').read_text())['latest']=='2026-12-05'

def test_interrupted_manifest_update_can_resume_identical_public_files(ready,monkeypatch):
    original=daily.write
    def interrupted(path,data):
        if path.name=='edition-ready.json':raise KeyboardInterrupt()
        return original(path,data)
    monkeypatch.setattr(daily,'write',interrupted)
    with pytest.raises(KeyboardInterrupt):daily.release(DAY,now=at(6))
    assert json.loads((ready.public/'issues/index.json').read_text())['latest']==DAY
    monkeypatch.setattr(daily,'write',original)
    assert daily.release(DAY,now=at(7))['issue_number']==1
    assert not daily.pending(DAY)

def test_existing_owner_edit_is_not_overwritten(ready):
    target=ready.public/'issues'/DAY/'issue.json'
    daily.write(target,{'issue':DAY,'stories':['owner edit']})
    with pytest.raises(AssertionError,match='cannot be overwritten'):daily.release(DAY,now=at(6))
    assert json.loads(target.read_text())['stories']==['owner edit']


def test_december_tenth_prepares_five_newspaper_videos_and_five_clips(ready, monkeypatch):
    day = '2026-12-10'
    base = daily.root_for(day)
    daily.write(base / 'feed.json', {})
    monkeypatch.setattr(daily, 'validate', lambda *a: {})
    monkeypatch.setattr(daily.r2, 'store', lambda: None)
    def publish(*a, **kw):
        stories = [{'uid': str(i), 'dek':'A source-backed development.', 'why':'It changes the options available.', 'video': 'video' if i < 5 else ''} for i in range(50)]
        daily.write(kw['public_root'] / 'issues' / day / 'issue.json',
                    {'stories': stories, 'clips': list(range(10, 15)),
                     'podcast': {'audio_url': 'x.mp3', 'chapters': [{'id': str(i)} for i in range(50)]}})
        return {'stories': 15}
    monkeypatch.setattr(daily.fp, 'publish', publish)
    result = daily.prepare(day, now=datetime(2026, 12, 10, 2, tzinfo=timezone.utc))
    assert result['newspaper'] == 5 and result['clips'] == 5 and result['deadline_met']
    assert not (ready.public / 'issues' / day / 'issue.json').exists()


def test_validation_checks_only_five_wide_and_five_distinct_clips(ready, monkeypatch):
    import sqlite3
    day = '2026-12-10'
    base = daily.root_for(day)
    base.mkdir(parents=True)
    stories = [{'id': str(i), 'category': 'AI', 'video_url': f'{i}.mp4'} for i in range(10)]
    stories += [{'id': str(i), 'category': 'AI', 'reel_url': f'{i}.mp4'} for i in range(10, 15)]
    stories += [{'id': str(i), 'category': 'AI'} for i in range(15, 50)]
    feed = {'issue': day, 'prime': stories, 'clip_story_ids': [str(i) for i in range(10, 15)]}
    daily.write(base / 'feed.json', feed)
    news = sqlite3.connect(':memory:'); news.row_factory = sqlite3.Row
    news.execute('CREATE TABLE articles(id TEXT, published_at TEXT, status TEXT, reject_reason TEXT)')
    news.executemany('INSERT INTO articles VALUES (?,?,?,?)',
                     [(str(i), '2026-12-10T01:00:00Z', 'selected', None) for i in range(50)])
    checked = []
    for i in list(range(5)) + list(range(10, 15)):
        (base / f'{i}.mp4').write_bytes(b'test media')
    def probe(args):
        uid = int(daily.Path(args[-1]).stem); checked.append(uid)
        return json.dumps({'format': {'duration': '60'}, 'streams': [
            {'codec_type': 'video', 'width': 1080 if uid >= 10 else 1920,
             'height': 1920 if uid >= 10 else 1080, 'duration': '60'},
            {'codec_type': 'audio', 'duration': '60'}]}).encode()
    monkeypatch.setattr(daily.subprocess, 'check_output', probe)
    monkeypatch.setattr(daily.subprocess, 'run', lambda *a, **kw: None)
    result = daily.validate(day, base, news, datetime(2026, 12, 10, 3, tzinfo=timezone.utc))
    assert checked == list(range(5)) + list(range(10, 15))
    assert len(result['prime']) == 50
    assert all(not s.get('video_url') for s in result['prime'][5:10])
    assert json.loads((base / 'feed.json').read_text()) == feed
    short = {**result, 'prime': result['prime'][:-1]}
    daily.write(base / 'feed.json', short)
    with pytest.raises(AssertionError, match='at least 50 distinct news stories'):
        daily.validate(day, base, news, datetime(2026, 12, 10, 3, tzinfo=timezone.utc))
    result['prime'][0].pop('video_url')
    daily.write(base / 'feed.json', result)
    with pytest.raises(AssertionError, match='Require 5 newspaper'):
        daily.validate(day, base, news, datetime(2026, 12, 10, 3, tzinfo=timezone.utc))


@pytest.mark.parametrize('count', [5, 10])
def test_release_enforces_new_video_count_even_for_previously_staged_pages(ready, count):
    day = '2026-12-10'
    base = daily.root_for(day)
    daily.write(base / 'feed.json', {})
    draft = base / 'ready-public'
    page = draft / 'issues' / day / 'issue.json'
    stories = [{'uid': str(i), 'dek':'A source-backed development.', 'why':'It changes the options available.', 'video': 'video' if i < count else ''} for i in range(50)]
    daily.write(page, {'issue': day, 'stories': stories, 'clips': list(range(10, 15)),
                       'podcast': {'audio_url': 'x.mp3', 'chapters': [{'id': str(i)} for i in range(50)]}})
    daily.write(base / 'edition-ready.json', {
        'issue': day, 'state': 'ready', 'feed_sha256': daily.digest(base / 'feed.json'),
        'files': {str(page.relative_to(draft)): daily.digest(page)}})
    now = datetime(2026, 12, 10, 6, tzinfo=timezone.utc)
    if count == 10:
        with pytest.raises(AssertionError, match='five newspaper videos'):
            daily.release(day, now=now)
        assert not (ready.public / 'issues' / day / 'issue.json').exists()
        assert json.loads((ready.public / 'issues/index.json').read_text())['latest'] == '2026-12-05'
    else:
        result = daily.release(day, now=now)
        assert result['newspaper'] == 5 and result['clips'] == 5


def test_release_refuses_49_story_page(ready):
    day = '2026-12-10'
    base = daily.root_for(day)
    daily.write(base / 'feed.json', {})
    draft = base / 'ready-public'
    page = draft / 'issues' / day / 'issue.json'
    stories = [{'uid': str(i), 'dek':'A source-backed development.', 'why':'It changes the options available.', 'video': 'video' if i < 5 else ''} for i in range(49)]
    daily.write(page, {'issue': day, 'stories': stories, 'clips': list(range(10, 15)),
                       'podcast': {'audio_url': 'x.mp3'}})
    daily.write(base / 'edition-ready.json', {
        'issue': day, 'state': 'ready', 'feed_sha256': daily.digest(base / 'feed.json'),
        'files': {str(page.relative_to(draft)): daily.digest(page)}})
    with pytest.raises(AssertionError, match='at least 50 distinct stories'):
        daily.release(day, now=datetime(2026, 12, 10, 6, tzinfo=timezone.utc))
    assert not (ready.public / 'issues' / day / 'issue.json').exists()


def test_release_refuses_incomplete_listen_chapters(ready):
    day = '2026-12-10'
    base = daily.root_for(day)
    daily.write(base / 'feed.json', {})
    draft = base / 'ready-public'
    page = draft / 'issues' / day / 'issue.json'
    stories = [{'uid': str(i), 'dek':'A source-backed development.', 'why':'It changes the options available.', 'video': 'video' if i < 5 else ''} for i in range(50)]
    daily.write(page, {'issue': day, 'stories': stories, 'clips': list(range(10, 15)),
                       'podcast': {'audio_url': 'x.mp3', 'chapters': [{'id': str(i)} for i in range(10)]}})
    daily.write(base / 'edition-ready.json', {
        'issue': day, 'state': 'ready', 'feed_sha256': daily.digest(base / 'feed.json'),
        'files': {str(page.relative_to(draft)): daily.digest(page)}})
    with pytest.raises(AssertionError, match='LISTEN AUDIO MISSING'):
        daily.release(day, now=datetime(2026, 12, 10, 6, tzinfo=timezone.utc))
    assert not (ready.public / 'issues' / day / 'issue.json').exists()


def test_prepare_builds_listen_audio_before_publishing(ready, monkeypatch):
    """Since 6 Dec every edition went out with podcast: null because prepare never made the episode."""
    order=[]
    monkeypatch.setattr(daily,'validate',lambda *a:{})
    monkeypatch.setattr(daily.r2,'store',lambda:None)
    monkeypatch.setattr(daily.fp,'build_audio',lambda cfg,date,out_root=None:order.append('audio') or {'complete':True})
    monkeypatch.setattr(daily,"episode",REAL_EPISODE)
    def publish(cfg,*a,**kw):
        order.append('publish')
        stories=[{'uid':str(i),'dek':'A source-backed development.','why':'It changes the options available.','video':'video' if i<10 else ''} for i in range(15)]
        daily.write(kw['public_root']/'issues'/DAY/'issue.json',{'stories':stories,'clips':list(range(10,15)),'podcast':{'audio_url':'x.mp3'}})
        return {'stories':15}
    monkeypatch.setattr(daily.fp,'publish',publish)
    result=daily.prepare(DAY,now=at(2))
    assert order==['audio','publish'] and result['podcast'] is True


def _publish(day,podcast):
    n=daily.fp.newspaper_video_count(day) if hasattr(daily.fp,'newspaper_video_count') else 10
    def publish(cfg,*a,**kw):
        stories=[{'uid':str(i),'dek':'A source-backed development.','why':'It changes the options available.','video':'video' if i<n else ''} for i in range(50)]
        daily.write(kw['public_root']/'issues'/day/'issue.json',{'stories':stories,'clips':list(range(10,15)),'podcast':podcast})
        return {'stories':15}
    return publish


@pytest.mark.parametrize('failure',['raises','incomplete'])
def test_missing_audio_stops_the_edition_loudly(ready,monkeypatch,capsys,failure):
    day='2026-12-10';base=daily.root_for(day);daily.write(base/'feed.json',{})
    monkeypatch.setattr(daily,'validate',lambda *a:{})
    monkeypatch.setattr(daily.r2,'store',lambda:None)
    monkeypatch.setattr(daily,'episode',REAL_EPISODE)
    def audio(*a,**kw):
        if failure=='raises':raise RuntimeError('kokoro missing')
        return {'complete':False,'have':3}
    monkeypatch.setattr(daily.fp,'build_audio',audio)
    published=[];monkeypatch.setattr(daily.fp,'publish',lambda *a,**kw:published.append(1))
    with pytest.raises(AssertionError,match='LISTEN AUDIO MISSING'):daily.prepare(day,now=datetime(2026,12,10,2,tzinfo=timezone.utc))
    assert not published and not (base/'edition-ready.json').exists()
    assert 'LISTEN AUDIO MISSING' in capsys.readouterr().out
    assert 'LISTEN AUDIO MISSING' in dk.issue_row(dk.connect(),day)['error']


def test_page_without_podcast_is_not_staged(ready,monkeypatch):
    day='2026-12-10';base=daily.root_for(day);daily.write(base/'feed.json',{})
    monkeypatch.setattr(daily,'validate',lambda *a:{})
    monkeypatch.setattr(daily.r2,'store',lambda:None)
    monkeypatch.setattr(daily,'episode',lambda *a:{'complete':True})
    monkeypatch.setattr(daily.fp,'publish',_publish(day,None))
    with pytest.raises(AssertionError,match='LISTEN AUDIO MISSING'):daily.prepare(day,now=datetime(2026,12,10,2,tzinfo=timezone.utc))
    assert not (base/'edition-ready.json').exists()


def test_release_refuses_a_staged_edition_without_audio(ready):
    day='2026-12-10';base=daily.root_for(day);(base/'feed.json').parent.mkdir(parents=True,exist_ok=True);(base/'feed.json').write_text('{}')
    draft=base/'ready-public';page=draft/'issues'/day/'issue.json'
    stories=[{'uid':str(i),'dek':'A source-backed development.','why':'It changes the options available.','video':'video' if i<5 else ''} for i in range(50)]
    daily.write(page,{'issue':day,'stories':stories,'clips':list(range(10,15)),'podcast':None})
    daily.write(base/'edition-ready.json',dict(issue=day,state='ready',feed_sha256=daily.digest(base/'feed.json'),files={str(page.relative_to(draft)):daily.digest(page)}))
    with pytest.raises(AssertionError,match='LISTEN AUDIO MISSING'):daily.release(day,now=datetime(2026,12,10,7,tzinfo=timezone.utc))
    assert not (ready.public/'issues'/day/'issue.json').exists()


def test_status_warns_when_the_live_page_is_silent(ready):
    daily.write(ready.public/'issues'/DAY/'issue.json',{'issue':DAY,'podcast':None})
    m=daily.status(DAY)
    assert m['listen_audio'] is False and 'LISTEN AUDIO MISSING' in m['WARNING']
    daily.write(ready.public/'issues'/DAY/'issue.json',{'issue':DAY,'podcast':{'audio_url':'x.mp3'}})
    assert daily.status(DAY)['listen_audio'] is True and 'WARNING' not in daily.status(DAY)


def test_new_daily_format_cannot_use_a_legacy_ready_manifest(ready,monkeypatch):
    monkeypatch.setattr(daily,'GROUPED_REQUIRED',DAY)
    with pytest.raises(AssertionError,match='three issue-level roundups'):
        daily.release(DAY,now=at(6))
    assert not (ready.public/'issues'/DAY/'issue.json').exists()
