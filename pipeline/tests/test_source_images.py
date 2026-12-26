import copy
import io
import json

from PIL import Image
import pytest

from pipeline import imagelib, source_images

DAY = '2026-12-20'


def photo(width=600, height=300):
    data = io.BytesIO()
    Image.new('RGB', (width, height), 'teal').save(data, 'PNG')
    return data.getvalue()


def page():
    return dict(issue=DAY, stories=[dict(id=0, uid='one', t='A source-backed story',
        picture='https://cdn.example/news.png', media='pic', credit='Original photographer',
        src=['Publisher', 'https://example.com/article'], dek='What happened', why='Why it matters')])


def test_serves_verified_copy_and_keeps_original_link_and_credit(tmp_path):
    data = page()
    folder, library = tmp_path/'issue', tmp_path/'library'
    result = source_images.cache_page(data, folder, library_root=library, fetch=lambda *a: photo())
    story = data['stories'][0]
    assert result['cached'] == 1 and story['picture'].startswith(f'issues/{DAY}/images/')
    assert source_images.local_path(story['picture'], folder, DAY).read_bytes() == photo()
    assert story['picture_source'] == 'https://cdn.example/news.png'
    assert story['credit'] == 'Original photographer' and story['src'][1] == 'https://example.com/article'
    assert story['picture_width'] == 600 and story['picture_height'] == 300
    assert imagelib.entries(library)[0]['uses'][0]['article_url'] == story['src'][1]


def test_private_reference_copy_survives_source_server_failure(tmp_path):
    library, folder = tmp_path/'library', tmp_path/'issue'
    imagelib.keep('https://cdn.example/news.png', dict(issue=DAY, article_id='one'),
                  'test', root=library, fetch=lambda *a: photo())
    def unavailable(*a):
        raise AssertionError('A verified reference copy should avoid external requests')
    data = page()
    source_images.cache_page(data, folder, library_root=library, fetch=unavailable)
    assert source_images.validate_picture(data['stories'][0]['picture'], folder, DAY)
    # Losing a delivery file can be repaired from the reference library too.
    source_images.local_path(data['stories'][0]['picture'], folder, DAY).unlink()
    source_images.cache_page(data, folder, library_root=library, fetch=unavailable)
    assert source_images.validate_picture(data['stories'][0]['picture'], folder, DAY)


@pytest.mark.parametrize('content', [b'<html>Access denied</html>', photo(117, 88), photo(600, 1)])
def test_invalid_images_become_text_without_dropping_the_article(tmp_path, content):
    data = page(); original = copy.deepcopy(data['stories'][0])
    result = source_images.cache_page(data, tmp_path/'issue', library_root=tmp_path/'library', fetch=lambda *a: content)
    story = data['stories'][0]
    assert result['text_only'] == 1 and story['picture'] is None and story['media'] == 'none'
    for key in ('uid', 't', 'src', 'dek', 'why', 'credit'):
        assert story[key] == original[key]


def test_connection_failure_becomes_text(tmp_path):
    def unavailable(*a):
        raise OSError('HTTP 403')
    data = page()
    source_images.cache_page(data, tmp_path, library_root=tmp_path/'library', fetch=unavailable)
    assert data['stories'][0]['picture'] is None


def test_repeat_cache_is_idempotent_and_does_not_fetch_again(tmp_path):
    data = page()
    source_images.cache_page(data, tmp_path/'issue', library_root=tmp_path/'library', fetch=lambda *a: photo())
    original = copy.deepcopy(data)
    def never(*a):
        raise AssertionError('Unexpected re-download')
    result = source_images.cache_page(data, tmp_path/'issue', library_root=tmp_path/'library', fetch=never)
    assert data == original and result['already_cached'] == 1


def test_local_path_cannot_escape_issue_directory(tmp_path):
    (tmp_path/'private.png').write_bytes(photo())
    with pytest.raises(ValueError, match='unsafe'):
        source_images.local_path(f'issues/{DAY}/../private.png', tmp_path/'issue', DAY)


def test_repair_preserves_publication_media_articles_and_statistics(tmp_path, monkeypatch):
    monkeypatch.setenv('BOUGHT_DATA', str(tmp_path/'private'))
    monkeypatch.setattr(imagelib, 'download', lambda *a: photo())
    data = page()
    for i in range(1, 50):
        data['stories'].append(dict(id=i, uid=str(i), t=f'Story {i}',
            src=['Source',f'https://example.com/{i}'], dek='What happened', why='Why it matters', picture=None))
    data.update(issue_number=7, stats={'published':50}, videos=[{'video':'unchanged.mp4'}],
                podcast={'audio_url':'unchanged.mp3'}, preparation={'published_at':'2026-12-20T06:45:50Z'})
    public = tmp_path/'public'; dest=public/'issues'/DAY; dest.mkdir(parents=True)
    path = dest/'issue.json'; path.write_text(json.dumps(data)); original=path.read_bytes()
    result=source_images.repair(public, DAY); repaired=json.loads(path.read_text())
    assert result['cached'] == 1 and open(result['backup'],'rb').read() == original
    for key in ('issue_number','stats','videos','podcast','preparation'):
        assert repaired[key] == data[key]
    assert [s['uid'] for s in repaired['stories']] == [s['uid'] for s in data['stories']]
    before=path.read_bytes(); assert 'backup' not in source_images.repair(public,DAY)
    assert path.read_bytes() == before

@pytest.mark.parametrize('cached', [False, True])
def test_publisher_fallback_is_not_a_story_photo_even_when_cached(tmp_path, cached):
    data = page()
    original = 'https://i0.wp.com/technode.com/wp-content/uploads/2021/08/technode-news-feed-1-1.png?fit=540%2C540'
    folder = tmp_path/'issue'
    if cached:
        folder.mkdir()
        (folder/'old.png').write_bytes(photo())
        data['stories'][0].update(picture=f'issues/{DAY}/old.png', picture_source=original)
    else:
        data['stories'][0]['picture'] = original
    def never_fetch(*args):
        raise AssertionError('A known outlet fallback must not be downloaded')
    result = source_images.cache_page(data, folder, library_root=tmp_path/'library', fetch=never_fetch)
    assert result['text_only'] == 1 and result['already_cached'] == 0
    assert data['stories'][0]['picture'] is None
    assert data['stories'][0]['src'] == ['Publisher', 'https://example.com/article']
