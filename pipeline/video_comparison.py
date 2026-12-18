"""Create an isolated, reproducible compression study of one existing video.

The original and newspaper JSON are never modified. The comparison manifest
is written last, after every optimized MP4 has finished and been verified.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

PROFILES = [('2k', 1440, 24, 3200), ('1080p', 1080, 23, 1800), ('720p', 720, 24, 850)]


def probe(path):
    return json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_format',
        '-show_streams', '-of', 'json', str(path)]))


def describe(path, url, label):
    meta = probe(path)
    video = next(s for s in meta['streams'] if s['codec_type'] == 'video')
    return dict(url=url, label=label, bytes=path.stat().st_size,
                width=video['width'], height=video['height'],
                duration=float(meta['format']['duration']), bitrate=int(meta['format']['bit_rate']))


def build(source, out, original_url, poster):
    source, out = Path(source).resolve(), Path(out).resolve()
    if not source.is_file() or not original_url.startswith('/issues/'):
        raise ValueError('Use an existing original and its public issue URL')
    original = describe(source, original_url, 'Original · 2K')
    if (original['width'], original['height']) != (1440, 2560):
        raise ValueError('The selected original must be native portrait 2K')
    checksum = hashlib.sha256(source.read_bytes()).hexdigest()
    out.mkdir(parents=True, exist_ok=True)
    versions = {}
    with tempfile.TemporaryDirectory(prefix='.compression-', dir=out) as tmp:
        for key, width, crf, rate in PROFILES:
            name = f'geopolitics-{key}-{checksum[:12]}-v1.mp4'
            path = out / name
            if not path.exists():
                temp = Path(tmp) / name
                print(f'Compressing {key}: {width}x{width*16//9}', flush=True)
                subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                    '-i', str(source), '-map', '0:v:0', '-map', '0:a:0',
                    '-vf', f'scale={width}:{width*16//9}:flags=lanczos',
                    '-c:v', 'libx264', '-threads', '2', '-preset', 'veryfast', '-crf', str(crf),
                    '-maxrate', f'{rate}k', '-bufsize', f'{rate*2}k', '-pix_fmt', 'yuv420p',
                    '-g', '48', '-c:a', 'aac', '-b:a', '96k', '-movflags', '+faststart', str(temp)], check=True)
                check = describe(temp, name, key)
                if abs(check['duration'] - original['duration']) > .15 or check['bytes'] >= original['bytes']:
                    raise ValueError('Compressed video must preserve duration and reduce size')
                os.replace(temp, path)
            info = describe(path, name, {'2k':'Compressed · 2K', '1080p':'Compressed · 1080p', '720p':'Compressed · 720p'}[key])
            info['reduction_pct'] = round((1-info['bytes']/original['bytes'])*100, 1)
            info['encoding'] = dict(codec='H.264', crf=crf, maxrate_kbps=rate, audio_kbps=96, faststart=True)
            versions[key] = info
            print(f'{key}: {info["bytes"]} bytes ({info["reduction_pct"]}% smaller)', flush=True)
    result = dict(title='Technology & Geopolitics', issue='2026-12-16', source_sha256=checksum,
                  poster=poster, original=original, versions=versions, default='1080p')
    temp = out / '.comparison.json.tmp'
    temp.write_text(json.dumps(result, indent=2) + '\n')
    os.replace(temp, out / 'comparison.json')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--original-url', required=True)
    parser.add_argument('--poster', required=True)
    args = parser.parse_args()
    build(args.source, args.out, args.original_url, args.poster)
