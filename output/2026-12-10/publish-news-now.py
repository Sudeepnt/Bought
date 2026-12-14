"""Switch the already validated 50-story newspaper live before audio finishes."""
import fcntl,json,shutil
from pipeline import desk,db
from pipeline.funnel import publish as fp
day='2026-12-10'
base=desk.out_dir()/'issues'/day
stage=base/'revision-public'/'issues'/day/'issue.json'
live=desk.public_dir()/'issues'/day/'issue.json'
page=json.loads(stage.read_text())
assert len(page['stories'])==50 and len({s['uid'] for s in page['stories']})==50
assert sum(bool(s.get('video')) for s in page['stories'])==5
assert len(page['clips'])==5 and not {s['uid'] for s in page['stories'] if s.get('video')}&{page['stories'][i]['uid'] for i in page['clips']}
assert sum(bool(s.get('picture')) for s in page['stories'])>=30
page['podcast']=None # The old ten-story track must not be represented as fifty.
with (desk.data_dir()/'daily-release.lock').open('a') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX)
 old=json.loads(live.read_text())
 assert len(old['stories'])==10 and old['issue_number']==page['issue_number']
 backup=base/'revision-backup';backup.mkdir(exist_ok=True)
 shutil.copy2(live,backup/'public-issue-initial-10.json')
 fp.write_json(live,page)
 conn=db.connect(desk.data_dir()/'news.db')
 with conn:
  for item in fp.unique_items(json.loads((base/'feed.json').read_text())):
   conn.execute("UPDATE articles SET status='used', reject_reason=? WHERE id=?",(f'issue:{day}',item['id']))
print('LIVE',day,len(page['stories']),'stories',sum(bool(s.get('video')) for s in page['stories']),'wide videos',len(page['clips']),'Clips',flush=True)
