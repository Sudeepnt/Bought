from pathlib import Path
import json,subprocess,re,difflib,sys
import numpy as np,soundfile as sf
r=Path(__file__).parent;stories=json.loads((r/'stories.json').read_text());sys.path.insert(0,'/Users/sudeepnt/Desktop/Project Codebases/Bought/pipeline/film3d');import score,sfx
from faster_whisper import WhisperModel
model=WhisperModel('base',device='cpu',compute_type='int8',local_files_only=True,cpu_threads=4)
for n,s in enumerate(stories):
 out=r/s['uid'];a=out/'audio';sr=24000
 if (out/'audio-data.json').exists() and (out/'soundtrack.wav').exists():continue
 clips=[sf.read(a/('line-%02d.wav'%j))[0] for j in range(len(s['lines']))];raw=.12+sum(len(c)/sr for c in clips)+.08*(len(clips)-1);fac=59.65/raw;t=.12;track=[np.zeros(round(.12*sr))];cues=[]
 for j,(text,c) in enumerate(zip(s['lines'],clips)):
  dur=len(c)/sr;cues.append(dict(text=text,start=t*fac,end=(t+dur)*fac));track.append(c);t+=dur
  if j<len(clips)-1:track.append(np.zeros(round(.08*sr)));t+=.08
 sf.write(a/'raw.wav',np.concatenate(track),sr);subprocess.run(['ffmpeg','-y','-v','error','-i',str(a/'raw.wav'),'-af',f'atempo={1/fac},apad=whole_dur=60','-t','60',str(a/'voice.wav')],check=True)
 segs,_=model.transcribe(str(a/'voice.wav'),word_timestamps=True,initial_prompt=s['short']+' '+s['source_name']);asr=[dict(word=w.word.strip(),start=float(w.start),end=float(w.end)) for seg in segs for w in seg.words];source=' '.join(s['lines']).split();norm=lambda w:re.sub('[^a-z0-9]','',w.lower());words=[]
 for tag,x,y,c,d in difflib.SequenceMatcher(None,[norm(w) for w in source],[norm(w['word']) for w in asr],autojunk=False).get_opcodes():
  if tag=='equal':words.extend(dict(word=source[i],start=asr[j]['start'],end=asr[j]['end']) for i,j in zip(range(x,y),range(c,d)))
  elif tag in ['replace','delete']:
   start=asr[c]['start'] if c<d else (asr[c-1]['end'] if c else 0);end=asr[d-1]['end'] if c<d else (asr[c]['start'] if c<len(asr) else 59.65);end=max(start+.02*(y-x),end);words.extend(dict(word=source[i],start=start+(end-start)*(i-x)/(y-x),end=start+(end-start)*(i-x+1)/(y-x)) for i in range(x,y))
 agreement=difflib.SequenceMatcher(None,[norm(w) for w in source],[norm(w['word']) for w in asr],autojunk=False).ratio();data=dict(duration=60,cues=cues,words=words,raw_duration=raw,atempo=1/fac,asr_token_agreement=agreement,voice=s['voice'],spoken_words=len(source),words_per_minute=round(len(source)/59.65*60,1));(out/'audio-data.json').write_text(json.dumps(data,indent=2));(out/'asr.json').write_text(json.dumps(asr,indent=2))
 rng=np.random.default_rng(1021+n);bed=score.score(s['music'],60,[dict(start=x,end=min(x+8,60)) for x in [0,8,16,24,32,40,48,56]],rng);fx=np.zeros((2,60*44100))
 for at,kind in [(5.45,'whoosh'),(14.54,'beep'),(21.81,'stamp'),(29.09,'whoosh'),(38.18,'servo'),(47.27,'beep'),(54.54,'whoosh')]:
  x=sfx.clip(kind,{'sec':.35,'db':-31},{},rng);i=int(at*44100);fx[:,i:i+x.shape[1]]+=x
 sfx.mix(a/'voice.wav',cues,60,bed,fx,out/'soundtrack.wav',bed_db=-26,lufs=-16)
 def stamp(t):return f'{int(t//3600):02d}:{int(t//60)%60:02d}:{t%60:06.3f}'.replace('.',',')
 (out/'captions.vtt').write_text('WEBVTT\n\n'+'\n\n'.join(f'{stamp(c["start"]).replace(",",".")} --> {stamp(c["end"]).replace(",",".")}\n{c["text"]}' for c in cues))
 print(n+1,'/',len(stories),'ready:',s['short'],data['words_per_minute'],'wpm; ASR',round(agreement,3),flush=True)
