import numpy as np,soundfile as sf,json,sys,re,subprocess
from pathlib import Path
from faster_whisper import WhisperModel
sys.path.insert(0,'../../experiments/voice-lab/scripts')
from pause_qc import clean
model=WhisperModel('base',device='cpu',compute_type='int8',local_files_only=True,cpu_threads=4)
j=json.load(open("original.json"))
Path("audio").mkdir(exist_ok=True)
for n in sum(json.load(open("groups.json")),[]):
 s=j["stories"][n];c=next(x for x in j['podcast']['chapters'] if x['id']==s['uid'])
 f=Path(f'audio/{n}.wav')
 if f.with_suffix('.json').exists() and f.with_suffix('.json').stat().st_size>50:continue
 subprocess.run(['ffmpeg','-v','error','-y','-ss',str(c['start']),'-t',str(c['end']-c['start']),'-i','podcast.mp3','-ar','24000','-ac','1','temp.wav'],check=True)
 w,sr=sf.read('temp.wav');i=np.flatnonzero(abs(w)>.003);sf.write('trim.wav',w[max(0,i[0]-1200):i[-1]+2400],sr)
 audit=clean('trim.wav',f)
 seg,_=model.transcribe(str(f),language='en',beam_size=3,word_timestamps=True,condition_on_previous_text=False,initial_prompt=s['src'][0]+'. '+s['t']+'.')
 words=[dict(word=x.word.strip(),start=x.start,end=x.end) for z in seg for x in z.words]
 print(n,' '.join(w['word'] for w in words),flush=True)
 f.with_suffix('.json').write_text(json.dumps(dict(words=words,audit=audit)))
