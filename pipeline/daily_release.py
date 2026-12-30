"""Prepare a complete public edition in private, then switch it live at the release time.

The scheduled Codex editor supplies fresh text and checked newspaper/Clips videos. This module
uses only local files and the existing R2 publisher; it never calls a model API.
"""
from __future__ import annotations
import argparse,fcntl,hashlib,json,os,shutil,subprocess
from datetime import date as calendar_date,datetime,timedelta,timezone
from pathlib import Path
from . import desk as dk,db,r2
from .config import load_config,load_sources
from . import sourcelist
from .funnel import publish as fp
from .editorial.source_dates import STRICT_FROM, require_dates
from .production import timing


LISTEN_REQUIRED='2026-12-10'   # from this edition on: no Listen audio = not ready, not released
FULL_PAPER_REQUIRED='2026-12-10'
MIN_STORIES=50
GROUPED_REQUIRED='2026-12-19'
def needs_audio(date):return date>=LISTEN_REQUIRED

def audio_covers_page(page):
    """The Listen episode must have one chapter for every distinct newspaper story."""
    chapters=(page.get('podcast') or {}).get('chapters') or []
    stories=page.get('stories') or []
    ids=[c.get('id') for c in chapters]
    return bool(stories) and len(chapters)==len(stories) and len(set(ids))==len(ids) and set(ids)=={s['uid'] for s in stories}

def missing_audio(desk,date,why):
    """Loud on purpose: the editor (Codex) and the desk must both see it. The edition stays unstaged."""
    msg=(f'LISTEN AUDIO MISSING for {date}: the edition is NOT ready and will NOT be released. '
         f'Make the audio (Kokoro tts_command -> out/issues/{date}/media/podcast.mp3 + podcast.json) and run prepare again. Detail: {why}')
    bar='!'*78;print(f'\n{bar}\n{msg}\n{bar}\n',flush=True)
    dk.set_issue(desk,date,error=msg[:300]);raise AssertionError(msg)

def clock():return datetime.now(timezone.utc)
def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,data):fp.write_json(Path(path),data)
def root_for(date,out=None):
    datetime.strptime(date,'%Y-%m-%d')
    return Path(out or dk.out_dir())/'issues'/date

def pending(date,out=None):
    p=root_for(date,out)/'edition-ready.json'
    if not p.exists():return False
    m=json.loads(p.read_text())
    if m.get('issue')!=date:raise ValueError('Prepared edition date does not match')
    return m.get('state')=='ready'

def validate(date,base,news,now):
    feed=json.loads((base/'feed.json').read_text());assert feed.get('issue')==date,'Feed date does not match'
    feed=fp.newspaper_feed(date,feed,base)
    items=fp.unique_items(feed);wide=[s for s in items if s.get('video_url')];clip_ids=fp.clip_ids(feed)
    if date>=FULL_PAPER_REQUIRED:
        assert len(items)>=MIN_STORIES,f'Require at least {MIN_STORIES} distinct news stories'
    count=fp.newspaper_video_count(date)
    assert len(wide)==count and len(clip_ids)==5,f'Require {count} newspaper stories and 5 independent Clips'
    selected={s['id']:s for s in items if s.get('video_url') or s['id'] in clip_ids};assert len(selected)==count+5
    cutoff=dk.due_at(date,dk.get_settings(dk.connect()))-timedelta(hours=48)
    for item in items:
        uid=item['id']
        row=news.execute('SELECT published_at,status,reject_reason FROM articles WHERE id=?',(uid,)).fetchone()
        assert row is not None,'Unknown source story'
        published=datetime.fromisoformat(row['published_at'].replace('Z','+00:00'))
        assert cutoff<=published<=now+timedelta(minutes=5),'A selected story is stale or future-dated'
        assert row['status']!='used' or row['reject_reason']==f'issue:{date}','Story already belongs to another edition'
        if uid not in selected:continue
        rel=item['video_url'] if uid not in clip_ids else item['reel_url'];media=(base/rel).resolve()
        assert media.is_relative_to(base.resolve()) and media.is_file(),'Missing or unsafe media path'
        meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(media)]))
        v=next(x for x in meta['streams'] if x['codec_type']=='video');a=next(x for x in meta['streams'] if x['codec_type']=='audio')
        assert abs(float(meta['format']['duration'])-60)<.2,'Video is not one minute'
        assert (v['width']<v['height'])==(uid in clip_ids),'Wrong format for story assignment'
        assert abs(float(v['duration'])-float(a['duration']))<.2,'Audio/video timing mismatch'
        subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(media),'-f','null','-'],capture_output=True,check=True)
    return feed

def episode(cfg,date):
    """The Listen tab's audio: every story read aloud (podcast.mp3 + chapters in out/issues/<date>/media/).
    publish() only attaches an episode that already exists, so it must be built first. From LISTEN_REQUIRED on, prepare stops without it."""
    if not cfg.tts_command:return {'complete':False,'skipped':'no tts_command'}
    res={}
    try:
        for _ in range(3):                         # a time budget can stop part-way: segments are cached, so go again
            res=fp.build_audio(cfg,date,out_root=dk.out_dir())
            if res.get('complete'):break
    except Exception as e:
        res={'complete':False,'error':str(e)[:300]}
    if not res.get('complete'):print(f'WARNING: no Listen audio for {date}: {res}',flush=True)
    return res

def prepare_grouped(date, root, now=None):
    """Stage a source-reviewed 50-story, three-roundup paper for the clock."""
    from .publish_review import validate as validate_review
    from .edition_contract import require_roundups
    from .video_delivery import prepare as prepare_delivery
    started = now or clock()
    date = calendar_date.fromisoformat(date).isoformat()
    root, base = Path(root).resolve(), root_for(date)
    desk = dk.connect()
    assert not (dk.public_dir()/'issues'/date/'issue.json').exists(), 'This edition is already live'
    row = desk.execute('SELECT held,finalized_at,list FROM issues WHERE date=?', (date,)).fetchone()
    assert not row or not row['held'], 'Respect the owner-held issue'
    dates = None
    if date >= STRICT_FROM:
        evidence = (root/'review-evidence.json').read_bytes()
        dates = json.loads(evidence)['source_dates']
        source_review = base/'editorial-source-review.json'
        if source_review.exists():
            review = json.loads(source_review.read_text())
            if review.get('issue') == date and review.get('publication_blocked') and (
                    not row or review.get('ranked_ids') == json.loads(row['list'] or '[]')):
                raise ValueError('Review the corrected private selection before staging')
    page, media = validate_review(root, date, started, chapter_count=10)
    require_roundups(page)
    if dates is not None:
        require_dates(dates, (s['uid'] for s in page['stories']), started, dk.due_at(date, dk.get_settings(desk)))
        if row and row['finalized_at'] and page['video_selection']['ranked_ids'] != json.loads(row['list'] or '[]'):
            raise ValueError('Reviewed video ranking does not match the frozen editorial order')
    if row and row['finalized_at']:
        assert set(json.loads(row['list'] or '[]')) == {s['uid'] for s in page['stories']}, 'Respect the finalized editorial list'
    base.mkdir(parents=True, exist_ok=True)
    source_bytes = (root/'issues'/date/'issue.json').read_bytes()
    draft = base/'ready-public'
    # Build in a fresh private tree, then replace staging only once it is complete.
    import tempfile
    with tempfile.TemporaryDirectory(prefix='.grouped-', dir=base) as tmp:
        stage = Path(tmp)
        for url, source in media:
            target = stage/url;target.parent.mkdir(parents=True, exist_ok=True);shutil.copy2(source,target)
        with timing.Log(base).stage('encoding', 'playback packages'):
            page['videos'] = prepare_delivery(stage/'issues'/date, date, page['videos'])
        page.update(review_only=False, subscriber_email_authorized=True)
        page.pop('review_label',None)
        done = now or clock()
        due = dk.due_at(date,dk.get_settings(desk));ready_by=due-timedelta(hours=3)
        if dates is not None:
            require_dates(dates, (s['uid'] for s in page['stories']), done, due)
            if (root/'review-evidence.json').read_bytes() != evidence:
                raise ValueError('Original dates changed during staging')
        page.setdefault('preparation',{}).update(status='ready', production_staged=True,
            ready_by=dk.stamp(ready_by), prepared_at=dk.stamp(done), deadline_met=done<=ready_by)
        write(stage/'issues'/date/'issue.json',page)
        assert (root/'issues'/date/'issue.json').read_bytes()==source_bytes, 'Editorial input changed while staging'
        saved=None
        if draft.exists():
            saved=base/('previous-ready-'+done.strftime('%Y%m%dT%H%M%S%f'));draft.rename(saved)
        try:
            os.replace(stage,draft)
        except BaseException:
            if saved:saved.rename(draft)
            raise
    frozen=base/'roundup-input.json';frozen.write_bytes(source_bytes)
    files={str(p.relative_to(draft)):digest(p) for p in draft.rglob('*') if p.is_file()}
    manifest=dict(issue=date,state='ready',format='roundups',input_file='roundup-input.json',
        started_at=dk.stamp(started),prepared_at=dk.stamp(done),release_at=dk.stamp(due),ready_by=dk.stamp(ready_by),
        deadline_met=done<=ready_by,feed_sha256=digest(frozen),files=files,newspaper=3,clips=0,podcast=True,subscriber_email=True)
    if dates is not None:
        write(base/'ready-source-dates.json', dates)
        manifest['source_dates_sha256'] = digest(base/'ready-source-dates.json')
    write(base/'edition-ready.json',manifest)
    dk.set_issue(desk,date,state='ready',ready_at=dk.stamp(done),error=None,
        stats=json.dumps(dict(published=len(page['stories']),videos=3,podcast=True,daily_ready=True,deadline_met=done<=ready_by)))
    return manifest


def prepare(date,now=None,grouped_root=None):
    if grouped_root is not None and not (Path(grouped_root)/'issues'/date/'issue.json').is_file():
        raise ValueError('The assembled private grouped paper is missing')
    grouped_root=Path(grouped_root) if grouped_root else root_for(date)/'grouped-public'
    if (grouped_root/'issues'/date/'issue.json').exists():
        return prepare_grouped(date,grouped_root,now)
    if date>=GROUPED_REQUIRED:
        raise ValueError('Assemble the private grouped-public paper with three roundups before preparing this edition')
    fixed_now=now;now=now or clock();started_at=now;base=root_for(date);desk=dk.connect();settings=dk.get_settings(desk)
    assert not (dk.public_dir()/'issues'/date/'issue.json').exists(),'This edition is already live; do not rebuild it automatically'
    news=db.connect(dk.data_dir()/'news.db');feed_sha=digest(base/'feed.json');validate(date,base,news,now);draft=base/'ready-public';draft.mkdir(exist_ok=True)
    live_index=dk.public_dir()/'issues/index.json'
    if live_index.exists():
        (draft/'issues').mkdir(exist_ok=True);shutil.copy2(live_index,draft/'issues/index.json')
    cfg=load_config();audio=episode(cfg,date)
    if needs_audio(date) and not audio.get('complete'):missing_audio(desk,date,audio)
    result=fp.publish(cfg,date,news,len(load_sources(dk.PKG/'sources.live.yaml',sourcelist.edits(desk))),out_root=dk.out_dir(),public_root=draft,build_share=True,site=settings.get('site_url') or 'https://bought.media',media=r2.store())
    count=fp.newspaper_video_count(date)
    page=json.loads((draft/'issues'/date/'issue.json').read_text());assert sum(bool(s.get('video')) for s in page['stories'])==count
    if date>=FULL_PAPER_REQUIRED:
        assert len(page['stories'])>=MIN_STORIES and len({s['uid'] for s in page['stories']})>=MIN_STORIES,f'Prepared edition needs at least {MIN_STORIES} distinct stories'
    assert len(page['clips'])==5 and not {s['uid'] for s in page['stories'] if s.get('video')}&{page['stories'][i]['uid'] for i in page['clips']}
    if needs_audio(date) and not audio_covers_page(page):missing_audio(desk,date,'the episode does not cover every story in the prepared page')
    files={str(p.relative_to(draft)):digest(p) for p in draft.rglob('*') if p.is_file() and p.relative_to(draft).as_posix()!='issues/index.json'}
    assert digest(base/'feed.json')==feed_sha,'Feed changed during preparation'
    now=fixed_now or clock()  # readiness means the finished uploads/checks, not when preparation began
    due=dk.due_at(date,settings);ready_by=due-timedelta(hours=3)
    manifest=dict(issue=date,state='ready',started_at=dk.stamp(started_at),prepared_at=dk.stamp(now),release_at=dk.stamp(due),ready_by=dk.stamp(ready_by),deadline_met=now<=ready_by,feed_sha256=feed_sha,files=files,newspaper=count,clips=5,podcast=bool(page.get('podcast')),podcast_build=audio)
    write(base/'edition-ready.json',manifest);dk.set_issue(desk,date,state='ready',ready_at=dk.stamp(now),error=None,stats=json.dumps({**result,'daily_ready':True,'ready_by':dk.stamp(ready_by),'deadline_met':manifest['deadline_met']}));print(json.dumps(manifest,indent=2));return manifest

def release(date,now=None,out=None,public=None,allow_early=False):
    now=now or clock();base=root_for(date,out);public=Path(public or dk.public_dir());desk=dk.connect();settings=dk.get_settings(desk);due=dk.due_at(date,settings)
    if now<due and not allow_early:raise PermissionError('The edition is ready, but its release time has not arrived')
    data=dk.data_dir();data.mkdir(parents=True,exist_ok=True)
    with (data/'daily-release.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX);manifest=json.loads((base/'edition-ready.json').read_text());target=public/'issues'/date/'issue.json'
        if manifest.get('state')=='released':return {'already_live':True,'issue':date}
        assert manifest.get('state')=='ready' and manifest.get('issue')==date
        if date>=GROUPED_REQUIRED:
            assert manifest.get('format')=='roundups', 'This daily edition requires three issue-level roundups; prepare it again'
        input_file=manifest.get('input_file','feed.json')
        assert input_file in ('feed.json','roundup-input.json'), 'Unsafe frozen input path'
        assert digest(base/input_file)==manifest['feed_sha256'],'Feed changed after validation'
        draft=base/'ready-public';blobs={}
        for rel,want in manifest['files'].items():
            src=(draft/rel).resolve();dest=(public/rel).resolve();assert src.is_relative_to(draft.resolve()) and dest.is_relative_to(public.resolve())
            assert rel.startswith((f'issues/{date}/','s/','share/')),'Unexpected file in prepared edition'
            assert digest(src)==want,'Prepared file changed';blobs[rel]=src.read_bytes()
        page=json.loads(blobs[f'issues/{date}/issue.json']);numbers=fp.public_issue_numbers(public,date);page['issue_number']=numbers[date];blobs[f'issues/{date}/issue.json']=(json.dumps(page,ensure_ascii=False,indent=1)+'\n').encode()
        from .edition_contract import require_count, require_explanations
        if manifest.get('format')=='roundups':
            from .edition_contract import require_roundups
            require_roundups(page)
            if date >= STRICT_FROM:
                original_dates = (base/'ready-source-dates.json').read_bytes()
                if hashlib.sha256(original_dates).hexdigest() != manifest.get('source_dates_sha256'):
                    raise ValueError('Original publication evidence changed after staging')
                require_dates(json.loads(original_dates), (s['uid'] for s in page['stories']), now, now)
            assert not page.get('review_only') and page.get('subscriber_email_authorized'), 'Daily subscriber edition is not authorized'
        elif date>=fp.FIVE_VIDEO_ISSUE:
            assert len(page['stories'])>=MIN_STORIES and len({s['uid'] for s in page['stories']})>=MIN_STORIES,f'Prepared edition needs at least {MIN_STORIES} distinct stories'
            assert sum(bool(s.get('video')) for s in page['stories'])==fp.newspaper_video_count(date),'Prepared edition must have five newspaper videos; prepare it again'
            assert len(page['clips'])==5,'Prepared edition must have five Clips'
        require_count(page['stories']);require_explanations(page['stories'])
        if needs_audio(date):assert audio_covers_page(page),'LISTEN AUDIO MISSING: the prepared edition has no complete Listen audio; prepare it again'
        if target.exists():
            # A restart between the file switch and manifest update may leave our own
            # identical files live. Resume only that case; never replace an owner's edit.
            assert all(not (public/rel).exists() or (public/rel).read_bytes()==blob for rel,blob in blobs.items()),'An existing edition cannot be overwritten by the automatic release'
        previous=json.loads((public/'issues/index.json').read_text()) if (public/'issues/index.json').exists() else {};dates=sorted(set(previous.get('dates',[]))|{date},reverse=True)
        index={**previous,'latest':dates[0],'dates':dates,'publish_label':dk.publish_label(settings),'issue_numbers':numbers,'first_issue_date':fp.FIRST_PUBLIC_ISSUE}
        backup=base/'release-backup';saved=[];created=[]
        def atomic(dest,blob):
            dest.parent.mkdir(parents=True,exist_ok=True);tmp=dest.with_name(dest.name+'.release.tmp');tmp.write_bytes(blob);os.chmod(tmp,0o644);os.replace(tmp,dest)
        try:
            for rel in [*blobs,'issues/index.json']:
                dest=public/rel
                if dest.exists():
                    old=backup/rel;old.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dest,old);saved.append((dest,old))
                else:created.append(dest)
            for rel,blob in blobs.items():atomic(public/rel,blob)
            atomic(public/'issues/index.json',(json.dumps(index,ensure_ascii=False,indent=1)+'\n').encode())
        except BaseException:
            for dest,old in saved:
                if not dest.exists() or dest.read_bytes()!=old.read_bytes():atomic(dest,old.read_bytes())
            for dest in created:dest.unlink(missing_ok=True)
            raise
        manifest.update(state='released',released_at=dk.stamp(now),issue_number=page['issue_number']);write(base/'edition-ready.json',manifest)
        return dict(issue=date,issue_number=page['issue_number'],newspaper=sum(bool(s.get('video')) for s in page['stories']),clips=len(page['clips']),published_at=dk.stamp(now))

def status(date):
    p=root_for(date)/'edition-ready.json';m=json.loads(p.read_text()) if p.exists() else {'issue':date,'state':'not_prepared'}
    settings=dk.get_settings(dk.connect());due=dk.due_at(date,settings);m.update(release_at=dk.stamp(due),ready_by=dk.stamp(due-timedelta(hours=3)))
    live=dk.public_dir()/'issues'/date/'issue.json'
    m['listen_audio']=bool(json.loads(live.read_text()).get('podcast')) if live.exists() else bool(m.get('podcast'))
    if not m['listen_audio']:m['WARNING']=f'LISTEN AUDIO MISSING for {date}: readers get a silent Listen tab. Build it and prepare again.'
    return m

def main():
    ap=argparse.ArgumentParser();ap.add_argument('action',choices=['prepare','release','status']);ap.add_argument('--issue',required=True);ap.add_argument('--grouped-root',type=Path);a=ap.parse_args()
    if a.action=='prepare':print(json.dumps(prepare(a.issue,grouped_root=a.grouped_root),indent=2))
    elif a.action=='release':print(json.dumps(release(a.issue),indent=2))
    else:
        m=status(a.issue);print(json.dumps(m,indent=2))
        if m.get('WARNING'):print('\n'+'!'*78+'\n'+m['WARNING']+'\n'+'!'*78,flush=True);raise SystemExit(2)
if __name__=='__main__':main()
