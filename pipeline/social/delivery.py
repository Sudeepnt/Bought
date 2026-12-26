"""Small same-content files for community upload limits; preserve the originals."""
import hashlib
from pathlib import Path
import subprocess


def prepare(issue, public):
    public=Path(public).resolve()
    for video in issue.get('videos',[]):
        if not video.get('hls'):continue
        folder=(public/Path(video['hls']).parent).resolve()
        if not folder.is_relative_to(public):raise ValueError('Unsafe social source path')
        source=folder/'360/index.m3u8'
        if not source.is_file():continue
        name='community-360-'+hashlib.sha256(source.read_bytes()).hexdigest()[:12]+'.mp4'
        target=folder/name
        if not target.exists():
            temp=folder/(name+'.tmp.mp4')
            subprocess.run(['ffmpeg','-v','error','-xerror','-nostdin','-y','-i',str(source),'-map','0:v:0','-map','0:a:0',
                            '-c','copy','-movflags','+faststart',str(temp)],check=True,timeout=180)
            if temp.stat().st_size>9_000_000:
                temp.unlink();continue
            temp.replace(target)
        if target.stat().st_size>9_000_000:continue
        video['social_video']=str(target.relative_to(public))
    return issue
