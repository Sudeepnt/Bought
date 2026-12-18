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
