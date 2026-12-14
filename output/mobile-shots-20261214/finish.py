from pathlib import Path
import json,time,subprocess,sys,hashlib,re
P=Path(__file__).resolve().parent
ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
for n in range(1,4):
 while not (P/f'part-{n}.json').exists():time.sleep(5)
 subprocess.run(['node',str(P/'render.cjs'),str(n)],check=True)
 print('Rendered',n,flush=True)
from pipeline.roundups import build
page=build(P/'original-tagged.json',[P/f'part-{n}.json' for n in range(1,4)],P/'public')
checks=[]
for n in range(1,4):
 file=P/f'part-{n}.mp4'
 meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(file)]))
 subprocess.run(['ffmpeg','-v','error','-i',str(file),'-f','null','-'],check=True)
 tl=json.loads((P/f'part-{n}.json').read_text())
 for k in [1,5,10]:
  c=tl['chunks'][k];subprocess.run(['ffmpeg','-v','error','-y','-ss',str(c['start']+1),'-i',str(file),'-frames:v','1',str(P/'checks'/f'part-{n}-story-{k}.jpg')],check=True)
 audio=subprocess.run(['ffmpeg','-hide_banner','-i',str(file),'-af','volumedetect','-f','null','-'],capture_output=True,text=True)
 peaks=re.findall(r'max_volume: ([\-0-9.]+) dB',audio.stderr)
 assert peaks and float(peaks[-1])<-.1
 streams={s['codec_type']:s for s in meta['streams']};v,a=streams['video'],streams['audio']
 assert (v['width'],v['height'])==(1080,1920)
 assert abs(float(v['duration'])-float(a['duration']))<.1
 checks.append(dict(file=file.name,duration=float(v['duration']),dimensions=[v['width'],v['height']],full_decode=True,peak_dbfs=float(peaks[-1]),sha256=hashlib.sha256(file.read_bytes()).hexdigest()))
(P/'validation.json').write_text(json.dumps(dict(status='passed',videos=checks,articles=50,covered=30,additional=20,review_only=True,voice='Selected reference-conditioned Chatterbox Nano'),indent=2))
print('READY',flush=True)
