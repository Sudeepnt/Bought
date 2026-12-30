import json
import sqlite3
from datetime import datetime,timezone
import pytest
from pipeline.newsroom_stats import totals

NOW=datetime(2026,12,26,9,tzinfo=timezone.utc)


def test_totals_use_real_pool_and_only_public_archive_without_duplicate_exports(tmp_path):
    news=sqlite3.connect(':memory:');news.row_factory=sqlite3.Row
    news.execute('CREATE TABLE articles (source,status,reject_reason)')
    news.executemany('INSERT INTO articles VALUES (?,?,?)',[
        ('A','new',None),('B','expired','duplicate_of:a'),('B','rejected','duplicate_of:a'),
        ('C','expired',None),('C','rejected','rules:offtopic'),('A','used',None)])
    root=tmp_path/'issues';root.mkdir()
    (root/'index.json').write_text(json.dumps({'dates':['2026-12-26','2026-12-25','2026-12-26']}))
    pages={
      '2026-12-25':{'stories':[{'uid':'a','video':'a-wide.mp4','reel':'a-tall.mp4'},{'uid':'b','video_removed':True}],
                    'videos':[{'video':'shared-roundup.mp4?v=1','playback':'copy.mp4','preview':'preview.mp4'}]},
      '2026-12-26':{'review_only':True,'stories':[{'uid':'a','video':'a-wide.mp4'},{'uid':'c'}],
                    'videos':[{'video':'shared-roundup.mp4?v=2'}]},
      '2026-12-24':{'stories':[{'uid':'private','video':'private.mp4'}],'review_only':True}}
    for day,page in pages.items():
        folder=root/day;folder.mkdir();(folder/'issue.json').write_text(json.dumps({'issue':day,**page}))
    result=totals(news,tmp_path,NOW)
    assert result['pool']==dict(stored_items=6,source_names=3,duplicates=2,filtered=2,remaining=2,expired=1,rejected=1)
    assert result['published_articles']==3 and result['editions']==2
    assert result['video_reports']==3 and result['single_story_videos']==2 and result['roundup_videos']==1
    assert result['as_of']==NOW.isoformat()
    # A broken public index cannot silently produce a plausible partial total.
    (root/'index.json').write_text(json.dumps({'dates':['2026-12-25','2026-12-23']}))
    with pytest.raises(FileNotFoundError):totals(news,tmp_path,NOW)
