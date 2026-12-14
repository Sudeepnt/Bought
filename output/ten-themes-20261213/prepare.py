"""Assemble comparable archive previews from preserved narration and source evidence."""
from pathlib import Path
import json,sys,shutil,subprocess,re,difflib,hashlib
import numpy as np,soundfile as sf
P=Path(__file__).resolve().parent;ROOT=P.parents[1];OLD=P.parent/'roundup-themes-20261213';V2=OLD/'atlas-hook-v2'
sys.path.insert(0,str(ROOT/'experiments/voice-lab/scripts'))
from pause_qc import clean,detect
from faster_whisper import WhisperModel
model=None
norm=lambda w:re.sub('[^a-z0-9]','',w.lower())
old=json.loads((OLD/'timeline.json').read_text());v2=json.loads((V2/'timeline.json').read_text())
source={c['slug']:c for c in v2['chunks'][1:]};source['trade']=old['chunks'][1]
hook="Here's what happened in the last 24 hours in tech and geopolitics."
items=[dict(slug='intro',text=hook)]+[source[s] for s in ['trade','furiosa','openai','ev','nvidia']]
beats={
 'trade':dict(category='GEOPOLITICS',short='A trade reset',fact='95%',label="of bilateral trade · Carney's estimate",steps=['Talks concluded','Lower tariffs proposed','Terms still matter'],meaning='A diplomatic reset, with trade terms still to implement.'),
 'furiosa':dict(category='AI & TECHNOLOGY',short="AI’s electricity bill",fact='Energy efficiency',label='Furiosa’s pitch · results depend on the test',steps=['Running costs','Samsung + LG customers','Small production scale'],meaning='Another AI-chip option; the benchmarks need context.'),
 'openai':dict(category='AI & TECHNOLOGY',short='Before the gadget',fact='Shanghai',label='A supply-chain unit for consumer electronics',steps=['A mainland China unit','Sourcing specialised parts','No device launch announced'],meaning='OpenAI is building a hardware supply chain.'),
 'ev':dict(category='TECHNOLOGY',short='Electric edges ahead',fact='41% / 40%',label='BEV / petrol, diesel & conventional hybrid',steps=['Twelve-month comparison','Electric takes a narrow lead','Plug-in hybrids separate'],meaning='Battery-electric leads this comparison over a full year.'),
 'nvidia':dict(category='TECHNOLOGY',short='A quicker camera turn',fact='Up to 74%',label='Lower PC latency · NVIDIA’s own tests',steps=['Latest mouse movement','Updated before display','Camera turns, not clicks'],meaning='Frame Warp helps camera-turn delay, not click delay.')}
audit=[];asr_audit=[];out=[];track=[np.zeros(2400)];cursor=.1;sr=24000
for item in items:
 slug=item['slug'];raw=P/'audio'/f'{slug}-raw.wav';cleaned=P/'audio'/f'{slug}.wav'
 if slug=='intro':
  w,rate=sf.read(raw);assert rate==sr;a=np.flatnonzero(abs(w)>.0025);w=w[max(0,a[0]-1440):min(len(w),a[-1]+2400)];trim=P/'audio/intro-trim.wav';sf.write(trim,w,sr);audit.append(clean(trim,cleaned))
 elif slug=='trade':
  shutil.copy2(OLD/'audio/trade-trim.wav',raw);audit.append(clean(raw,cleaned))
 else:
  shutil.copy2(V2/'audio'/f'{slug}-paced.wav',cleaned)
  assert not detect(cleaned),slug
  audit.append(dict(slug=slug,reused=str(V2/'research/pause-audit.json'),remaining_unapproved=[]))
 w,rate=sf.read(cleaned);assert rate==sr
 if slug in ['intro','trade']:
  if model is None:model=WhisperModel('base',device='cpu',compute_type='int8',local_files_only=True,cpu_threads=4)
  segments,_=model.transcribe(str(cleaned),word_timestamps=True,language='en',beam_size=5,condition_on_previous_text=False,initial_prompt='Tech. Geopolitics. Mark Carney. Canada. India.')
  asr=[dict(word=w.word.strip(),start=w.start,end=w.end) for seg in segments for w in seg.words]
  src=item['text'].split();matcher=difflib.SequenceMatcher(None,[norm(w) for w in src],[norm(w['word']) for w in asr],autojunk=False);words=[]
  for tag,x,y,j,k in matcher.get_opcodes():
   if tag=='equal':words.extend(dict(word=src[i],start=cursor+asr[z]['start'],end=cursor+min(len(w)/sr,asr[z]['end'])) for i,z in zip(range(x,y),range(j,k)))
   elif tag in ['replace','delete']:
    lo=asr[j]['start'] if j<k else asr[j-1]['end'] if j else 0;hi=asr[k-1]['end'] if j<k else asr[j]['start'] if j<len(asr) else len(w)/sr;hi=max(lo+.02*(y-x),hi)
    words.extend(dict(word=src[i],start=cursor+lo+(hi-lo)*(i-x)/(y-x),end=cursor+min(len(w)/sr,lo+(hi-lo)*(i-x+1)/(y-x))) for i in range(x,y))
  asr_audit.append(dict(slug=slug,agreement=matcher.ratio(),asr=asr,script=item['text']))
  assert matcher.ratio()>.82,(slug,matcher.ratio())
 else:
  words=[dict(word=z['word'],start=cursor+z['start']-item['start'],end=cursor+min(len(w)/sr,z['end']-item['start'])) for z in item['words']]
 c={**item,**beats.get(slug,{}), 'start':cursor,'end':cursor+len(w)/sr,'words':words}
 # Remove stale geographic animation cues; this renderer has no map.
 for key in ['focus','prevFocus','map_pulses','headline_cues','places','connections']:c.pop(key,None)
 out.append(c);track.extend([w,np.zeros(4320)]);cursor+=len(w)/sr+.18
voice=np.concatenate(track);sf.write(P/'audio/narration-raw.wav',voice,sr);assert not detect(P/'audio/narration-raw.wav')
subprocess.run(['ffmpeg','-y','-v','error','-i',str(P/'audio/narration-raw.wav'),'-af','loudnorm=I=-16:TP=-2:LRA=7','-ar',str(sr),str(P/'audio/narration.wav')],check=True)
t=np.arange(len(voice))/sr;music=np.zeros_like(t)
for hz in [73.416,110,146.832,164.814,220]:music+=.0012*np.sin(2*np.pi*hz*t+np.sin(t*.18)*.22)*(.6+.4*np.sin(t*.11+hz)**2)
for at in np.arange(0,cursor,60/104):
 i=int(at*sr);n=min(int(.18*sr),len(t)-i);z=np.arange(n)/sr;music[i:i+n]+=.007*np.sin(2*np.pi*(65*z-65*z*z))*np.exp(-z*27)
for c in out[1:]:
 i=int((c['start']-.08)*sr);n=min(int(.18*sr),len(t)-i);z=np.arange(n)/sr;music[i:i+n]+=.005*np.sin(2*np.pi*440*z)*np.exp(-z*24)
music*=np.minimum(1,t/.5)*np.minimum(1,(cursor-t)/.5);sf.write(P/'audio/music.wav',music,sr)
subprocess.run(['ffmpeg','-y','-v','error','-i',str(P/'audio/narration.wav'),'-i',str(P/'audio/music.wav'),'-filter_complex','[0:a]asplit=2[v][sc];[1:a][sc]sidechaincompress=threshold=0.025:ratio=5:attack=15:release=200[b];[v][b]amix=inputs=2:normalize=0,alimiter=limit=0.85:level=false:latency=1[a]','-map','[a]','-ar','48000','-c:a','aac','-b:a','160k',str(P/'soundtrack.m4a')],check=True)
(P/'timeline.json').write_text(json.dumps(dict(duration=len(voice)/sr,archive_label='ARCHIVE REPORTS · 9–12 DEC 2026',chunks=out),indent=2))
(P/'script.txt').write_text('\n\n'.join(c['text'] for c in out)+'\n')
(P/'research/pause-audit.json').write_text(json.dumps(audit,indent=2));(P/'research/asr-audit.json').write_text(json.dumps(asr_audit,indent=2))
# A portable asset inventory; maps are intentionally absent.
original=json.loads((P/'research/original-asset-manifest.json').read_text());look={x['file']:x.get('source') for x in original}
manifest=[]
for f in sorted((P/'assets').rglob('*')):
 if f.is_file():
  rel=str(f.relative_to(P));manifest.append(dict(file=rel,bytes=f.stat().st_size,sha256=hashlib.sha256(f.read_bytes()).hexdigest(),source=look.get(rel,'Derived from credited NVIDIA demo' if '/footage/' in rel else 'Self-hosted SIL OFL fonts')))
(P/'asset-manifest.json').write_text(json.dumps(manifest,indent=2))
# Exact captions shared across all themes.
def stamp(x):
 ms=round(x*1000);return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02}.{ms%1000:03}'
vtt=['WEBVTT','']
for c in out:
 for i in range(0,len(c['words']),5):
  group=c['words'][i:i+5];vtt.extend([stamp(group[0]['start'])+' --> '+stamp(group[-1]['end']),' '.join(z['word'] for z in group),''])
(P/'captions.vtt').write_text('\n'.join(vtt))
print('Prepared',len(out)-1,'stories;',round(len(voice)/sr,2),'seconds')
