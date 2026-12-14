from pathlib import Path
import json,re,math,hashlib
from PIL import Image
r=Path(__file__).parent;repo=Path('/Users/sudeepnt/Desktop/Project Codebases/Bought');S=json.loads((r/'stories.json').read_text());W=json.loads((r/'assets/world.json').read_text())
paths=[]
for f in W['features']:
 if f['properties']['ADM0_A3']=='ATA':continue
 polys=f['geometry']['coordinates'] if f['geometry']['type']=='MultiPolygon' else [f['geometry']['coordinates']];d=' '.join('M'+'L'.join(f'{x:.4f},{-y:.4f}' for x,y,*_ in ring)+'Z' for p in polys for ring in p);paths.append('<path data-country="'+f['properties']['ADM0_A3']+'" d="'+d+'"/>')
svg='<svg class="world-map" viewBox="-182 -90 364 180">'+''.join(paths)+'</svg>';sg=next(f for f in W['features'] if f['properties']['ADM0_A3']=='SGP');polys=sg['geometry']['coordinates'] if sg['geometry']['type']=='MultiPolygon' else [sg['geometry']['coordinates']];path=' '.join('M'+'L'.join(f'{x:.4f},{-y:.4f}' for x,y,*_ in ring)+'Z' for p in polys for ring in p);inset='<div class="inset"><b>Singapore · border detail</b><svg viewBox="103.58 -1.49 .55 .33"><path d="'+path+'"/></svg></div>'
COUNTRIES=[('united states','USA','United States'),('australias','AUS','Australia'),('australian','AUS','Australia'),('australia','AUS','Australia'),('taiwan','TWN','Taiwan'),('taiwans','TWN','Taiwan'),('united kingdoms','GBR','United Kingdom'),('united kingdom','GBR','United Kingdom'),('britain','GBR','United Kingdom'),('belgian','BEL','Belgium'),('belgium','BEL','Belgium'),('india','IND','India'),('china','CHN','China'),('singapore','SGP','Singapore')]
def norm(w):return re.sub('[^a-z0-9]','',w.lower())
def find(words,phrase):
 n=[norm(w['word']) for w in words];q=[norm(w) for w in phrase.split()];return [i for i in range(len(n)-len(q)+1) if n[i:i+len(q)]==q]
manifest=[]
for idx,s in enumerate(S):
 out=r/s['uid'];audio=json.loads((out/'audio-data.json').read_text());words=audio['words'];cuts=[]
 for i in range(30):
  start=i*2;end=(i+1)*2;cue=next((j for j,c in enumerate(audio['cues']) if c['start']<=(start+end)/2<c['end']),i//4)
  # A source image is shown in one continuous run. Rivian has three separate
  # current official photographs, each used once; no old image is looped.
  photos=([3,4,5,13,14,15,23,24,25] if s['uid']=='0375c3d017bc3142' else [13,14,15,16])
  kind='photo' if i in photos else s['worlds'][(cue+i)%len(s['worlds'])]
  asset=(s.get('photo_assets') or [s['uid']])[(0 if i<10 else 1 if i<20 else 2) if s['uid']=='0375c3d017bc3142' else 0] if kind=='photo' else None
  cuts.append(dict(start=start,end=end,kind=kind,setup=i%3,asset=asset))
 events=[]
 for phrase,code,name in COUNTRIES:
  for i in find(words,phrase):
   if phrase=='china' and i>0 and norm(words[i-1]['word'])=='south' and i+1<len(words) and norm(words[i+1]['word'])=='morning':continue
   event=dict(start=words[i]['start'],end=words[i+len(phrase.split())-1]['end'],code=code,name=name);events.append(event)
   for cut in cuts:
    if cut['start']<=event['start']<cut['end'] or event['start']<cut['start']<event['end']:cut['kind']='map'
 for phrase,value,label in s.get('facts',[]):
  matches=find(words,phrase)
  if matches:
   t=words[matches[0]]['start'];c=next(c for c in cuts if c['start']<=t<c['end'])
   if c['kind']=='photo':c=next((x for x in cuts if x['start']>=c['end'] and x['kind'] not in ['map','photo']),c)
   if c['kind']!='map':c['kind']='fact';c['fact']=dict(value=value,label=label)
 events.sort(key=lambda e:e['start']);picture=Image.open(r/'assets'/(s['uid']+'.jpg'));assert picture.width>200
 caption,credit=s['source_caption'],s['image_credit'];ratio=s['format'];w,h=(1920,1080) if ratio=='16x9' else (1080,1920);data={**s,**audio,'cuts':cuts,'map_events':events,'source_caption':caption,'image_credit':credit,'source_name':s['source_name'],'source_url':s['src'][1],'w':w,'h':h,'photo_alternate':None,'image_fit':s.get('image_fit','cover')}
 [data.pop(k,None) for k in ['item','body','text','images','summary','asset_metadata']];data['budget_seconds']={kind:round(sum(c['end']-c['start'] for c in cuts if (c['kind'] in s['worlds'] if kind=='three_d' else c['kind']==kind)),2) for kind in ['three_d','photo','map','fact']};(out/'manifest.json').write_text(json.dumps(data,indent=2));html='''<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="FONT"><link rel="stylesheet" href="../style.css"><body><canvas id="world"></canvas><div id="photo"><figure class="photo-wrap"><img><figcaption></figcaption></figure></div><div id="map">MAPINSET</div><header><b>BOUGHT.</b><span>CHANNEL</span></header><div id="kicker"></div><div id="title"></div><div id="subtitle"></div><div id="labels"></div><div id="captions"></div><footer></footer><div id="progress"></div><div id="flash"></div><script>window.DATA=DATAHERE</script><script src="THREE"></script><script src="../record-scenes.js"></script><script src="../scene-library.js"></script><script src="../edit.js"></script>''';html=html.replace('FONT',(repo/'public/fonts/fonts.css').as_uri()).replace('MAPINSET',svg+inset).replace('CHANNEL','CLIPS' if s['channel']=='clips' else 'DAILY').replace('DATAHERE',json.dumps(data)).replace('THREE',(repo/'pipeline/film3d/three.min.js').as_uri());(out/(ratio+'.html')).write_text(html);manifest.append(dict(uid=s['uid'],id=s['id'],channel=s['channel'],ratio=ratio,title=s['short'],source_url=s['src'][1],voice=s['voice'],words_per_minute=audio['words_per_minute'],worlds=s['worlds'],budget=data['budget_seconds']));print(s['short'],ratio,data['budget_seconds'],flush=True)
(r/'batch-manifest.json').write_text(json.dumps(manifest,indent=2));
