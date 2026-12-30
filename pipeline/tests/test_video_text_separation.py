import copy,json
from pathlib import Path
import pytest
from pipeline.edition_contract import require_roundups

@pytest.fixture
def page():
    p=Path(__file__).resolve().parents[2]/'output/2026-12-28/live-issue-check.json'
    if not p.exists(): pytest.skip('Local published edition fixture unavailable')
    d=json.loads(p.read_text()); d['issue']='2026-12-29'
    covered={c['id'] for v in d['videos'] for c in v['chapters']}
    remaining=[s for s in d['stories'] if s['uid'] not in covered]
    for s in d['stories']:
        if s['sz'] in ('lead','top'):s['sz']='s'
    remaining[0]['sz']='lead'
    for s,section in zip(remaining,['AI','Technology','Business','Founders','Launches','Geopolitics']):s['cat']=section
    return d

def test_20_additional_stories_and_populated_sections_are_required(page):
    require_roundups(page)
    covered={c['id'] for v in page['videos'] for c in v['chapters']}
    victim=next(s for s in reversed(page['stories']) if s['uid'] not in covered and sum(t['cat']==s['cat'] for t in page['stories'])>1)
    page['stories'].remove(victim);page['video_selection']['ranked_ids'].remove(victim['uid'])
    with pytest.raises(ValueError,match='20 additional'):require_roundups(page)

def test_video_story_cannot_be_front_card(page):
    covered={c['id'] for v in page['videos'] for c in v['chapters']}
    next(s for s in page['stories'] if s['uid'] in covered)['sz']='top'
    with pytest.raises(ValueError,match='must not repeat'):require_roundups(page)
