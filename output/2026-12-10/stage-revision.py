"""Stage the corrected page without mutating the live page or newsroom database."""
import json
import shutil
import sqlite3
from pathlib import Path
from pipeline import db, desk, r2
from pipeline.config import load_config
from pipeline.funnel import publish as fp

day='2026-12-10'
base=desk.out_dir()/'issues'/day
stage=base/'revision-public'
(stage/'issues').mkdir(parents=True,exist_ok=True)
shutil.copy2(desk.public_dir()/'issues/index.json',stage/'issues/index.json')
live=json.loads((desk.public_dir()/'issues'/day/'issue.json').read_text())
source=db.connect(desk.data_dir()/'news.db')
scratch=sqlite3.connect(':memory:')
source.backup(scratch)
source.close()
result=fp.publish(load_config(),day,scratch,live.get('stats',{}).get('sources',0),
                  out_root=desk.out_dir(),public_root=stage,build_share=True,
                  site='https://bought.media',media=r2.store())
page=json.loads((stage/'issues'/day/'issue.json').read_text())
assert len(page['stories'])==50
assert sum(bool(s.get('video')) for s in page['stories'])==5
assert len(page['clips'])==5 and len({page['stories'][n]['uid'] for n in page['clips']})==5
assert len({s['uid'] for s in page['stories']})==50
assert page['issue_number']==live['issue_number']
print(json.dumps({**result,'issue_number':page['issue_number'],'clips':len(page['clips']),
                  'source_pictures':sum(bool(s.get('picture')) for s in page['stories'])}),flush=True)
