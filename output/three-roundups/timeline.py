import json,sys,re,subprocess,difflib
from pathlib import Path
import numpy as np,soundfile as sf
sys.path.insert(0,'../../experiments/voice-lab/scripts')
from pause_qc import detect
j=json.load(open('original.json'))
titles=['AI and technology','Business and funding','Policy and geopolitics']
subjects=['Samsung glasses','OpenAI calls','Mazda design','Gemini at work','Amazon Bee','Nothing wearables','World Mechanics','Reflection Robotics','Rapidus and Nvidia','Open models','Tencent and Ubisoft','Odoo share sale','Adobe outlook','Broadcom earnings','NextDC talks','Anyscale deal','Exa funding','Giga Energy','Valkai funding','Navi funding','WhatsApp inquiry','App Store appeal','Meta ad data','Stock trading bill','Connected vehicles','AI briefings','Chip access','ASML warning','UK cyber plan','AI and the planet']
countries=['KOR','','JPN','','','GBR','','','JPN','','FRA','BEL','','','AUS','','','','','IND','GBR','','','USA','USA CHN','CHN USA','CHN USA','CHN USA','GBR','USA']
locations=dict(KOR=[128,36,55],JPN=[138,37,60],GBR=[-2,54,45],FRA=[2,46,51],BEL=[4,50,36],AUS=[134,-25,84],IND=[80,22,70],USA=[-98,38,108],CHN=[101,35,90])
groups=json.load(open('groups.json'))
norm=lambda s:re.sub('[^a-z0-9]','',s.lower())
for g,group in enumerate(groups):
 if g<2:continue
 sr=24000;parts=[];chunks=[];cursor=0
 for k,n in enumerate(group):
  s=j['stories'][n];idx=g*10+k; raw=json.load(open(f'audio/{n}.asr'));start=3 if norm(raw[2]['word'])=='next' else 4
  w,_=sf.read(f'audio/{n}.wav')
  # Drop archive chapter numbers at the quietest point between the lead-in and the headline.
  pivot=raw[start]['start'];width=240
  rms=np.abs(w[:len(w)//width*width].reshape(-1,width)).max(axis=1)
  pauses=np.flatnonzero(np.diff(np.r_[False,rms<.007,False])).reshape(-1,2)/100
  cuts=[(a,b) for a,b in pauses if b-a>.115 and abs(b-pivot)<.44]
  assert cuts,(n,pivot,pauses[:6])
  a,b=min(cuts,key=lambda x:abs(x[1]-pivot));cut=round((b-min(.08,(b-a)*.5))*sr)
  w=w[cut:];w[:120]*=np.linspace(0,1,120);w[-120:]*=np.linspace(1,0,120)
  src=(s['t']+'. '+s['dek']+' From '+s['src'][0]+'.').split();asr=raw[start:]
  matcher=difflib.SequenceMatcher(None,[norm(x) for x in src],[norm(x['word']) for x in asr],autojunk=False)
  m=len(w)/sr;words=[]
  for tag,x,y,u,v in matcher.get_opcodes():
   if x==y:continue
   lo=asr[u]['start'] if u<len(asr) else asr[-1]['end']; hi=asr[v-1]['end'] if v>u else lo+.04
   for i in range(x,y):
    left,right=(asr[u+i-x]['start'],asr[u+i-x]['end']) if tag=='equal' else (lo+(hi-lo)*(i-x)/(y-x),lo+(hi-lo)*(i+1-x)/(y-x))
    words.append(dict(word=src[i],start=cursor+max(0,left-cut/sr),end=cursor+min(m,right-cut/sr)))
  print(n,raw[start]['word'],round(matcher.ratio(),2),round(cut/sr,2),flush=True)
  codes=countries[idx].split()
  focus=locations[codes[0]] if len(codes)==1 else [0,26,315] if codes else [8,20,215]
  cues=[];offset=0
  for word in words[:len(s['t'].split())]:
   last=min(len(s['t']),offset+len(word['word']))
   cues.append(dict(first=offset,last=last,start=word['start'],end=word['end']));offset=last+1
  chunks.append(dict(slug=str(n),uid=s['uid'],number=k+1,start=cursor,end=cursor+m,headline=s['t'],publisher=s['src'][0],title=subjects[idx],words=words,headline_cues=cues,focus=focus,country=codes,photo=Path(f'images/{n}.jpg').is_file(),date='10 DEC 2026',dek=s['dek'],source=s['src'][1]))
  parts.extend([w,np.zeros(4320)]);cursor+=m+.18
 f=f'part-{g+1}';sf.write('voice.wav',np.concatenate(parts),sr)
 assert not detect('voice.wav'), detect('voice.wav')
 subprocess.run(['ffmpeg','-v','error','-y','-i','voice.wav','-stream_loop','-1','-i','../roundup-themes-20261213/atlas-hook-v2/audio/music.wav','-filter_complex','[0:a]loudnorm=I=-16:TP=-2:LRA=7,aresample=48000[v];[1:a]volume=0.75[b];[v][b]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.80:level=false:latency=1[a]','-map','[a]','-c:a','aac','-b:a','128k',f+'.m4a'],check=True)
 Path(f+'.json').write_text(json.dumps(dict(title=titles[g],duration=cursor,chunks=chunks),indent=1))
