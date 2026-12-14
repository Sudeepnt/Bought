from pathlib import Path
import json,subprocess,time,sys,shutil,difflib,re
import numpy as np,soundfile as sf
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P.parents[1]/'experiments/voice-lab/scripts'))
from pause_qc import detect
page=json.loads((P/'original.json').read_text())
jobs={j['slug']:j for j in json.loads((P/'jobs.json').read_text())}
groups=json.loads((P/'groups.json').read_text())
geo={44:['USA','CHN'],4:['USA','CHN'],45:['GBR'],35:[],42:[],49:['USA','CHN'],36:['USA'],11:['USA'],30:['USA'],27:['GBR'],7:['USA'],31:['AUS'],24:['JPN']}
labels={35:'European Union',42:'European Union',2:'Cybersecurity',0:'Automotive economy',8:'AI sector',19:'Digital economy',13:'AI sector',15:'Automotive economy',26:'Digital economy',12:'Consumer technology',9:'AI sector'}
locations={'USA':[-98,38],'CHN':[104,35],'GBR':[-2,54],'AUS':[134,-25],'JPN':[138,37]}
names={'USA':'United States','CHN':'China','GBR':'United Kingdom','AUS':'Australia','JPN':'Japan'}
norm=lambda w:re.sub('[^a-z0-9]','',w.lower())
for number,group in enumerate(groups,1):
 chunks=[];track=[np.zeros(2400)];cursor=.1
 for slug in ['intro']+list(map(str,group['ids'])):
  file=P/'audio'/f'{slug}.json'
  while not file.exists():time.sleep(3)
  result=json.loads(file.read_text());audio,rate=sf.read(P/'audio'/f'{slug}.wav');assert rate==24000
  assert not detect(P/'audio'/f'{slug}.wav')
  assert result['agreement']>.60,(slug,result['agreement'])
  text=jobs[slug]['text'];src=text.split();asr=result['words'];words=[]
  match=difflib.SequenceMatcher(None,[norm(w) for w in src],[norm(w['word']) for w in asr],autojunk=False)
  for tag,a,b,c,d in match.get_opcodes():
   if a==b:continue
   low=asr[c]['start'] if c<len(asr) else asr[-1]['end']
   high=asr[d-1]['end'] if d>c else low+.04
   for i in range(a,b):
    start,end=(asr[c+i-a]['start'],asr[c+i-a]['end']) if tag=='equal' else (low+(high-low)*(i-a)/(b-a),low+(high-low)*(i+1-a)/(b-a))
    words.append(dict(word=src[i],start=cursor+start,end=cursor+min(len(audio)/rate,end)))
  chunk=dict(slug=slug,start=cursor,end=cursor+len(audio)/rate,words=words,text=text)
  if slug!='intro':
   idx=int(slug);s=page['stories'][idx];codes=geo.get(idx,[])
   chunk.update(uid=s['uid'],headline=s['t'],publisher=s['src'][0],source=s['src'][1],dek=s['dek'],country=codes,focus=locations[codes[0]] if codes else [15,20],label=' · '.join(names[c] for c in codes) if codes else labels.get(idx,'Business economy'),photo=(P.parent/'three-roundups/images'/f'{idx}.jpg').exists())
   page['stories'][idx]['geography']=[dict(kind='country',label=names[c]) for c in codes] or [dict(kind='economy',label=chunk['label'])]
  chunks.append(chunk);track.extend([audio,np.zeros(4800)]);cursor+=len(audio)/rate+.2
 voice=np.concatenate(track);sf.write(P/f'part-{number}-voice.wav',voice,24000)
 if not (P/f'part-{number}.m4a').exists():
  subprocess.run(['ffmpeg','-v','error','-y','-i',str(P/f'part-{number}-voice.wav'),'-stream_loop','-1','-i',str(P.parent/'ten-themes-20261213/audio/music.wav'),'-filter_complex','[0:a]loudnorm=I=-16:TP=-2:LRA=7,aresample=48000[v];[1:a]volume=0.5[b];[v][b]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.85:level=false:latency=1[a]','-map','[a]','-c:a','aac','-b:a','160k',str(P/f'part-{number}.m4a')],check=True)
 (P/f'part-{number}.json').write_text(json.dumps(dict(title=group['title'],duration=len(voice)/24000,chunks=chunks),indent=2))
 print('Assembled',number,len(voice)/24000,flush=True)
page['review_only']=True
page['preview_note']='Format preview using the preserved 10 December 2026 archive'
page['video_ranking']=json.loads((P/'ranking.json').read_text())
(P/'original-tagged.json').write_text(json.dumps(page,indent=1))
