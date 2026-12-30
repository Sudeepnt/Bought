"""Check the visible newspaper even when a whole section leads a film."""
import unittest
from pipeline.review_edition import layout_reader_pages


class VisibleEditionTests(unittest.TestCase):
    def setUp(self):
        self.items, stories = [], []
        self.covered = {str(i) for i in range(10)}
        for i, category in enumerate(['Launches'] * 10 + ['AI', 'AI', 'Technology', 'Business',
                                                           'Founders', 'Launches', 'Geopolitics']):
            self.items.append(dict(id=str(i), editor=dict(section=category, rank=i,
                                                         front='lead' if i == 10 else 'none')))
            stories.append(dict(id=i, uid=str(i), cat=category, sz='b', t=f'Company {i} released a product',
                                dek=f'The order covered {i} units.', body=[], why=''))
        self.page = dict(issue='2026-12-30', stories=stories)
        self.figures = [dict(uid=str(i), value=f'{i} units', context='Volume of the order') for i in range(10, 15)]

    def test_visible_lead_does_not_depend_on_hidden_chapter_count(self):
        layout_reader_pages(self.page, self.items, self.covered, self.figures)
        self.assertEqual(['lead'] + ['xl'] * 6, [s['sz'] for s in self.page['stories'][10:]])
        self.assertEqual([10, 11, 12], [row[0] for row in self.page['brief']])
        self.assertEqual([10, 11, 12, 13, 14], [row[2] for row in self.page['nums']])
        self.assertEqual(list(range(17)), [s['id'] for s in self.page['stories']])

    def test_only_text_story_cannot_leave_its_page_empty(self):
        self.covered.add('11')
        with self.assertRaisesRegex(ValueError, 'section lead: AI'):
            layout_reader_pages(self.page, self.items, self.covered, self.figures)

    def test_figure_must_match_its_own_article(self):
        self.figures[0]['value'] = '0 units'
        with self.assertRaisesRegex(ValueError, 'figure missing'):
            layout_reader_pages(self.page, self.items, self.covered, self.figures)

    def test_distinct_links_required(self):
        self.figures[1] = self.figures[0]
        with self.assertRaisesRegex(ValueError, 'distinct stories'):
            layout_reader_pages(self.page, self.items, self.covered, self.figures)
