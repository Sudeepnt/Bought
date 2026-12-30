"""The video and text selections must also be testable on a clean checkout."""
import pytest

from pipeline.edition_contract import require_roundups
from pipeline.tests.test_roundup_selection import fixture as roundup_stories


@pytest.fixture
def page():
    stories, videos = roundup_stories()
    sections = ('AI', 'Technology', 'Business', 'Founders', 'Launches', 'Geopolitics')
    stories.extend(dict(id=f'article-{i}') for i in range(20))
    for i, item in enumerate(stories):
        item.update(uid=item['id'], sz='lead' if i == 30 else 's', cat=sections[i % len(sections)])
    return dict(issue='2026-12-29', stories=stories, videos=videos,
                video_selection=dict(ranked_ids=[s['uid'] for s in stories]),
                brief=[[s['id'], 'Update'] for s in stories[30:33]],
                nums=[[str(i), 'Units sold', s['id']] for i, s in enumerate(stories[30:35], 1)])


def test_20_additional_stories_and_populated_sections_are_required(page):
    require_roundups(page)
    victim = page['stories'].pop()
    page['video_selection']['ranked_ids'].remove(victim['uid'])
    with pytest.raises(ValueError, match='20 additional'):
        require_roundups(page)


def test_section_must_have_a_story_outside_the_films(page):
    for story in page['stories'][30:]:
        if story['cat'] == 'Founders':
            story['cat'] = 'Business'
    with pytest.raises(ValueError, match='not covered by video: Founders'):
        require_roundups(page)


def test_video_story_cannot_be_front_card(page):
    page['stories'][0]['sz'] = 'top'
    with pytest.raises(ValueError, match='must not repeat'):
        require_roundups(page)
