"""Verify real exports, shared soundtrack, complete decode and representative frames."""
from pathlib import Path
import json,subprocess,hashlib,re,concurrent.futures
P=Path(__file__).resolve().parent
T=json.loads((P/'timeline.json').read_text());THEMES=json.loads((P/'themes.json').read_text())
def run(args):return subprocess.run(args,capture_output=True,text=True,check=True)
def validate(theme):
 name=theme['slug'];file=P/(name+'.mp4')
 probe=json.loads(run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(file)]).stdout)
 v=next(z for z in probe['streams'] if z['codec_type']=='video');a=next(z for z in probe['streams'] if z['codec_type']=='audio')
 assert (v['width'],v['height'])==(1080,1920),name
 assert v['codec_name']=='h264' and a['codec_name']=='aac',name
 assert v['pix_fmt']=='yuv420p' and v['r_frame_rate']=='24/1',name
 assert abs(float(v['duration'])-T['duration'])<.08,name
 assert abs(float(v['duration'])-float(a['duration']))<.10,name
 run(['ffmpeg','-v','error','-xerror','-i',str(file),'-f','null','-'])
 ahash=run(['ffmpeg','-v','error','-i',str(file),'-map','0:a:0','-c','copy','-f','hash','-hash','sha256','-']).stdout.strip()
 samples=[]
 for label,t in [('intro',1.1),('story',T['chunks'][2]['start']+6),('footage',T['chunks'][-1]['start']+7),('ending',T['duration']-.5)]:
  out=P/'checks'/f'decoded-{name}-{label}.jpg'
  run(['ffmpeg','-v','error','-y','-ss',str(t),'-i',str(file),'-frames:v','1','-q:v','2',str(out)])
  samples.append(dict(time=round(t,3),file=str(out.relative_to(P))))
 # Poster is decoded from the finished video, not just the renderer canvas.
 poster=P/'checks'/f'{name}-poster.jpg'
 run(['ffmpeg','-v','error','-y','-ss',str(T['chunks'][2]['start']+6),'-i',str(file),'-frames:v','1','-q:v','2',str(poster)])
 return dict(number=theme['number'],theme=theme['title'],file=file.name,bytes=file.stat().st_size,sha256=hashlib.sha256(file.read_bytes()).hexdigest(),width=v['width'],height=v['height'],fps=v['r_frame_rate'],video_duration=float(v['duration']),audio_duration=float(a['duration']),frames=int(v['nb_frames']),audio_packet_hash=ahash,complete_decode='passed',decoded_frames=samples)
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
 result=list(pool.map(validate,THEMES))
assert len({z['audio_packet_hash'] for z in result})==1,'Soundtracks differ'
log=run(['ffmpeg','-hide_banner','-nostats','-i',str(P/'soundtrack.m4a'),'-af','astats=metadata=1:reset=0','-f','null','-']).stderr
(P/'research/final-audio-astats.log').write_text(log)
peaks=[float(x) for x in re.findall(r'Peak level dB: ([-\d.]+)',log)]
assert peaks and max(peaks)<-.2,peaks
silence=run(['ffmpeg','-hide_banner','-nostats','-i',str(P/'audio/narration-raw.wav'),'-af','silencedetect=noise=-42dB:d=0.75','-f','null','-']).stderr
assert 'silence_start:' not in silence,'Narration has an unapproved long pause'
(P/'research/final-narration-silence.log').write_text(silence)
validation=dict(status='passed',videos=result,story_count=5,theme_count=10,archive_reports='9–12 December 2026',identical_audio=True,audio_peak_dbfs=max(peaks),long_narration_pauses=0,subjective_human_listening_review=False,public_distribution=False)
(P/'validation.json').write_text(json.dumps(validation,indent=2))
# Self-contained gallery uses decoded posters from the actual encodes.
p=P/'index.html';s=p.read_text()
for theme in THEMES:s=s.replace(f'poster="checks/{theme["slug"]}-story-2.jpg"',f'poster="checks/{theme["slug"]}-poster.jpg"')
p.write_text(s)
print('PASS: ten 1080x1920 / 24 fps exports; complete decode, sync, identical audio, peak',max(peaks),'dBFS; no long narration pauses')
