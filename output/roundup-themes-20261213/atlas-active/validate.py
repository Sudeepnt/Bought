from pathlib import Path
import subprocess,json,hashlib,re
p=Path(__file__).resolve().parent;d=json.loads((p/'timeline.json').read_text());reports=[]
def audio_hash(f):return subprocess.check_output(['ffmpeg','-v','error','-i',str(f),'-map','0:a:0','-f','hash','-hash','sha256','-'],text=True).strip()
ref=audio_hash(p/'narration-corrected.m4a')
for ratio in ['wide','tall']:
 f=p/f'atlas-{ratio}.mp4';j=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(f)]));v=next(s for s in j['streams'] if s['codec_type']=='video');a=next(s for s in j['streams'] if s['codec_type']=='audio');assert abs(float(j['format']['duration'])-d['duration'])<.12;assert (v['width'],v['height'])==((1280,720) if ratio=='wide' else (720,1280));assert v['r_frame_rate']=='24/1';assert audio_hash(f)==ref
 r=subprocess.run(['ffmpeg','-v','error','-i',str(f),'-f','null','-'],text=True,capture_output=True,check=True);assert not r.stderr
 reports.append(dict(file=f.name,duration=float(j['format']['duration']),width=v['width'],height=v['height'],full_decode='passed',audio_matches_corrected_source=True,sha256=hashlib.sha256(f.read_bytes()).hexdigest()));print(f.name,'PASS',flush=True)
for s in d['chunks'][1:]:
 for c in s['headline_cues']:assert s['headline'][c['first']:c['last']]==c['text'] and s['start']<=c['start']<c['end']<=s['end']
old=json.loads((p.parent/'atlas-pause-fix/edit-report.json').read_text());assert all(hashlib.sha256((p.parent/name).read_bytes()).hexdigest()==sha for name,sha in old['dispatch_unchanged'].items())
r=subprocess.run(['ffmpeg','-hide_banner','-i',str(p/'atlas-wide.mp4'),'-af','silencedetect=noise=-35dB:d=0.12','-t','15','-f','null','-'],text=True,capture_output=True,check=True);spans=[];start=None
for line in r.stderr.splitlines():
 m=re.search(r'silence_start: ([\d.]+)',line)
 if m:start=float(m[1])
 m=re.search(r'silence_end: ([\d.]+)',line)
 if m and start is not None:spans.append([start,float(m[1])]);start=None
near=[(a,b) for a,b in spans if 10<a<11.2];assert near and max(b-a for a,b in near)<.5
(p/'validation.json').write_text(json.dumps(dict(exports=reports,narration_regenerated=False,existing_pause_fix_retained=near,headline_cues_checked=True,dispatch_unchanged=True,only_bilateral_link_story='Canada–India trade talks',production_published=False),indent=2))
