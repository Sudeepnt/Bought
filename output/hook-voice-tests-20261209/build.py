from pathlib import Path
import json,subprocess,difflib,re,math,hashlib
import numpy as np,soundfile as sf
from faster_whisper import WhisperModel
r=Path(__file__).parent;S=json.loads((r/'stories.json').read_text());m=WhisperModel('base',device='cpu',compute_type='int8',cpu_threads=4,local_files_only=True)
def stamp(t):
 h=int(t//3600);mi=int(t//60)%60;sec=t%60;return f'{h}:{mi:02}:{sec:05.2f}'
for s in S:
 out=r/s['id'];sr=24000;t=.08;parts=[np.zeros(round(sr*t))];gap=.18 if s['voice'].startswith('am') else .27;cues=[]
 for i,line in enumerate(s['lines']):
  a,rate=sf.read(out/f'line-{i}.wav');assert rate==sr;d=len(a)/sr;parts.append(a);cues.append(dict(text=line,start=t,end=t+d));t+=d
  if i<len(s['lines'])-1:parts.append(np.zeros(round(sr*gap)));t+=gap
 end=t;dur=math.ceil((end+.28)*24)/24;parts.append(np.zeros(max(0,round((dur-end)*sr))));sf.write(out/'natural.wav',np.concatenate(parts),sr)
 spoken_count=len(' '.join(s['lines']).replace('-', ' ').split())
 target_wpm=145 if s['voice'].startswith('am') else 128
 tempo=target_wpm*(end-.08)/(spoken_count*60)
 assert .6<tempo<1.2,tempo
 end/=tempo;dur=math.ceil((dur/tempo)*24)/24
 for cue in cues:cue['start']/=tempo;cue['end']/=tempo
 s['tempo_adjustment']=tempo
 subprocess.run(['ffmpeg','-y','-v','error','-i',str(out/'natural.wav'),'-af',f'atempo={tempo},loudnorm=I=-16:TP=-2:LRA=8,apad=whole_dur={dur}','-t',str(dur),'-ar','48000',str(out/'voice.wav')],check=True)
 segs,_=m.transcribe(str(out/'voice.wav'),language='en',condition_on_previous_text=False,word_timestamps=True,initial_prompt='WhatsApp Scam Alert')
 asr=[dict(word=w.word.strip(),start=float(w.start),end=float(w.end)) for seg in segs for w in seg.words];source=' '.join(s['lines']).split();norm=lambda w:re.sub('[^a-z0-9]','',w.lower());aligned=[]
 for tag,a,b,c,d in difflib.SequenceMatcher(None,list(map(norm,source)),[norm(x['word']) for x in asr],autojunk=False).get_opcodes():
  if tag=='equal':aligned.extend(dict(word=source[i],start=asr[j]['start'],end=asr[j]['end']) for i,j in zip(range(a,b),range(c,d)))
  elif tag in ['replace','delete']:
   st=asr[c]['start'] if c<d else (asr[c-1]['end'] if c else .08);en=asr[d-1]['end'] if c<d else (asr[c]['start'] if c<len(asr) else end);en=max(st+.01*(b-a),en)
   aligned.extend(dict(word=source[i],start=st+(en-st)*(i-a)/(b-a),end=st+(en-st)*(i-a+1)/(b-a)) for i in range(a,b))
 s.update(duration=dur,narration_end=end,words_per_minute=round(spoken_count/(end-.08)*60,1),cues=cues,words=aligned,asr_agreement=difflib.SequenceMatcher(None,list(map(norm,source)),[norm(x['word']) for x in asr],autojunk=False).ratio(),no_3d=True,no_animation=True,no_music=True,no_outro=True)
 (out/'manifest.json').write_text(json.dumps(s,indent=2));(out/'asr.json').write_text(json.dumps(asr,indent=2))
 vf='scale=1920:1080:in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p'
 subprocess.run(['ffmpeg','-y','-v','error','-loop','1','-framerate','24','-i',str(r/'assets/background.png'),'-i',str(out/'voice.wav'),'-vf',vf,'-c:v','libx264','-preset','fast','-tune','stillimage','-crf','19','-pix_fmt','yuv420p','-color_range','tv','-colorspace','bt709','-c:a','aac','-b:a','192k','-t',str(dur),'-movflags','+faststart',str(r/(s['id']+'.mp4'))],check=True)
 subprocess.run(['ffmpeg','-y','-v','error','-ss','2','-i',str(r/(s['id']+'.mp4')),'-frames:v','1',str(out/'preview.jpg')],check=True)
 print(s['id'],round(dur,2),'seconds;',s['words_per_minute'],'wpm; no duration compression',flush=True)
(r/'delivery-manifest.json').write_text(json.dumps(S,indent=2))
