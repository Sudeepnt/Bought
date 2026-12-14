from pathlib import Path
import json,subprocess,re,difflib
import numpy as np,soundfile as sf
from faster_whisper import WhisperModel
r=Path(__file__).parent;S=json.loads((r/'stories.json').read_text());m=WhisperModel('base',device='cpu',compute_type='int8',local_files_only=True,cpu_threads=4)
for n,s in enumerate(S):
 out=r/s['id'];sr=24000;clips=[sf.read(out/'audio'/f'line-{i:02}.wav')[0] for i in range(len(s['lines']))]
 track=[np.zeros(int(.06*sr))];cues=[];t=.06
 for line,c in zip(s['lines'],clips):
  dur=len(c)/sr;cues.append(dict(text=line,start=t,end=t+dur));track.extend([c,np.zeros(int(.055*sr))]);t+=dur+.055
 sf.write(out/'raw.wav',np.concatenate(track),sr)
 # A small pitch-preserving adjustment only when needed to fit. Never slow a brisk reading to fill silence.
 speed=max(1,t/(s['duration']-.35));assert speed<1.2,(s['id'],speed)
 subprocess.run(['ffmpeg','-y','-v','error','-i',str(out/'raw.wav'),'-af',f'atempo={speed},loudnorm=I=-16:TP=-2:LRA=8,apad=whole_dur={s["duration"]}','-t',str(s['duration']),str(out/'voice.wav')],check=True)
 for c in cues:c['start']/=speed;c['end']/=speed
 segs,_=m.transcribe(str(out/'voice.wav'),word_timestamps=True,initial_prompt=s['title'],language='en',condition_on_previous_text=False,beam_size=5)
 asr=[dict(word=w.word.strip(),start=float(w.start),end=float(w.end)) for seg in segs for w in seg.words];words=' '.join(s['lines']).split();norm=lambda w:re.sub('[^a-z0-9]','',w.lower());aligned=[]
 for tag,a,b,c,d in difflib.SequenceMatcher(None,list(map(norm,words)),[norm(w['word']) for w in asr],autojunk=False).get_opcodes():
  if tag=='equal':aligned.extend(dict(word=words[i],start=asr[j]['start'],end=asr[j]['end']) for i,j in zip(range(a,b),range(c,d)))
  elif tag in ['replace','delete']:
   st=asr[c]['start'] if c<d else (asr[c-1]['end'] if c else 0);en=asr[d-1]['end'] if c<d else (asr[c]['start'] if c<len(asr) else cues[-1]['end']);en=max(st+.01*(b-a),en)
   aligned.extend(dict(word=words[i],start=st+(en-st)*(i-a)/(b-a),end=st+(en-st)*(i-a+1)/(b-a)) for i in range(a,b))
 agreement=difflib.SequenceMatcher(None,list(map(norm,words)),[norm(w['word']) for w in asr],autojunk=False).ratio()
 s.update(words=aligned,cues=cues,voice_tempo=speed,narration_end=cues[-1]['end'],words_per_minute=round(len(words)/cues[-1]['end']*60,1),asr_agreement=agreement)
 # Six original short scores: different note patterns and percussion, no borrowed music.
 sr=48000;dur=s['duration'];N=round(dur*sr);tt=np.arange(N)/sr;rng=np.random.default_rng(609+n);music=np.zeros(N)
 roots=[45,54,40,57,48,52];notes=[[0,12,7,15],[0,7,11,16],[0,3,7,10],[0,7,3,12],[0,4,9,7],[0,7,14,12]][n];step=60/[112,104,118,120,110,108][n]/2
 def add(sig,at,amp):
  i=int(at*sr);ln=min(len(sig),N-i)
  if i>=0 and ln>0:music[i:i+ln]+=sig[:ln]*amp
 for j,at in enumerate(np.arange(0,dur,step)):
  t0=np.arange(int(.42*sr))/sr;f=440*2**((roots[n]+notes[j%len(notes)]-69)/12);tone=(np.sin(2*np.pi*f*t0)+.2*np.sin(2*np.pi*2*f*t0))*np.exp(-t0*13)*np.minimum(1,t0*200)
  add(tone,at,.016 if n!=2 else .012)
  if j%4==0:
   t0=np.arange(int(.16*sr))/sr;add(np.sin(2*np.pi*(46*t0+3*(1-np.exp(-t0*25))))*np.exp(-t0*27),at,.035)
  if j%2:
   t0=np.arange(int(.045*sr))/sr;add(rng.standard_normal(len(t0))*np.exp(-t0*120),at,.002)
 for i,shot in enumerate(s['shots'][1:]):
  if i%2==0:
   t0=np.arange(int(.15*sr))/sr;add(np.sin(2*np.pi*(300*t0+1600*t0*t0))*np.sin(np.pi*t0/.15)**2,shot['start'],.007)
 fade=np.minimum(1,tt/.15)*np.minimum(1,(dur-tt)/.3);music*=fade
 voice,_=sf.read(out/'voice.wav');# resample speech with ffmpeg for exact mix alignment
 subprocess.run(['ffmpeg','-y','-v','error','-i',str(out/'voice.wav'),'-ar',str(sr),str(out/'voice48.wav')],check=True);voice,_=sf.read(out/'voice48.wav');voice=np.pad(voice,(0,max(0,N-len(voice))))[:N]
 # Background is low throughout, with a modest lift after narration.
 gain=np.where(tt<cues[-1]['end'],.65,1.3);mix=voice+music*gain
 sf.write(out/'soundtrack.wav',np.column_stack([mix,mix]),sr,subtype='PCM_16')
 (out/'asr.json').write_text(json.dumps(asr,indent=2));(out/'manifest.json').write_text(json.dumps(s,indent=2));print(s['id'],s['words_per_minute'],'wpm',round(s['narration_end'],2),'voice end; ASR',round(agreement,3),flush=True)
(r/'stories-audio.json').write_text(json.dumps(S,indent=2))
