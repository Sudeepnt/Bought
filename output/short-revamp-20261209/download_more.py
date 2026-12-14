from pathlib import Path
import json,urllib.request,concurrent.futures,subprocess,hashlib,shutil
r=Path(__file__).parent; (r/'assets').mkdir(exist_ok=True)
A=[]
def add(id,url,page,credit,caption,fit='contain'):
 A.append(dict(id=id,url=url,source_page=page,credit=credit,caption=caption,fit=fit,clearance='Local editorial review only; source attribution retained. Public redistribution clearance not asserted.'))
add('france-archive','https://upload.wikimedia.org/wikipedia/commons/5/54/Flamanville_2010-07-15.jpg','https://commons.wikimedia.org/wiki/File:Flamanville_2010-07-15.jpg','Wikimedia Commons · Flamanville archive, 2010','Flamanville construction · archive, 2010','cover')
d=json.loads((r/'mophie-product-source.json').read_text())
for aid,needle,cap in [('mophie-detail','feature-tile-1','Official battery-case feature image'),('mophie-stand','feature-tile-2','Official battery-case stand detail')]:
 x=next(x for x in d['images'] if needle in (x.get('url') or ''));add(aid,'https:'+x['url'],d['url'],'Mophie · official product media',cap)
def get(x):
 p=r/'assets'/x['id']; raw=p.with_suffix('.raw')
 try:
  req=urllib.request.Request(x['url'],headers={'User-Agent':'Mozilla/5.0'})
  data=urllib.request.urlopen(req,timeout=25).read();raw.write_bytes(data)
  subprocess.run(['ffmpeg','-y','-v','error','-i',str(raw),'-frames:v','1','-vf',"scale='min(2400,iw)':-2",'-q:v','2',str(p.with_suffix('.jpg'))],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
  x['file']='assets/'+x['id']+'.jpg';x['sha256']=hashlib.sha256(p.with_suffix('.jpg').read_bytes()).hexdigest();print(x['id'],'OK',flush=True)
 except Exception as e:x['error']=str(e)[:180];print(x['id'],'FAILED',x['error'],flush=True)
with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:list(ex.map(get,A))
(r/'asset-provenance-extra.json').write_text(json.dumps(A,indent=2))
