from pathlib import Path
import json,urllib.request,concurrent.futures,subprocess,hashlib,shutil
r=Path(__file__).parent; (r/'assets').mkdir(exist_ok=True)
A=[]
def add(id,url,page,credit,caption,fit='cover'):
 A.append(dict(id=id,url=url,source_page=page,credit=credit,caption=caption,fit=fit,clearance='Local editorial review only; source attribution retained. Public redistribution clearance not asserted.'))
add('motor-render','https://www.ornl.gov/wp-content/uploads/2026/12/Brushless-Motor-scaled.jpg','https://www.ornl.gov/news/brushless-magnet-free-electric-motor-could-reduce-reliance-on-rare-earth-materials/','ORNL / BorgWarner','Published engineering rendering','contain')
add('motor-comparison','https://mma.prnewswire.com/media/2814823/BorgWarner_Breakthrough_Electric_Motor_Collaboration.jpg?p=facebook','https://www.prnewswire.com/news-releases/borgwarner-receives-rd-100-award-for-breakthrough-electric-motor-collaboration-302606938.html','BorgWarner · 2025 archive','Published design comparison · 2025','contain')
add('motor-cad','https://www.borgwarner.com/images/default-source/news-media/newsroom-image-pool/borgwarner-receives-r-d-100-award-for-breakthrough-electric-motor-collaboration_cad.png?sfvrsn=60b2ae3d_3','https://www.borgwarner.com/newsroom/press-releases/2025/11/06/borgwarner-receives-r-d-100-award-for-breakthrough-electric-motor-collaboration','BorgWarner · 2025 archive','Published motor CAD · 2025','contain')
add('france-plant','https://img.semafor.com/b4edb3a4fc48738e34aeed8b8d1cf7f4d0cad7b1-5398x3599.jpg?w=2000&auto=format','https://www.semafor.com/article/12/08/2026/france-announces-plans-for-eight-nuclear-reactors','Reuters / Semafor · archive','Existing French nuclear plant · archive')
add('france-chart','https://img.semafor.com/936d0fe8a39fe0575ab7d305a9904524f27e80b1-2132x1608.png?w=1800','https://www.semafor.com/article/12/08/2026/france-announces-plans-for-eight-nuclear-reactors','Semafor · published chart','Nuclear share of electricity generation','contain')
d=json.loads((r/'overland-home-source.json').read_text())
for aid,needle,cap in [('overland-ultra','ULTRA Vehicle','ULTRA · official product photograph'),('overland-ibex','IBEX Vehicle','IBEX · official product photograph'),('overland-control','overwatch-01','Overwatch · official interface image')]:
 x=next(x for x in d['images'] if needle in x.get('alt','') or needle in (x.get('url') or ''));add(aid,x['url'],d['url'],'Overland AI · company media',cap,'contain' if 'control' in aid else 'cover')
d=json.loads((r/'nothing-source.json').read_text())
for aid,needle,cap in [('nothing-hero','hero-01','Ear (note) · official product rendering'),('nothing-light','recording-light','Recording indicator · official rendering'),('nothing-group','group-render-white-a','Case and earbuds · official rendering')]:
 x=next(x for x in d['images'] if needle in (x.get('url') or ''));add(aid,x['url'],d['url'],'Nothing · official product media',cap,'contain')
add('mophie-hero','https://images.macrumors.com/article-new/2026/12/mophie-juice-pack-extreme.jpg','https://www.macrumors.com/2026/12/08/mophie-juice-pack-extreme/','Mophie / MacRumors','Juice Pack Extreme · product image','contain')
for aid,fn,cap in [('atom-team','DSC_2261-1024x683.jpg','Company laboratory · archive'),('atom-engineer','DSC_1157p-1-crop-1024x676.jpg','Optics alignment · company archive')]:
 add(aid,'https://atom-computing.com/wp-content/uploads/2023/02/'+fn,'https://atom-computing.com/news-resources/media-resources/','Atom Computing · archive photo',cap)
def get(x):
 p=r/'assets'/x['id']; raw=p.with_suffix('.raw')
 try:
  req=urllib.request.Request(x['url'],headers={'User-Agent':'Mozilla/5.0'})
  data=urllib.request.urlopen(req,timeout=25).read();raw.write_bytes(data)
  subprocess.run(['ffmpeg','-y','-v','error','-i',str(raw),'-frames:v','1','-vf',"scale='min(2400,iw)':-2",'-q:v','2',str(p.with_suffix('.jpg'))],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
  x['file']='assets/'+x['id']+'.jpg';x['sha256']=hashlib.sha256(p.with_suffix('.jpg').read_bytes()).hexdigest();print(x['id'],'OK',flush=True)
 except Exception as e:x['error']=str(e)[:180];print(x['id'],'FAILED',x['error'],flush=True)
with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:list(ex.map(get,A))
(r/'asset-provenance.json').write_text(json.dumps(A,indent=2))
