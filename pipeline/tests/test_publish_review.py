"""Manual preview publication preserves history and refuses incomplete editions."""
from datetime import datetime, timezone, timedelta
import json
import sqlite3
import pytest
from pipeline import publish_review as pr

NOW = datetime(2026, 12, 16, 13, tzinfo=timezone.utc)
DAY = '2026-12-16'

@pytest.fixture
def review(tmp_path, monkeypatch):
    root, public = tmp_path/'review', tmp_path/'public'
    base = root/'issues'/DAY
    base.mkdir(parents=True)
    (public/'issues').mkdir(parents=True)
    index = dict(latest='2026-12-10', dates=['2026-12-10'], issue_numbers={'2026-12-10':5})
    (public/'issues/index.json').write_text(json.dumps(index))
    stories = [dict(id=i, uid=str(i), t=f'Company {i} launches a product', dek='A current report.', geography=[{'label':'Digital economy'}], src=['Source',f'https://example.com/{i}']) for i in range(50)]
    for story in stories:
        story['why'] = 'This gives readers a concrete feature to assess against their own workflow and evidence.'
        story['body'] = [' '.join(['The company explains the product and the evidence supporting its proposed use in this workflow.']*5),
                         ' '.join(['The report includes availability and evaluation limits so readers can distinguish a company claim from verified outcomes.']*5)]
    videos = [dict(title=f'Group {n}',video=f'issues/{DAY}/shot-{n}.mp4',poster=f'issues/{DAY}/shot-{n}.jpg',duration_s=90,chapters=[dict(id=str(i),start=(i%5)*10) for i in range(n*5,n*5+5)]) for n in range(3)]
    podcast = dict(audio_url=f'issues/{DAY}/podcast.mp3',duration_s=1200,chapters=[dict(id=str(i),start=i*20,end=i*20+15) for i in range(50)])
    page = dict(issue=DAY,stories=stories,videos=videos,podcast=podcast,clips=[],preparation={},stats=dict(read=100,sources=10,duplicates=5,unique=95,on_brief=25,off_brief=20,expired=50,published=50,videos=3))
    page['stats']['evidence'] = str(root/'intake-stats.json')
    (root/'intake-stats.json').write_text(json.dumps(page['stats']))
    for v in videos:
        (root/v['video']).write_bytes(b'video')
        (root/v['poster']).write_bytes(b'poster')
    (root/podcast['audio_url']).write_bytes(b'audio')
    (base/'issue.json').write_text(json.dumps(page))
    (root/'review-evidence.json').write_text(json.dumps(dict(english_reviewed=True,source_dates={str(i):'2026-12-15' for i in range(50)})))
    monkeypatch.setattr(pr,'probe',lambda path:90)
    # These fixtures contain dummy bytes; actual encoding is exercised with real
    # media in the delivery integration checks, independently of publication gates.
    monkeypatch.setattr(pr,'prepare_video_delivery',lambda folder, issue, videos: videos)
    monkeypatch.setattr(pr.subprocess,'check_output',lambda args: b'{"streams":[{"width":1440,"height":2560}]}' if 'stream=width,height' in args else b'1200')
    return root,public,page

def save(root,page):
    (root/'issues'/DAY/'issue.json').write_text(json.dumps(page))

def test_small_review_cannot_be_public_even_with_preview_flag(review):
    root, public, page = review
    page['stories'] = page['stories'][:15]
    page['review_only'] = True
    save(root, page)
    with pytest.raises(ValueError, match='at least 50 distinct'):
        pr.publish(root, public, DAY, NOW)
    assert json.loads((public/'issues/index.json').read_text())['latest'] == '2026-12-10'

def test_default_statistics_cannot_disappear_on_publication(review):
    root, public, page = review
    page['stats'] = None
    save(root, page)
    with pytest.raises(ValueError, match='statistics are required'):
        pr.publish(root, public, DAY, NOW)

def test_missing_impact_explanation_blocks_publication(review):
    root, public, page = review
    page['stories'][0]['why'] = ''
    save(root, page)
    with pytest.raises(ValueError, match='What happened and Why it matters'):
        pr.publish(root, public, DAY, NOW)

def test_next_number_history_and_stale_compressed_index(review):
    root,public,_=review
    (public/'issues/index.json.br').write_bytes(b'old compressed index')
    result=pr.publish(root,public,DAY,NOW)
    index=json.loads((public/'issues/index.json').read_text())
    assert result['issue_number']==6
    assert index['dates']==[DAY,'2026-12-10']
    assert index['issue_numbers']['2026-12-10']==5
    assert not (public/'issues/index.json.br').exists()
    assert (public/'issues'/DAY/'podcast.mp3').is_file()
    assert not json.loads((public/'issues'/DAY/'issue.json').read_text())['preparation']['deadline_met']

def test_repeated_story_refused_before_index_changes(review):
    root,public,page=review
    page['videos'][1]['chapters'][0]['id']='0';save(root,page)
    with pytest.raises(ValueError,match='Repeated'):
        pr.publish(root,public,DAY,NOW)
    assert json.loads((public/'issues/index.json').read_text())['latest']=='2026-12-10'

def test_listen_is_required(review):
    root,public,page=review
    page['podcast']=None;save(root,page)
    with pytest.raises(ValueError,match='LISTEN AUDIO MISSING'):
        pr.publish(root,public,DAY,NOW)

def test_old_reporting_cannot_be_redated(review):
    root,public,_=review
    evidence=json.loads((root/'review-evidence.json').read_text())
    evidence['source_dates']['0']='2026-12-10'
    (root/'review-evidence.json').write_text(json.dumps(evidence))
    with pytest.raises(ValueError,match='stale'):
        pr.publish(root,public,DAY,NOW)

def test_held_desk_issue_is_preserved(review,tmp_path):
    root,public,_=review
    path=tmp_path/'desk.db'
    c=sqlite3.connect(path);c.execute('CREATE TABLE issues(date TEXT,held INTEGER,finalized_at TEXT,list TEXT)');c.execute('INSERT INTO issues VALUES (?,1,NULL,NULL)',(DAY,));c.commit();c.close()
    with pytest.raises(ValueError,match='held'):
        pr.publish(root,public,DAY,NOW,path)
    assert not (public/'issues'/DAY).exists()

def test_published_review_does_not_trigger_the_morning_email_timer(review,monkeypatch):
    from types import SimpleNamespace
    from pipeline import mailer, desk
    root,public,_=review
    pr.publish(root,public,DAY,NOW)
    monkeypatch.setattr(desk,'get_settings',lambda _:dict(mail_mode='morning',site_url='https://example.com'))
    connection=SimpleNamespace(execute=lambda *args:SimpleNamespace(fetchone=lambda:{'live_at':'2026-12-16T12:00:00Z'}))
    monkeypatch.setattr(mailer,'send_morning',lambda *args,**kw:pytest.fail('Preview must not send mail'))
    result=mailer.run_morning(connection,public,now=NOW,box=object())
    assert 'without subscriber email' in result['skipped']


def test_revision_preserves_publication_time_number_and_previous_audio(review):
    root,public,page=review
    pr.publish(root,public,DAY,NOW)
    new_audio=f'issues/{DAY}/podcast-reading-v2.mp3'
    (root/new_audio).write_bytes(b'new narration')
    page['podcast']['audio_url']=new_audio
    save(root,page)
    pr.publish(root,public,DAY,NOW+timedelta(minutes=5))
    revised=json.loads((public/'issues'/DAY/'issue.json').read_text())
    assert revised['issue_number']==6
    assert revised['preparation']['published_at']==NOW.isoformat()
    assert revised['preparation']['updated_at']==(NOW+timedelta(minutes=5)).isoformat()
    assert (public/'issues'/DAY/'podcast.mp3').exists()
    assert (public/'issues'/DAY/'podcast-reading-v2.mp3').exists()


def daily_page(page):
    from copy import deepcopy
    page=deepcopy(page)
    for n,v in enumerate(page['videos']):
        v['chapters']=[dict(id=str(i),start=(i%10)*8) for i in range(n*10,n*10+10)]
        v['footage_story_ids']=[str(i) for i in range(n*10,n*10+5)]
    page['video_selection']={'ranked_ids':[str(i) for i in range(50)]}
    return page


def test_grouped_paper_stages_privately_and_clock_releases_full_subscriber_edition(review,monkeypatch):
    from pipeline import daily_release as daily,desk as dk,video_delivery
    root,public,page=review;page=daily_page(page);save(root,page)
    monkeypatch.setenv('BOUGHT_DATA',str(public.parent/'desk'))
    monkeypatch.setenv('BOUGHT_OUT',str(public.parent/'out'))
    monkeypatch.setenv('BOUGHT_PUBLIC',str(public))
    monkeypatch.setattr(video_delivery,'prepare',lambda folder,issue,videos:videos)
    d=dk.connect();dk.save_settings(d,{'publish_time':'06:00','publish_zone':'UTC','mail_mode':'at_publish'})
    now=NOW.replace(hour=2)
    result=daily.prepare(DAY,now=now,grouped_root=root)
    assert result['format']=='roundups' and result['deadline_met'] and result['subscriber_email']
    assert not (public/'issues'/DAY/'issue.json').exists()
    with pytest.raises(PermissionError):daily.release(DAY,now=now.replace(hour=5))
    daily.release(DAY,now=now.replace(hour=6))
    live=json.loads((public/'issues'/DAY/'issue.json').read_text())
    assert len(live['stories'])==50 and len(live['videos'])==3 and live['clips']==[]
    assert not live['review_only'] and live['subscriber_email_authorized']
    assert len(live['podcast']['chapters'])==50
    assert daily.release(DAY,now=now.replace(hour=7))['already_live']


@pytest.mark.parametrize('problem',['footage','ranking','overlap'])
def test_grouped_paper_refuses_incomplete_video_contract(review,problem):
    from pipeline.edition_contract import require_roundups
    root,public,page=review;page=daily_page(page)
    if problem=='footage':page['videos'][0]['footage_story_ids']=[]
    elif problem=='ranking':page['video_selection']['ranked_ids'].reverse()
    else:page['videos'][1]['chapters'][0]['id']='0'
    with pytest.raises(ValueError):require_roundups(page)


def test_missing_footage_does_not_block_new_issue_but_false_story_ids_do(review, monkeypatch):
    from pipeline.edition_contract import require_roundups
    from pipeline import roundup_selection, front_page
    _, _, page = review
    page = daily_page(page)
    page['issue'] = '2026-12-29'
    monkeypatch.setattr(roundup_selection, 'require_selection', lambda *args: None)
    monkeypatch.setattr(front_page, 'require_complete_sections', lambda *args: None)
    sections = ['AI', 'Technology', 'Business', 'Founders', 'Launches', 'Geopolitics']
    for i, story in enumerate(page['stories'][30:]):
        story['cat'] = sections[i % len(sections)]
    for video in page['videos']:
        video['footage_story_ids'] = []
    require_roundups(page)
    page['videos'][0]['footage_story_ids'] = ['40']
    with pytest.raises(ValueError, match='belong to stories'):
        require_roundups(page)


def test_grouped_clock_triggers_subscriber_send_once(review,monkeypatch):
    from pipeline import daily_release as daily,desk as dk,server,video_delivery
    from types import SimpleNamespace
    root,public,page=review;page=daily_page(page);save(root,page)
    for key,path in [('BOUGHT_DATA',public.parent/'desk'),('BOUGHT_OUT',public.parent/'out'),('BOUGHT_PUBLIC',public)]:monkeypatch.setenv(key,str(path))
    monkeypatch.setattr(video_delivery,'prepare',lambda folder,issue,videos:videos)
    d=dk.connect();dk.save_settings(d,{'publish_time':'06:00','publish_zone':'UTC','mail_mode':'at_publish','fast_lane':'0','auto_fetch_minutes':'0','reader_hours':'0'})
    daily.prepare(DAY,now=NOW.replace(hour=2),grouped_root=root)
    app=server.App(clock=lambda:NOW.replace(hour=6));app.cfg=lambda:SimpleNamespace(translate_languages=())
    app.backend_call=lambda *args:None;app.busy=lambda:False
    calls=[];app.send_emails=lambda desk,date:calls.append(date)
    app.tick();app.tick()
    assert calls==[DAY]


def test_grouped_clock_recovers_after_files_released_before_desk_update(review,monkeypatch):
    from pipeline import daily_release as daily,desk as dk,server,video_delivery
    from types import SimpleNamespace
    root,public,page=review;page=daily_page(page);save(root,page)
    for key,path in [('BOUGHT_DATA',public.parent/'desk'),('BOUGHT_OUT',public.parent/'out'),('BOUGHT_PUBLIC',public)]:monkeypatch.setenv(key,str(path))
    monkeypatch.setattr(video_delivery,'prepare',lambda folder,issue,videos:videos)
    d=dk.connect();dk.save_settings(d,{'publish_time':'06:00','publish_zone':'UTC','mail_mode':'at_publish','fast_lane':'0','auto_fetch_minutes':'0','reader_hours':'0'})
    daily.prepare(DAY,now=NOW.replace(hour=2),grouped_root=root)
    daily.release(DAY,now=NOW.replace(hour=6))
    assert dk.stage(d,DAY)=='ready'  # a crash before the server updates its desk
    app=server.App(clock=lambda:NOW.replace(hour=6));app.cfg=lambda:SimpleNamespace(translate_languages=())
    app.backend_call=lambda *args:None;app.busy=lambda:False
    calls=[];app.send_emails=lambda desk,date:calls.append(date)
    app.tick()
    assert dk.stage(d,DAY)=='live' and calls==[DAY]


def test_verified_source_images_are_included_in_the_release_files(review):
    from PIL import Image
    root, _, page = review
    name=f'issues/{DAY}/images/source.png'
    path=root/name;path.parent.mkdir()
    Image.new('RGB',(600,300),'teal').save(path)
    page['stories'][0]['picture']=name;save(root,page)
    _, files=pr.validate(root,DAY,NOW)
    assert (name,path.resolve()) in files
    path.unlink()
    with pytest.raises(ValueError,match='Missing or unsafe'):
        pr.validate(root,DAY,NOW)


def test_raw_external_image_cannot_bypass_the_public_image_cache(review):
    root, _, page = review
    page['stories'][0]['picture']='https://publisher.example/photo.png';save(root,page)
    with pytest.raises(ValueError,match='Missing or unsafe'):
        pr.validate(root,DAY,NOW)


def test_publication_preserves_adaptive_segment_directories(review):
    root, public, page = review
    prefix=f'issues/{DAY}/shot-hls-v2-123456789abc/'
    assets=[prefix+'master.m3u8',prefix+'360/index.m3u8',prefix+'360/segment-0000.ts',prefix+'delivery.json']
    for asset in assets:
        path=root/asset;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'recorded stream fixture')
    page['videos'][0].update(hls=assets[0],hls_assets=assets)
    save(root,page)
    pr.publish(root,public,DAY,NOW)
    assert all((public/asset).read_bytes()==b'recorded stream fixture' for asset in assets)


def test_missing_adaptive_segment_blocks_publication(review):
    root,public,page=review
    master=f'issues/{DAY}/shot-hls-v2-123456789abc/master.m3u8';path=root/master;path.parent.mkdir();path.write_text('#EXTM3U')
    page['videos'][0].update(hls=master,hls_assets=[master,master.replace('master.m3u8','360/missing.ts')])
    save(root,page)
    with pytest.raises(ValueError,match='Missing or unsafe'):pr.publish(root,public,DAY,NOW)
    assert json.loads((public/'issues/index.json').read_text())['latest']=='2026-12-10'


def test_assembled_review_rechecks_dollar_labels_before_encoding(review, monkeypatch):
    root, _, page = review
    monkeypatch.setattr(pr, "STRICT_FROM", DAY)
    source = root / "source.json"
    source.write_text(json.dumps(dict(id="1", source_accessible=True, excerpt="The retailer lost $1bn.")))
    (root / "review-evidence.json").write_text(json.dumps(dict(english_reviewed=True,
        source_dates={s["uid"]: NOW.isoformat() for s in page["stories"]},
        source_evidence={"1": dict(primary=str(source))})))
    page.update(nums=[["A$1 billion", "Sales", 1]], brief=[])
    page["stories"][1]["t"] = "Sales fell by $1 billion"
    save(root, page)
    with pytest.raises(ValueError, match="dollar label"):
        pr.validate(root, DAY, NOW)
    page["nums"][0][0] = "$1 billion"
    save(root, page)
    pr.validate(root, DAY, NOW)
