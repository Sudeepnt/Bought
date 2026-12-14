import subprocess,json,hashlib
from pathlib import Path
p=Path(__file__).resolve().parents[1];expected=json.loads((p/'timeline.json').read_text())['duration'];out=[]
for theme in ['atlas','dispatch']:
 for ratio in ['wide','tall']:
  f=p/f'{theme}-{ratio}.mp4';probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(f)]));v=next(s for s in probe['streams'] if s['codec_type']=='video');a=next(s for s in probe['streams'] if s['codec_type']=='audio');decode=subprocess.run(['ffmpeg','-v','error','-i',str(f),'-f','null','-'],capture_output=True,text=True);want=(1280,720) if ratio=='wide' else (720,1280);d=float(probe['format']['duration']);assert (v['width'],v['height'])==want;assert abs(d-expected)<.12;assert decode.returncode==0 and not decode.stderr;assert v['pix_fmt']=='yuv420p';assert v['r_frame_rate']=='24/1';assert a['codec_name']=='aac'
  out.append(dict(file=f.name,bytes=f.stat().st_size,duration_seconds=d,width=v['width'],height=v['height'],fps=v['r_frame_rate'],video_codec=v['codec_name'],pixel_format=v['pix_fmt'],color_space=v.get('color_space'),audio_codec=a['codec_name'],audio_hz=a['sample_rate'],full_decode='passed',sha256=hashlib.sha256(f.read_bytes()).hexdigest()));print(f.name,'PASS',flush=True)
(p/'validation.json').write_text(json.dumps(dict(exports=out,expected_duration=expected,stories=5,visual_themes=2,ratios=['16:9','9:16'],voice='original reference-conditioned Chatterbox Nano',post_generation_speed_change=False,publication=False,production_integration=False),indent=2))
