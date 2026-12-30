import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess
from pipeline.prepare_roundup import timeline_labels, available_image, extract_optional_footage


class RoundupLabelsTests(unittest.TestCase):
    def test_fresh_edition_does_not_inherit_preview_count_or_date(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'edition.json').write_text(json.dumps(dict(issue='2026-12-19', labels=dict(
                category_label='BUSINESS + FOUNDERS', intro_line1='IN BUSINESS', intro_line2='AND FOUNDERS'))))
            labels = timeline_labels(root, 'business', 10)
            self.assertEqual(labels['intro_main'], '10 STORIES')
            self.assertEqual(labels['footer_label'], 'PREPARED 19 DEC 2026')
            self.assertEqual(labels['category_label'], 'BUSINESS + FOUNDERS')
            self.assertNotIn('16 DEC', str(labels))

    def test_undated_studio_never_fabricates_a_reporting_date(self):
        with tempfile.TemporaryDirectory() as folder:
            labels = timeline_labels(folder, 'technology', 7)
            self.assertEqual(labels['intro_main'], '7 STORIES')
            self.assertEqual(labels['footer_label'], '')

    def test_daily_video_refuses_fewer_than_fifty_before_creating_media(self):
        from pipeline.prepare_roundup import prepare
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'editorial.json').write_text('[]')
            (root/'plan.json').write_text(json.dumps({'stories': [{'id': str(i)} for i in range(49)]}))
            with self.assertRaisesRegex(ValueError, 'at least 50 distinct'):
                prepare(root, 'technology', 'intro')
            self.assertFalse((root/'episodes').exists())

    def test_unavailable_image_and_footage_are_recorded_and_skipped(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fallbacks = []
            self.assertIsNone(available_image(root/'missing.jpg', 'story', fallbacks))
            clip = dict(file=str(root/'missing.mp4'), seconds=3, credit='Source', url='https://example.com')
            self.assertIsNone(extract_optional_footage(root, 'story', clip, fallbacks))
            self.assertEqual([x['media'] for x in fallbacks], ['image', 'video'])
            self.assertFalse((root/'assets').exists())

    def test_undecodable_footage_does_not_reuse_old_frames(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            clip_file = root/'bad.mp4'
            clip_file.write_bytes(b'not a video')
            clip = dict(file=str(clip_file), seconds=3, credit='Source', url='https://example.com')
            fallbacks = []
            with patch('pipeline.prepare_roundup.subprocess.run', side_effect=subprocess.CalledProcessError(1, 'ffmpeg')):
                self.assertIsNone(extract_optional_footage(root, 'story', clip, fallbacks))
            self.assertEqual(fallbacks[0]['reason'], 'footage extraction failed or produced no frames')
            self.assertEqual(list((root/'assets').iterdir()), [])
