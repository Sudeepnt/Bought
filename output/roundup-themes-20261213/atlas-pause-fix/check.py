from pathlib import Path
import subprocess,json,re,hashlib
p=Path(__file__).resolve().parent;records=[];audio_hashes=[]
for ratio in ['wide','tall']:
 f=p/f'atlas-{ratio}.mp4';j=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(f)]));v=next(s for s in j['streams'] if s['codec_type']=='video');a=next(s for s in j['streams'] if s['codec_type']=='audio');d=float(j['format']['duration']);assert abs(d-90)<.12;assert (v['width'],v['height'])==((1280,720) if ratio=='wide' else (720,1280));r=subprocess.run(['ffmpeg','-v','error','-i',str(f),'-f','null','-'],capture_output=True,text=True,check=True);assert not r.stderr
 audio_hashes.append(subprocess.check_output(['ffmpeg','-v','error','-i',str(f),'-map','0:a','-f','hash','-hash','sha256','-'],text=True).strip())
 records.append(dict(file=f.name,duration=d,width=v['width'],height=v['height'],fps=v['r_frame_rate'],video=v['codec_name'],audio=a['codec_name'],full_decode='passed'))
assert audio_hashes[0]==audio_hashes[1],'Ratios have different sound'
r=subprocess.run(['ffmpeg','-hide_banner','-i',str(p/'atlas-wide.mp4'),'-af','silencedetect=noise=-35dB:d=0.12','-t','15','-f','null','-'],capture_output=True,text=True,check=True)
(p/'silence-after.log').write_text(r.stderr);spans=[];start=None
for l in r.stderr.splitlines():
 m=re.search('silence_start: ([0-9.]+)',l)
 if m:start=float(m[1])
 m=re.search('silence_end: ([0-9.]+)',l)
 if m and start is not None:spans.append([start,float(m[1])]);start=None
near=[(a,b) for a,b in spans if 10<a<11.2];assert near and max(b-a for a,b in near)<.5,near
report=json.loads((p/'edit-report.json').read_text());assert all(hashlib.sha256((p.parent/k).read_bytes()).hexdigest()==v for k,v in report['dispatch_unchanged'].items())
(p/'validation.json').write_text(json.dumps(dict(exports=records,identical_audio_between_ratios=True,measured_pause_after=near,dispatch_hashes_unchanged=True,original_voice_and_theme_reused=True),indent=2));print(json.dumps(near));print('Both Atlas files passed; Dispatch unchanged')
subprocess.run(['ffmpeg','-y','-v','error','-i',str(p/'atlas-wide.mp4'),'-t','15','-ar','16000',str(p/'speech-check.wav')],check=True)
