"""Private edition gates must not relax the production contract."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from pipeline import review_edition
from pipeline.review_edition import validate, english, build, review_stats, stable_ids
from pipeline.roundups import check_issue


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        stories = [dict(id=str(i), title=f'Company {i} launches a product',
                        subject=f'Company {i}', text='A source-backed report.',
                        geography='Digital economy', source_date='2026-12-15',
                        source_url=f'https://example.com/news/{i}') for i in range(15)]
        for story in stories:
            story['article'] = dict(dek='A company has announced a product preview.', why='The release gives developers a new option to evaluate in their workflows.',
                body=[' '.join(['The source explains the feature, its availability and how the product is intended to work.'] * 4),
                      ' '.join(['The evaluation has limits and readers need evidence from their own use case before relying on the result.'] * 4)])
        episodes = []
        for n in range(3):
            path = self.root / f'{n}.json'
            chunks = [dict(slug='intro')] + [dict(id=str(i), title=stories[i]['title'], world_id=f'T{i}') for i in range(n*5,n*5+5)]
            path.write_text(json.dumps(dict(chunks=chunks)))
            episodes.append(dict(title='Technology and launches', timeline=str(path)))
        self.plan = dict(issue='2026-12-16', language='en', english_reviewed=True,
                         stories=stories, episodes=episodes)

    def test_complete_review(self):
        validate(self.plan)

    def test_assembled_review_exports_original_dates_for_release_validator(self):
        public = self.root/'repo/public'
        public.mkdir(parents=True)
        (public/'index.html').write_text('<html><body></body></html>')
        for story in self.plan['stories']:
            source = self.root/(story['id']+'-source.json')
            source.write_text(json.dumps(dict(source_accessible=True,
                canonical_url=story['source_url'])))
            story.update(evidence=str(source), publisher='Source', section='Technology')
        for n, episode in enumerate(self.plan['episodes']):
            movie = self.root/f'{n}.mp4'
            movie.write_bytes(b'video fixture')
            episode['video'] = str(movie)
            path = Path(episode['timeline'])
            timeline = json.loads(path.read_text())
            timeline['duration'] = 90
            for i, chunk in enumerate(timeline['chunks']):
                chunk['start'] = i*10
            path.write_text(json.dumps(timeline))
        self.plan['spare_stories'] = [dict(self.plan['stories'][0], id='spare-1', title='Reserve Corp waits its turn',
                                           source_url='https://example.com/news/spare-1')]
        plan = self.root/'plan.json'
        plan.write_text(json.dumps(self.plan))

        def cached_audio(cfg, feed, dest, cache):
            (dest/'podcast.mp3').write_bytes(b'audio fixture')
            (dest/'podcast.json').write_text(json.dumps(dict(manifest='checked-audio',
                duration_s=300, chapters=[dict(id=s['id'], start=i*10, end=i*10+8)
                    for i, s in enumerate(self.plan['stories'])])))
            return dict(complete=True)

        output = self.root/'private'
        with patch.object(review_edition, '__file__', str(self.root/'repo/pipeline/review_edition.py')), \
                patch('pipeline.podcast.build_podcast', side_effect=cached_audio), \
                patch.object(review_edition, 'probe', return_value=90), \
                patch('subprocess.run'):
            build(plan, output)
        evidence = json.loads((output/'review-evidence.json').read_text())
        self.assertTrue(evidence['english_reviewed'])
        self.assertEqual(evidence['issue'], self.plan['issue'])
        self.assertEqual(evidence['source_dates'],
                         {s['id']:s['source_date'] for s in self.plan['stories']})
        self.assertEqual(set(evidence['source_evidence']),
                         {s['id'] for s in self.plan['stories']})
        written = [p for p in output.rglob('*') if p.is_file()]
        self.assertTrue(written)
        for path in written:                                  # prepared spares stay in the plan: no page, feed or report names them
            self.assertNotIn(b'spare-1', path.read_bytes(), path)
            self.assertNotIn(b'Reserve Corp', path.read_bytes(), path)

    def test_intake_snapshot_keeps_pool_counts_but_uses_actual_preview_outputs(self):
        self.plan['intake_stats'] = dict(read=100, sources=10, duplicates=5, unique=95,
            on_brief=25, off_brief=20, expired=50, scope='source_pool', intake_job=102,
            snapshot_at='2026-12-16T04:02:17Z', evidence='intake.log', published=50, videos=0)
        stats = review_stats(self.plan)
        self.assertEqual((stats['read'], stats['published'], stats['videos']), (100, 15, 3))
        self.plan['intake_stats']['unique'] = 100
        with self.assertRaisesRegex(ValueError, 'reconcile'):
            review_stats(self.plan)

    def test_unrecorded_intake_remains_unknown(self):
        self.assertIsNone(review_stats(self.plan))

    def test_previous_evening_intake_is_valid_but_older_or_future_snapshot_is_not(self):
        self.plan['intake_stats'] = dict(read=100, sources=10, duplicates=5, unique=95,
            on_brief=25, off_brief=20, expired=50, scope='source_pool', intake_job='intake-run:1',
            snapshot_at='2026-12-15T18:00:00Z', evidence='intake-stats.json')
        self.assertEqual(review_stats(self.plan)['published'], 15)
        for stamp in ['2026-12-14T18:00:00Z', '2026-12-17T18:00:00Z', 'invalid']:
            self.plan['intake_stats']['snapshot_at'] = stamp
            with self.assertRaisesRegex(ValueError, 'dated source-pool'):
                review_stats(self.plan)

    def test_expansion_keeps_existing_read_marks_and_story_links(self):
        page = dict(stories=[dict(id=0,uid='old'),dict(id=1,uid='new'),dict(id=2,uid='old-two')],
                    brief=[[2,'Headline']],nums=[['3','A count',1]],clips=[])
        stable_ids(page, ['old','old-two'])
        self.assertEqual([(s['uid'],s['id']) for s in page['stories']], [('old',0),('old-two',1),('new',2)])
        self.assertEqual(page['brief'][0][0], 1)
        self.assertEqual(page['nums'][0][2], 2)

    def test_non_english_script_and_missing_editorial_review(self):
        self.assertFalse(english('公司发布新产品'))
        self.plan['english_reviewed'] = False
        with self.assertRaisesRegex(ValueError, 'English editorial review'):
            validate(self.plan)

    def test_headline_names_company(self):
        self.plan['stories'][0]['title'] = 'We raised money to solve a problem'
        with self.assertRaisesRegex(ValueError, 'name its subject'):
            validate(self.plan)

    def test_old_publication_not_new_submission(self):
        self.plan['stories'][0]['source_date'] = '2026-11-01'
        with self.assertRaisesRegex(ValueError, 'Stale'):
            validate(self.plan)

    def test_three_videos_cannot_repeat_a_story(self):
        path = Path(self.plan['episodes'][1]['timeline'])
        data = json.loads(path.read_text())
        data['chunks'][1] = dict(id='0', title=self.plan['stories'][0]['title'], world_id='T0')
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, 'different known stories'):
            validate(self.plan)

    def test_recolours_cannot_replace_distinct_category_concepts(self):
        path = Path(self.plan['episodes'][0]['timeline'])
        data = json.loads(path.read_text())
        for c in data['chunks'][1:]: c['world_id'] = 'T1'
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, 'variation'):
            validate(self.plan)

    def test_normal_roundup_still_needs_50(self):
        with self.assertRaisesRegex(ValueError, '50 distinct'):
            check_issue(dict(stories=[dict(uid=str(i)) for i in range(15)], videos=[]))

    def test_builder_refuses_production_tree_before_writing(self):
        path = self.root / 'plan.json'
        path.write_text(json.dumps(self.plan))
        public = Path(__file__).resolve().parents[2] / 'public'
        with self.assertRaisesRegex(ValueError, 'isolated private'):
            build(path, public / 'review')

    def test_short_video_script_cannot_be_the_article(self):
        self.plan['stories'][0]['article'] = dict(dek='A launch.', body=['A short voiceover.'])
        with self.assertRaisesRegex(ValueError, 'short video script'):
            validate(self.plan)

    def test_daily_assembly_refuses_small_plan_before_writing_output(self):
        self.plan['edition_type'] = 'daily'
        plan = self.root/'daily-plan.json'
        plan.write_text(json.dumps(self.plan))
        with self.assertRaisesRegex(ValueError, 'at least 50 distinct'):
            build(plan, self.root/'never-created')
        self.assertFalse((self.root/'never-created').exists())
