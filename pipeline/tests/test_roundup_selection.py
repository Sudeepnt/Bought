from copy import deepcopy
import pytest
from pipeline.roundup_selection import require_selection


def fixture():
    stories=[];videos=[]
    for bucket,kind in [('geopolitics','tech_geopolitics'),('technology','product_launch'),('business','company_development')]:
        review=[]
        for i in range(10):
            uid=f'{bucket}-{i}';url=f'https://example.com/{uid}'
            stories.append(dict(id=uid,source_url=url))
            review.append(dict(id=uid,kind=kind,source_url=url,reason='The original report describes this concrete category-specific development and its implications.'))
        videos.append(dict(bucket=bucket,chapters=[dict(id=r['id']) for r in review],selection_review=review))
    return stories,videos


def test_category_fit_cannot_be_omitted_or_padded():
    s,v=fixture();require_selection('2026-12-28',v,s)
    missing=deepcopy(v);missing[0].pop('selection_review')
    with pytest.raises(ValueError,match='category-fit'):require_selection('2026-12-28',missing,s)
    for row in v[0]['selection_review']:row['kind']='supporting_technology'
    with pytest.raises(ValueError,match='majority'):require_selection('2026-12-28',v,s)


def test_geopolitics_and_launches_must_lead():
    s,v=fixture();v[0]['selection_review'][0]['kind']='supporting_technology'
    with pytest.raises(ValueError,match='lead'):require_selection('2026-12-28',v,s)
    require_selection('2026-12-27',[],[])  # today's published films are untouched
