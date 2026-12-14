from pathlib import Path
import json,re,difflib,subprocess,sys
import numpy as np,soundfile as sf
from faster_whisper import WhisperModel
p=Path(__file__).resolve().parents[1];brief=json.loads((p/'brief.json').read_text());model=WhisperModel('base',device='cpu',compute_type='int8',local_files_only=True,cpu_threads=4)
sys.path.insert(0,str(p.parents[2]/'experiments/voice-lab/scripts'))
from pause_qc import clean as clean_pauses
pause_audits=[]
chunks=[dict(slug='intro',text=brief['intro'])]+brief['stories'];out=[];track=[];cursor=.10;sr=24000;track.append(np.zeros(round(cursor*sr)));audit=[]
norm=lambda w:re.sub(r'[^a-z0-9]','',w.lower())
for c in chunks:
 wave,rate=sf.read(p/'audio'/(c['slug']+'.wav'));assert rate==sr
 active=np.flatnonzero(np.abs(wave)>.0025);a=max(0,active[0]-round(.06*sr));b=min(len(wave),active[-1]+round(.1*sr));wave=wave[a:b];f=p/'audio'/(c['slug']+'-trim.wav');sf.write(f,wave,sr)
 cleaned=p/'audio'/(c['slug']+'-paced.wav');pause_audits.append(clean_pauses(f,cleaned,intentional=c.get('intentional_pauses',[])));f=cleaned;wave,rate=sf.read(f)
 segs,_=model.transcribe(str(f),word_timestamps=True,initial_prompt={'intro':'AI. Technology.','furiosa':'Furiosa. Seoul. SRF. Samsung. LG. Nvidia.','openai':'OpenAI. Shanghai. Consumer electronics.','ev':'Ember. China. Battery electric. Plug-in hybrids.','nvidia':'Nvidia. Reflex Two. The Finals. Frame Warp.'}[c['slug']],language='en',beam_size=5,condition_on_previous_text=False,vad_filter=True);asr=[dict(word=w.word.strip(),start=w.start,end=w.end) for s in segs for w in s.words]
 src=c['text'].split();words=[];matcher=difflib.SequenceMatcher(None,[norm(w) for w in src],[norm(w['word']) for w in asr],autojunk=False)
 for tag,x,y,j,k in matcher.get_opcodes():
  if tag=='equal':words.extend(dict(word=src[i],start=cursor+asr[z]['start'],end=cursor+asr[z]['end']) for i,z in zip(range(x,y),range(j,k)))
  elif tag in ['replace','delete']:
   start=asr[j]['start'] if j<k else (asr[j-1]['end'] if j else 0);end=asr[k-1]['end'] if j<k else (asr[j]['start'] if j<len(asr) else len(wave)/sr);end=max(start+.02*(y-x),end)
   words.extend(dict(word=src[i],start=cursor+start+(end-start)*(i-x)/(y-x),end=cursor+start+(end-start)*(i-x+1)/(y-x)) for i in range(x,y))
 (p/'research'/f"{c['slug']}-alignment-audit.json").write_text(json.dumps(dict(agreement=matcher.ratio(),script=c['text'],asr=asr),indent=2))
 if matcher.ratio()<.82:raise RuntimeError(f"Transcript mismatch in {c['slug']}: {matcher.ratio():.3f}; regenerate before rendering")
 duration=len(wave)/sr;item=dict(c,start=cursor,end=cursor+duration,words=words);out.append(item);track.extend([wave,np.zeros(round(.18*sr))]);cursor+=duration+.18
 audit.append(dict(slug=c['slug'],agreement=matcher.ratio(),asr=' '.join(w['word'] for w in asr),script=c['text'],duration=duration));print(c['slug'],round(duration,2),round(matcher.ratio(),3),flush=True)
track.append(np.zeros(round(.0*sr)));voice=np.concatenate(track).astype(np.float32);duration=len(voice)/sr;sf.write(p/'audio'/'narration-raw.wav',voice,sr)
subprocess.run(['ffmpeg','-y','-v','error','-i',str(p/'audio'/'narration-raw.wav'),'-af','loudnorm=I=-16:TP=-1.5:LRA=7','-ar','24000',str(p/'audio'/'narration.wav')],check=True)
# Original minimal score. Quiet rounded pulses, a warm sustained chord, soft editorial ticks.
t=np.arange(len(voice))/sr;music=np.zeros_like(t)
for hz in [73.416,110,146.832,164.814,220]:music+=.00135*np.sin(2*np.pi*hz*t+np.sin(t*.18)*.22)*( .6+.4*np.sin(t*.11+hz)**2)
beat=60/104
for at in np.arange(0,duration,beat):
 i=int(at*sr);n=min(int(.18*sr),len(t)-i);z=np.arange(n)/sr;music[i:i+n]+=.009*np.sin(2*np.pi*(65*z-65*z*z))*np.exp(-z*27)
for c in out[1:]:
 i=int((c['start']-.1)*sr);n=min(int(.24*sr),len(t)-i);z=np.arange(n)/sr;music[i:i+n]+=.008*(np.sin(2*np.pi*440*z)+.4*np.sin(2*np.pi*660*z))*np.exp(-z*23)
fade=np.minimum(1,t/1.2)*np.minimum(1,(duration-t)/1.4);music*=fade
sf.write(p/'audio'/'music.wav',music.astype(np.float32),sr)
subprocess.run(['ffmpeg','-y','-v','error','-i',str(p/'audio'/'narration.wav'),'-i',str(p/'audio'/'music.wav'),'-filter_complex','[0:a]asplit=2[v][sc];[1:a][sc]sidechaincompress=threshold=0.025:ratio=5:attack=15:release=200[b];[v][b]amix=inputs=2:normalize=0,alimiter=limit=0.89:level=false,volume=-0.5dB[a]','-map','[a]','-ar','48000',str(p/'audio'/'soundtrack.wav')],check=True)
(p/'timeline.json').write_text(json.dumps(dict(duration=duration,chunks=out),indent=2));(p/'research'/'asr-audit.json').write_text(json.dumps(audit,indent=2))
(p/'research'/'pause-audit.json').write_text(json.dumps(pause_audits,indent=2))
print('DURATION',duration,flush=True)
