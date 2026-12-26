"""Verified source-image copies for newspaper readers, with a text-only fallback.

Downloads happen during publication/repair, never through a public proxy URL.
The private reference library and original article links remain intact.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import re
import tempfile

from PIL import Image

from . import imagelib

log = logging.getLogger(__name__)


def inspect(data):
    if not data or len(data) > imagelib.MAX_BYTES:
        raise ValueError('Source image is empty or too large')
    with Image.open(io.BytesIO(data)) as image:
        kind, (width, height) = image.format, image.size
        if kind not in imagelib.EXTENSIONS or width < imagelib.MIN_WIDTH or height < 120 or width*height > 40_000_000:
            raise ValueError('Source image is unsupported or too small')
        image.verify()
    with Image.open(io.BytesIO(data)) as image:
        image.load()
    return kind, width, height


def atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(data)
        name = temp.name
    try:
        os.chmod(name, 0o644)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def local_path(url, folder, issue):
    prefix = f'issues/{issue}/'
    if not isinstance(url, str) or not url.startswith(prefix):
        raise ValueError('Image must belong to this issue')
    root = Path(folder).resolve()
    path = (root/url[len(prefix):]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError('Missing or unsafe cached source image')
    return path


def cache_page(page, folder, user_agent='Bought newspaper source-image cache', *, library_root=None, fetch=None):
    """Cache only genuine decodable source images; failed stories become text."""
    issue = date.fromisoformat(page['issue']).isoformat()
    folder = Path(folder)
    library = Path(library_root or imagelib.folder()).resolve()
    known = {}
    for meta in library.glob('*.json'):
        try:
            entry = json.loads(meta.read_text())
            path = (library/entry['file']).resolve()
            if path.is_relative_to(library) and path.is_file():
                for url in entry.get('image_urls', []):
                    known[url] = path
        except (ValueError, KeyError, OSError):
            continue
    fetch = fetch or imagelib.download
    result = dict(cached=0, text_only=0, already_cached=0)
    for story in page['stories']:
        picture = story.get('picture')
        if not picture:
            continue
        original = story.get('picture_source') or imagelib.hotlink(picture)
        try:
            # This publisher-wide fallback is a logo card, not article evidence.
            # Check original URLs too, so a previously cached copy cannot revive it.
            if re.search(r'/logos?/|favicon|placeholder|/badges/|technode-news-feed', original, re.I):
                raise ValueError('Publisher placeholder is not a story picture')
            data = None
            if picture.startswith(f'issues/{issue}/'):
                try:
                    data = local_path(picture, folder, issue).read_bytes()
                    inspect(data)
                    if story.get('picture_sha256') and hashlib.sha256(data).hexdigest() != story['picture_sha256']:
                        raise ValueError('Cached image checksum changed')
                    result['already_cached'] += 1
                except (ValueError, OSError):
                    data = None
            if data is None:
                if not original or re.search(r'/logos?/|favicon|placeholder|/badges/', original, re.I):
                    raise ValueError('No usable source picture')
                cached = known.get(original)
                try:
                    data = cached.read_bytes() if cached else fetch(original, user_agent)
                    inspect(data)
                except (ValueError, OSError):
                    if not cached:
                        raise
                    data = fetch(original, user_agent)
                inspect(data)
                if not cached:
                    context = dict(issue=issue, article_id=story['uid'], headline=story['t'],
                                   source=story['src'][0], article_url=story['src'][1])
                    imagelib.keep(original, context, user_agent, root=library,
                                  fetch=lambda url, agent: data)
            kind, width, height = inspect(data)
            digest = hashlib.sha256(data).hexdigest()
            relative = f'images/{digest[:20]}.{imagelib.EXTENSIONS[kind]}'
            target = folder/relative
            if not target.exists() or target.read_bytes() != data:
                atomic(target, data)
            story.update(picture=f'issues/{issue}/{relative}', picture_width=width,
                         picture_height=height, picture_sha256=digest)
            if original:
                story['picture_source'] = original
            result['cached'] += 1
        except Exception as exc:
            log.warning('Story %s runs as text: %s', story.get('uid'), str(exc)[:160])
            story['picture'] = None
            if original:
                story['picture_source'] = original
            if story.get('media') == 'pic':
                story['media'] = 'none'
            result['text_only'] += 1
    return result


def validate_picture(url, folder, issue):
    path = local_path(url, folder, issue)
    inspect(path.read_bytes())
    return path


def repair(public, issue):
    """Repair an existing edition without republishing news or sending email."""
    date.fromisoformat(issue)
    public = Path(public).resolve()
    path = public/'issues'/issue/'issue.json'
    original = path.read_bytes()
    page = json.loads(original)
    if page.get('issue') != issue:
        raise ValueError('Edition date does not match the repair target')
    from .edition_contract import require_count, require_explanations
    require_count(page['stories']); require_explanations(page['stories'])
    from .config import load_config
    result = cache_page(page, path.parent, load_config().user_agent)
    if path.read_bytes() != original:
        raise ValueError('Edition changed during image repair')
    if page != json.loads(original):
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        backup = public.parent/'backups'/f'source-images-{issue}-{stamp}'/'issue.json'
        atomic(backup, original)
        atomic(path, (json.dumps(page, ensure_ascii=False, indent=1)+'\n').encode())
        for suffix in ('.br', '.gz'):
            path.with_name(path.name+suffix).unlink(missing_ok=True)
        result['backup'] = str(backup)
    return dict(issue=issue, **result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--issue', required=True)
    parser.add_argument('--public', type=Path)
    args = parser.parse_args()
    if args.public is None:
        from .desk import public_dir
        args.public = public_dir()
    print(json.dumps(repair(args.public, args.issue), indent=2))
