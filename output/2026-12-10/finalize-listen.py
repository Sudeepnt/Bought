"""Attach a complete, versioned Listen episode to an existing published day."""
import fcntl
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime,timezone
from pathlib import Path
from pipeline import desk,r2
from pipeline.funnel import publish as fp

day=sys.argv[1]
base=desk.out_dir()/'issues'/day
live=desk.public_dir()/'issues'/day/'issue.json'
stage=base/'revision-public'/'issues'/day/'issue.json' if day=='2026-12-10' else live
meta=json.loads((base/'media/podcast.json').read_text())
mp3=base/'media/podcast.mp3'
assert mp3.is_file() and mp3.stat().st_size>100_000
assert len(meta['chapters'])==50
page=json.loads(stage.read_text())
assert len(page['stories'])==50 and len({s['uid'] for s in page['stories']})==50
assert {c['id'] for c in meta['chapters']}=={s['uid'] for s in page['stories']}
if day=='2026-12-10':
    assert sum(bool(s.get('video')) for s in page['stories'])==5
    assert len(page['clips'])==5 and not {s['uid'] for s in page['stories'] if s.get('video')}&{page['stories'][i]['uid'] for i in page['clips']}
    assert sum(bool(s.get('picture')) for s in page['stories'])>=30
    assert page['issue_number']==json.loads(live.read_text())['issue_number']
key=f'issues/{day}/media/podcast-50-restored-20261210.mp3'
media=r2.store()
assert media is not None
media.put_file(key,mp3)
head=media.head(key)
assert head and head['size']==mp3.stat().st_size and head['type']=='audio/mpeg'
page['podcast']={'audio_url':r2.public_url(key),'duration_s':meta['duration_s'],'chapters':meta['chapters']}
page['revised_at']=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
backup=base/'revision-backup'
backup.mkdir(exist_ok=True)
lock=desk.data_dir()/'daily-release.lock'
with lock.open('a') as guard:
    fcntl.flock(guard,fcntl.LOCK_EX)
    before=json.loads(live.read_text())
    if day=='2026-12-10':
        assert len(before['stories'])==50 and {s['uid'] for s in before['stories']}=={s['uid'] for s in page['stories']}
    else:
        assert len(before['stories'])==50
    shutil.copy2(live,backup/'public-issue-before-listen.json')
    fp.write_json(live,page)
    if day=='2026-12-10':
        frozen=base/'issue.json'
        shutil.copy2(frozen,backup/'frozen-issue-before-50.json')
        shutil.copy2(base/'feed.json',frozen)
        manifest_path=base/'edition-ready.json'
        if manifest_path.exists():
            manifest=json.loads(manifest_path.read_text())
            shutil.copy2(manifest_path,backup/'edition-ready-before-50.json')
            manifest.setdefault('revisions',[]).append({'at':page['revised_at'],'reason':'Owner-required correction from 10 to 50 stories and 50-chapter Listen',
                 'stories':50,'wide_videos':5,'clips':5,'feed_sha256':hashlib.sha256((base/'feed.json').read_bytes()).hexdigest(),
                 'public_issue_sha256':hashlib.sha256(live.read_bytes()).hexdigest()})
            fp.write_json(manifest_path,manifest)
        from pipeline import db
        conn=db.connect(desk.data_dir()/'news.db')
        with conn:
            for item in fp.unique_items(json.loads((base/'feed.json').read_text())):
                conn.execute("UPDATE articles SET status='used', reject_reason=? WHERE id=?",(f'issue:{day}',item['id']))
print(json.dumps({'day':day,'stories':len(page['stories']),'chapters':len(meta['chapters']),
                  'audio_bytes':mp3.stat().st_size,'audio_url':page['podcast']['audio_url']}),flush=True)
