"""Prepare approved 1080p playback copies and tiny previews; preserve 2K masters."""
import argparse
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .video_comparison import describe


def prepare(folder, issue, videos, reuse=None):
    date.fromisoformat(issue)
    folder = Path(folder).resolve()
    prefix = f'issues/{issue}/'
    reuse_meta = json.loads(Path(reuse).read_text()) if reuse else None
    result = []
    for item in videos:
        video = dict(item)
        if not video['video'].startswith(prefix):
            raise ValueError('Video must belong to this issue')
        source = (folder / video['video'][len(prefix):]).resolve()
        if not source.is_relative_to(folder) or not source.is_file():
            raise ValueError('Missing or unsafe master video')
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        original = describe(source, video['video'], 'Original')
        name = f'{source.stem}-1080p-{digest[:12]}.mp4'
        preview_name = f'{source.stem}-preview-{digest[:12]}.mp4'
        playback, preview = folder/name, folder/preview_name
        with tempfile.TemporaryDirectory(prefix='.playback-', dir=folder) as tmp:
            if not playback.exists():
                temp = Path(tmp)/name
                if reuse_meta and reuse_meta['source_sha256'] == digest:
                    shutil.copy2(Path(reuse).parent/reuse_meta['versions']['1080p']['url'], temp)
                else:
                    print(f'Compressing {source.name} to 1080p', flush=True)
                    subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-nostdin', '-y', '-i', str(source),
                        '-map', '0:v:0', '-map', '0:a:0', '-vf', 'scale=1080:1920:flags=lanczos',
                        '-c:v', 'libx264', '-threads', '2', '-preset', 'veryfast', '-crf', '23',
                        '-maxrate', '1800k', '-bufsize', '3600k', '-pix_fmt', 'yuv420p', '-g', '48',
                        '-c:a', 'aac', '-b:a', '96k', '-movflags', '+faststart', str(temp)], check=True)
                info = describe(temp, name, '1080p')
                if abs(info['duration']-original['duration']) > .15 or info['bytes'] >= original['bytes'] or (info['width'], info['height']) != (1080,1920):
                    raise ValueError('Invalid compressed copy')
                os.replace(temp, playback)
            if not preview.exists():
                temp = Path(tmp)/preview_name
                subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-nostdin', '-y', '-i', str(source),
                    '-t', '4', '-vf', 'scale=720:1280:flags=lanczos', '-an', '-c:v', 'libx264',
                    '-threads', '2', '-preset', 'veryfast', '-crf', '26', '-maxrate', '650k',
                    '-bufsize', '1300k', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(temp)], check=True)
                if temp.stat().st_size > 1024*1024:
                    raise ValueError('Preview exceeds the preload budget')
                os.replace(temp, preview)
        video.update(playback=prefix+name, preview=prefix+preview_name,
                     playback_bytes=playback.stat().st_size, preview_bytes=preview.stat().st_size,
                     delivery_profile='1080p-crf23-v1')
        from .hls_delivery import prepare as prepare_hls
        video.update(prepare_hls(playback,folder,prefix))
        result.append(video)
        print(f'{source.name}: {video["playback_bytes"]/1e6:.1f} MB; preview {video["preview_bytes"]} bytes', flush=True)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--public', type=Path, required=True)
    parser.add_argument('--issue', required=True)
    parser.add_argument('--reuse-comparison', type=Path)
    args = parser.parse_args()
    date.fromisoformat(args.issue)
    folder = args.public/'issues'/args.issue
    path = folder/'issue.json'
    original = path.read_bytes()
    page = json.loads(original)
    from .edition_contract import require_count, require_explanations
    require_count(page['stories']); require_explanations(page['stories'])
    page['videos'] = prepare(folder, args.issue, page.get('videos', []), args.reuse_comparison)
    if path.read_bytes() != original:
        raise ValueError('Edition changed during compression; refusing to overwrite')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup = args.public.parent/'backups'/f'video-compression-{stamp}'
    backup.mkdir(parents=True)
    (backup/'issue.json').write_bytes(original)
    temporary = folder/'.issue-media.json.tmp'
    temporary.write_text(json.dumps(page, ensure_ascii=False, indent=1)+'\n')
    os.replace(temporary, path)
    # Remove stale precompressed JSON copies; the server can compress this revision.
    for suffix in ('.br','.gz'):
        path.with_name(path.name+suffix).unlink(missing_ok=True)
