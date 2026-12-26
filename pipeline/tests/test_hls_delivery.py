import json,shutil,subprocess
from pathlib import Path
import pytest
from pipeline.hls_delivery import prepare


def test_adaptive_video_builds_four_decodable_renditions_and_reuses_them(tmp_path):
    if not shutil.which('ffmpeg'):pytest.skip('ffmpeg required')
    source=tmp_path/'fixture.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=size=1080x1920:rate=24',
                    '-f','lavfi','-i','sine=frequency=300:sample_rate=48000','-t','4.3','-c:v','libx264',
                    '-preset','ultrafast','-threads','2','-pix_fmt','yuv420p','-g','48','-c:a','aac',str(source)],check=True)
    before=source.read_bytes();result=prepare(source,tmp_path,'issues/2026-12-26/')
    assert result['hls'].endswith('/master.m3u8') and any(p.endswith('delivery.json') for p in result['hls_assets'])
    folder=tmp_path/Path(result['hls']).parent.name
    master=(folder/'master.m3u8').read_text();assert all(f'{w}/index.m3u8' in master for w in [360,480,720,1080])
    stats={p:p.stat().st_mtime_ns for p in folder.rglob('*') if p.is_file()}
    assert prepare(source,tmp_path,'issues/2026-12-26/')==result
    assert all(p.stat().st_mtime_ns==mtime for p,mtime in stats.items()) and source.read_bytes()==before
    path=next((folder/'480').glob('*.ts'));path.write_bytes(b'broken')
    with pytest.raises(ValueError,match='missing or changed'):prepare(source,tmp_path,'issues/2026-12-26/')
