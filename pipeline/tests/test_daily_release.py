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
    monkeypatch.setattr(daily,'episode',lambda *a:{'complete':False,'skipped':'test'})
    desk=dk.connect();dk.save_settings(desk,{'publish_time':'06:00','publish_zone':'UTC','reader_hours':'0','fast_lane':'0'})
    base=daily.root_for(DAY);base.mkdir(parents=True);(base/'feed.json').write_text('{}')
    draft=base/'ready-public';page=draft/'issues'/DAY/'issue.json';page.parent.mkdir(parents=True)
    daily.write(page,{'issue':DAY,'stories':[],'clips':[]})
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
        stories=[{'uid':str(i),'video':'video' if i<10 else ''} for i in range(15)]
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


def test_prepare_builds_listen_audio_before_publishing(ready, monkeypatch):
    """Since 6 Dec every edition went out with podcast: null because prepare never made the episode."""
    order=[]
    monkeypatch.setattr(daily,'validate',lambda *a:{})
    monkeypatch.setattr(daily.r2,'store',lambda:None)
    monkeypatch.setattr(daily.fp,'build_audio',lambda cfg,date,out_root=None:order.append('audio') or {'complete':True})
    monkeypatch.setattr(daily,"episode",REAL_EPISODE)
    def publish(cfg,*a,**kw):
        order.append('publish')
        stories=[{'uid':str(i),'video':'video' if i<10 else ''} for i in range(15)]
        daily.write(kw['public_root']/'issues'/DAY/'issue.json',{'stories':stories,'clips':list(range(10,15)),'podcast':{'audio_url':'x.mp3'}})
        return {'stories':15}
    monkeypatch.setattr(daily.fp,'publish',publish)
    result=daily.prepare(DAY,now=at(2))
    assert order==['audio','publish'] and result['podcast'] is True


def test_audio_failure_still_prepares_the_paper(ready, monkeypatch):
    monkeypatch.setattr(daily,'validate',lambda *a:{})
    monkeypatch.setattr(daily.r2,'store',lambda:None)
    def broken(*a,**kw):raise RuntimeError('kokoro missing')
    monkeypatch.setattr(daily.fp,'build_audio',broken)
    monkeypatch.setattr(daily,'episode',REAL_EPISODE)
    def publish(cfg,*a,**kw):
        stories=[{'uid':str(i),'video':'video' if i<10 else ''} for i in range(15)]
        daily.write(kw['public_root']/'issues'/DAY/'issue.json',{'stories':stories,'clips':list(range(10,15)),'podcast':None})
        return {'stories':15}
    monkeypatch.setattr(daily.fp,'publish',publish)
    result=daily.prepare(DAY,now=at(2))
    assert result['state']=='ready' and result['podcast'] is False and 'kokoro missing' in result['podcast_build']['error']
