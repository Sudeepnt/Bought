"""Run the existing Bought podcast builder until the selected day's episode is complete."""
import json
import sys
from pathlib import Path
from pipeline.config import load_config
from pipeline.funnel import publish as fp
from pipeline.podcast import build_podcast

day=sys.argv[1]
base=Path('/srv/bought/pipeline/out/issues')/day
feed=json.loads((base/'feed.json').read_text())
clean=fp.podcast_feed(feed)
assert len(clean['prime'])==50, f'{day}: expected 50 stories'
cfg=load_config()
cache=Path('/srv/bought/pipeline/data/podcast-revisions')/day
for attempt in range(8):
    result=build_podcast(cfg,clean,base/'media',cache)
    print(json.dumps({'day':day,'attempt':attempt+1,**result}),flush=True)
    if result.get('complete'):
        break
else:
    raise SystemExit(f'{day}: podcast did not complete')
meta=json.loads((base/'media/podcast.json').read_text())
assert len(meta['chapters'])==50
print('complete',day,'chapters',len(meta['chapters']),flush=True)
