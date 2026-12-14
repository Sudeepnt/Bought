"""Render archived Listen episodes on the local workstation."""
import json,sys
from pathlib import Path
from pipeline.config import load_config
from pipeline.funnel import publish as fp
from pipeline.podcast import build_podcast

day=sys.argv[1]
base=(Path('output')/day).resolve()
feed=json.loads((base/'feed.json').read_text())
clean=fp.podcast_feed(feed)
assert len(clean['prime'])==50
cfg=load_config()
for attempt in range(8):
    result=build_podcast(cfg,clean,base/'media',base/'podcast-cache')
    print(day,attempt+1,result,flush=True)
    if result.get('complete'):break
else:raise SystemExit(f'{day} failed')
meta=json.loads((base/'media/podcast.json').read_text())
assert len(meta['chapters'])==50
