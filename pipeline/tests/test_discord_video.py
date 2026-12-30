import json
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone

import pytest

from pipeline.social import discord_video as dv, platforms, store

SITE = 'https://bought.media'
URL = SITE + '/issues/2026-12-30/shot-1-1080p-abcdef.mp4'
MEDIA = dict(video=URL, portrait=True, chapters=[dict(start=0)])
POST = dict(media=MEDIA, text='Bought {link}', link=SITE)
NOW = datetime(2026, 12, 30, 6, 12, tzinfo=timezone.utc)


@pytest.fixture
def film(tmp_path, monkeypatch):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('requires FFmpeg and FFprobe')
    monkeypatch.setenv('BOUGHT_OUT', str(tmp_path / 'out'))
    source = tmp_path / 'original.mp4'
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                    'testsrc2=size=1080x1920:rate=24:duration=2', '-f', 'lavfi',
                    '-i', 'sine=frequency=880:duration=2', '-c:v', 'libx264', '-threads', '2',
                    '-preset', 'ultrafast', '-crf', '12', '-c:a', 'aac', str(source)], check=True)
    return source


def test_real_copy_keeps_every_frame_and_audio_and_rejects_broken_cache(film, monkeypatch):
    data = film.read_bytes()
    assert len(data) > 500_000
    assert dv.attachment(URL, data, len(data)) == data
    limit = 500_000
    copy = dv.attachment(URL, data, limit)
    path = dv._cache(URL, data, limit)
    assert len(copy) <= limit and copy == path.read_bytes() and film.read_bytes() == data
    assert dv._inspect(path) == pytest.approx((2, 2, 48), abs=0.05)
    assert dv._cache(URL, b"changed", limit) != path
    assert dv._cache(URL, data, limit-100) != path
    with pytest.raises(ValueError, match='lost frames'):
        dv._validate_copy(path, (2, 2, 49), limit)
    with pytest.raises(ValueError, match='duration'):
        dv._validate_copy(path, (2, 10, 48), limit)
    def unexpected_encode(*args):
        raise AssertionError('encoding required')
    monkeypatch.setattr(dv, '_encode', unexpected_encode)
    assert dv.attachment(URL, data, limit) == copy
    path.write_bytes(b'corrupt')
    with pytest.raises(AssertionError, match='encoding required'):
        dv.attachment(URL, data, limit)


def test_unsuitable_film_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv('BOUGHT_OUT', str(tmp_path))
    monkeypatch.setattr(dv, '_run', lambda *a, **k: json.dumps({'streams': [
        dict(codec_type='video', codec_name='h264', duration='10', nb_frames='240', width=360, height=640),
        dict(codec_type='audio', codec_name='aac', duration='10')]}))
    with pytest.raises(ValueError, match='1080x1920'):
        dv.attachment(URL, b'low')
    with pytest.raises(ValueError, match='too long'):
        dv._encode(None, None, 3000, dv.SMALL_LIMIT)


def network(monkeypatch, codes, missing=False):
    monkeypatch.setenv('CONNECT_DISCORD_WEBHOOK_URL', 'https://discord.com/api/webhooks/1/test')
    monkeypatch.setattr(dv, 'SMALL_LIMIT', 5)
    sizes, posted = [], []
    def prepare(url, data, limit=dv.NORMAL_LIMIT):
        assert url == URL and data == b'web_original'
        sizes.append(limit)
        return b'first-round' if limit == dv.NORMAL_LIMIT else b'tiny'
    monkeypatch.setattr(dv, 'attachment', prepare)
    def http(method, url, **kwargs):
        assert method == 'POST' and 'wait=true' in url
        raw = kwargs['raw']
        posted.append(raw)
        code = codes.pop(0)
        if code is None:
            raise platforms.PostError("timeout")
        if code != 200:
            return code, {'message': 'Rejected'}, {}
        item = dict(filename='story.mp4', size=11 if b'first-round' in raw else 4,
                    height=1920, width=360 if missing else 1080)
        return 200, dict(id='posted-id', attachments=[item]), {}
    return platforms.Discord(request=http, fetch=lambda *a: b'web_original'), sizes, posted


def test_413_retries_full_resolution_once_from_original(monkeypatch):
    net, sizes, posts = network(monkeypatch, [413, 200])
    assert net.post(POST)['id'] == 'posted-id'
    assert sizes == [dv.NORMAL_LIMIT, dv.SMALL_LIMIT]
    assert b'first-round' in posts[0] and b'tiny' in posts[1]
    assert b'web_original' not in posts[0] and len(posts) == 2


@pytest.mark.parametrize('codes,count', [([413, 413], 2), ([500], 1), ([429], 1), ([401], 1), ([None], 1)])
def test_failed_or_ambiguous_send_never_creates_extra_posts(monkeypatch, codes, count):
    net, sizes, posts = network(monkeypatch, codes)
    with pytest.raises(platforms.PostError):
        net.post(POST)
    assert len(posts) == count


def test_mismatched_receipt_cannot_be_counted_or_automatically_retried(monkeypatch):
    net, sizes, posts = network(monkeypatch, [200], missing=True)
    with pytest.raises(platforms.PostError, match='Do not resend'):
        net.post(POST)
    assert len(posts) == 1


def test_prepare_only_upcoming_public_own_website_video_without_sending(tmp_path, monkeypatch):
    d = sqlite3.connect(':memory:')
    d.row_factory = sqlite3.Row
    store.migrate(d)
    d.execute('CREATE TABLE issues(date TEXT, state TEXT)')
    d.execute("INSERT INTO issues VALUES ('2026-12-30','ready')")
    d.execute("INSERT INTO social_settings VALUES('auto_post','1')")
    d.execute("""INSERT INTO social_posts(issue, platform, kind, token, text, link, target, media, scheduled_at, created_at)
              VALUES ('2026-12-30','discord','roundup','x','x','x','x',?,'2026-12-30T06:20:00Z','now')""",
              (json.dumps(MEDIA),))
    path = tmp_path / URL.removeprefix(SITE + '/')
    path.parent.mkdir(parents=True)
    path.write_bytes(b'web_original')
    seen = []
    monkeypatch.setattr(dv, 'NORMAL_LIMIT', 5)
    monkeypatch.setattr(dv, 'attachment', lambda *args: seen.append(args))
    dv.warm_next(d, NOW, SITE, tmp_path)
    assert seen == []
    d.execute("UPDATE issues SET state='live'")
    dv.warm_next(d, NOW, 'https://example.test', tmp_path)
    dv.warm_next(d, NOW.replace(minute=1), SITE, tmp_path)
    assert seen == []
    dv.warm_next(d, NOW, SITE, tmp_path)
    assert seen == [(URL, b'web_original')]
    assert d.execute('SELECT status FROM social_posts').fetchone()[0] == 'planned'
    d.execute("UPDATE social_posts SET status='posted'")
    dv.warm_next(d, NOW, SITE, tmp_path)
    assert len(seen) == 1
