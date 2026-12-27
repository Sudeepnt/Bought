import pytest
from pipeline.front_page import numbers, require_complete_sections


def test_figures_use_article_context_and_distinct_stories():
    stories = [dict(id=i, t='Company report', body=[f'Company {i} tested a setup with {i+1} GB; results depend on the workload.']) for i in range(6)]
    result = numbers(stories)
    assert len(result) == 5
    assert [r[2] for r in result] == list(range(5))
    assert all('depend on the workload' in r[1] for r in result)
    assert numbers([dict(id=0,t='Windows 11 update in 2026',body=[])]) == []


def test_release_rejects_underfilled_numbers_and_empty_categories():
    stories=[dict(id=i,cat=c,t=f'Test {i+1} GB') for i,c in enumerate(['AI','Technology','Business','Founders','Launches','Geopolitics'])]
    page=dict(issue='2026-12-27',stories=stories,nums=numbers(stories),brief=[[i,'Brief'] for i in range(3)])
    require_complete_sections(page)
    page['nums']=page['nums'][:1]
    with pytest.raises(ValueError,match='five sourced figures'):require_complete_sections(page)
    page['nums']=numbers(stories)
    page['stories'][-1]['cat']='AI'
    with pytest.raises(ValueError,match='Geopolitics'):require_complete_sections(page)
