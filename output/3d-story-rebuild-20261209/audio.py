from pathlib import Path
import json,subprocess,re,difflib,math
import numpy as np,soundfile as sf
from faster_whisper import WhisperModel
r=Path(__file__).parent;S=json.loads((r/'stories.json').read_text());asrmodel=WhisperModel('base',device='cpu',compute_type='int8',cpu_threads=4,local_files_only=True)
for n,s in enumerate(S):
 out=r/s['id'];sr=24000;parts=[np.zeros(round(.08*sr))];t=.08;cues=[]
 for i,line in enumerate(s['lines']):
  a,rate=sf.read(out/f'line-{i}.wav');assert rate==sr;d=len(a)/sr;parts.append(a);cues.append(dict(text=line,start=t,end=t+d));t+=d
  if i<len(s['lines'])-1:gap=.16 if n==0 else .22;parts.append(np.zeros(round(gap*sr)));t+=gap
 count=s['word_count'];raw_wpm=count/(t-.08)*60;tempo=min(1.,s['target_wpm']/raw_wpm);end=t/tempo;duration=math.ceil((end+.35)*24)/24;assert duration<=40,(s['id'],duration)
 sf.write(out/'raw.wav',np.concatenate(parts),sr)
 subprocess.run(['ffmpeg','-y','-v','error','-i',str(out/'raw.wav'),'-af',f'atempo={tempo},loudnorm=I=-16:TP=-2:LRA=8,apad=whole_dur={duration}','-t',str(duration),'-ar','48000',str(out/'voice.wav')],check=True)
 for c in cues:c['start']/=tempo;c['end']/=tempo
 segs,_=asrmodel.transcribe(str(out/'voice.wav'),language='en',word_timestamps=True,condition_on_previous_text=False,initial_prompt='Firefox Mozilla VPN LG Home app')
 asr=[dict(word=w.word.strip(),start=float(w.start),end=float(w.end)) for seg in segs for w in seg.words];source=' '.join(s['lines']).split();norm=lambda w:re.sub('[^a-z0-9]','',w.lower());words=[]
 for tag,a,b,c,d in difflib.SequenceMatcher(None,list(map(norm,source)),[norm(w['word']) for w in asr],autojunk=False).get_opcodes():
  if tag=='equal':words.extend(dict(word=source[i],start=asr[j]['start'],end=asr[j]['end']) for i,j in zip(range(a,b),range(c,d)))
  elif tag in ['replace','delete']:
   st=asr[c]['start'] if c<d else (asr[c-1]['end'] if c else .08);en=asr[d-1]['end'] if c<d else (asr[c]['start'] if c<len(asr) else end);en=max(st+.01*(b-a),en);words.extend(dict(word=source[i],start=st+(en-st)*(i-a)/(b-a),end=st+(en-st)*(i-a+1)/(b-a)) for i in range(a,b))
 headlines=[['A VPN switch. Then another app.','Two connections','Firefox on iPhone','Browsing through a proxy','5 GB each month','Other apps: their own routes','Only Firefox uses this connection','A device-wide VPN is different'],['Home again. Lens down.','Someone comes home','The lens turns away','You can control the view','Feature announced in October','Looking down, away from the room']][n]
 shots=[]
 for i,k in enumerate(s['scenes']):shots.append(dict(start=0 if i==0 else cues[i]['start'],end=cues[i+1]['start'] if i+1<len(cues) else duration,kind=k,asset=None,headline=headlines[i],sub='Illustrative 3D • schematic interfaces' if n==0 else 'Illustrative product model • reported feature'))
 s.update(duration=duration,cues=cues,words=words,shots=shots,narration_end=end,words_per_minute=round(count/(end-.08)*60,1),voice_tempo=tempo,asr_agreement=difflib.SequenceMatcher(None,list(map(norm,source)),[norm(w['word']) for w in asr],autojunk=False).ratio(),only_3d=True)
 voice,_=sf.read(out/'voice.wav');N=len(voice);sr=48000;tt=np.arange(N)/sr;music=np.zeros(N);root=45 if n==0 else 50
 # A quiet original score; narration remains the lead.
 for j,at in enumerate(np.arange(0,duration,.64 if n==0 else .72)):
  x=np.arange(int(.45*sr))/sr;note=[0,7,12,3,7,10][j%6];freq=440*2**((root+note-69)/12);sig=(np.sin(2*np.pi*freq*x)+.12*np.sin(2*np.pi*2*freq*x))*np.exp(-x*10)*np.minimum(1,x*250)*.009;i=int(at*sr);ln=min(len(sig),N-i);music[i:i+ln]+=sig[:ln]
 music*=np.minimum(1,tt/.3)*np.minimum(1,(duration-tt)/.3)
 mix=voice+music;sf.write(out/'soundtrack.wav',np.column_stack([mix,mix]),sr,subtype='PCM_16');(out/'manifest.json').write_text(json.dumps(s,indent=2));(out/'asr.json').write_text(json.dumps(asr,indent=2));print(s['id'],round(duration,2),'sec',s['words_per_minute'],'wpm',round(s['asr_agreement'],3),flush=True)
(r/'stories-audio.json').write_text(json.dumps(S,indent=2))
