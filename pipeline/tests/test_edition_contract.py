import json
from types import SimpleNamespace
import pytest
from pipeline.edition_contract import require_count, require_explanations
from pipeline.funnel import publish as fp


def test_public_minimum_cannot_be_satisfied_by_duplicates():
    with pytest.raises(ValueError, match='at least 50 distinct'):
        require_count([{'uid': str(i)} for i in range(49)])
    with pytest.raises(ValueError, match='at least 50 distinct'):
        require_count([{'uid': 'same'} for _ in range(50)])
    require_count([{'uid': str(i)} for i in range(50)])


def test_every_article_needs_both_explanations():
    with pytest.raises(ValueError, match='What happened and Why it matters'):
        require_explanations([{'dek': 'A launch.', 'why': ''}])


def test_different_ids_cannot_disguise_the_same_article():
    stories = [{'uid': str(i), 'src': ['Source', f'https://example.com/{i}']} for i in range(50)]
    stories[49]['src'][1] = 'https://example.com/0/'
    with pytest.raises(ValueError, match='duplicate article URLs'):
        require_count(stories)


def test_funnel_refuses_small_paper_before_creating_public_files(tmp_path):
    base = tmp_path/'out/issues/2026-12-16'
    base.mkdir(parents=True)
    (base/'feed.json').write_text(json.dumps({'prime': [{'id': str(i), 'headline': 'A report', 'category': 'AI'} for i in range(15)]}))
    public = tmp_path/'public'
    with pytest.raises(ValueError, match='at least 50 distinct'):
        fp.publish(SimpleNamespace(), '2026-12-16', None, 0, out_root=tmp_path/'out', public_root=public)
    assert not public.exists()


def test_editorial_plan_cannot_count_duplicate_sources_as_distinct_news():
    stories=[dict(id=str(i),source_url=f'https://source.test/news/{i}') for i in range(50)]
    stories[49]['source_url']='https://source.test/news/0/'
    with pytest.raises(ValueError,match='duplicate article URLs'):
        require_count(stories,key='id')
