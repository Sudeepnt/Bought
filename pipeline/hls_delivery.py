"""Prepare reusable, unencrypted adaptive VOD segments from approved playback MP4s."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile


def prepare(source, folder, prefix):
    source, folder = Path(source), Path(folder)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    name = source.stem + '-hls-v2-' + digest[:12]
    target = folder/name
    if not (target/'delivery.json').is_file():
        with tempfile.TemporaryDirectory(prefix='.hls-', dir=folder) as tmp:
            stage = Path(tmp)/name
            stage.mkdir()
            master = ['#EXTM3U', '#EXT-X-VERSION:6', '#EXT-X-INDEPENDENT-SEGMENTS']
            for width, height, rate, bandwidth in [(360,640,180,280000),(480,854,350,480000),(720,1280,850,1050000),(1080,1920,1800,2200000)]:
                out = stage/str(width)
                out.mkdir()
                args = ['ffmpeg','-v','error','-xerror','-nostdin','-y','-i',str(source),'-map','0:v:0','-map','0:a:0']
                if width == 1080:
                    args += ['-c','copy']
                else:
                    args += ['-vf',f'scale={width}:{height}:flags=lanczos','-c:v','libx264','-threads','2',
                             '-preset','veryfast','-crf','25','-maxrate',f'{rate}k','-bufsize',f'{rate if width==360 else rate*2}k',
                             '-pix_fmt','yuv420p','-profile:v','high','-level:v','4.0','-g','96','-keyint_min','96',
                             '-sc_threshold','0','-force_key_frames','expr:gte(t,n_forced*4)','-c:a','aac','-b:a','48k' if width==360 else '64k']
                args += ['-f','hls','-hls_time','4','-hls_playlist_type','vod','-hls_flags','independent_segments',
                         '-hls_segment_filename',str(out/'segment-%04d.ts'),str(out/'index.m3u8')]
                subprocess.run(args, check=True)
                subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(out/'index.m3u8'),'-f','null','-'],check=True)
                master += [f'#EXT-X-STREAM-INF:BANDWIDTH={bandwidth},RESOLUTION={width}x{height}',f'{width}/index.m3u8']
            (stage/'master.m3u8').write_text('\n'.join(master)+'\n')
            files = {str(p.relative_to(stage)):hashlib.sha256(p.read_bytes()).hexdigest() for p in stage.rglob('*') if p.is_file()}
            (stage/'delivery.json').write_text(json.dumps(dict(source_sha256=digest,files=files),indent=2))
            os.replace(stage,target)
    meta = json.loads((target/'delivery.json').read_text())
    if meta['source_sha256'] != digest:
        raise ValueError('Adaptive delivery source changed')
    for relative, expected in meta['files'].items():
        path = (target/relative).resolve()
        if not path.is_relative_to(target.resolve()) or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise ValueError('Adaptive delivery file is missing or changed')
    assets = [prefix+name+'/'+relative for relative in [*meta['files'],'delivery.json']]
    return dict(hls=prefix+name+'/master.m3u8',hls_assets=assets,streaming_profile='hls-360-480-720-1080-v2')
