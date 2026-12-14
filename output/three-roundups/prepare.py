import json,subprocess,concurrent.futures,pathlib,os
from pathlib import Path
j=json.load(open('original.json'))
groups=[[12,13,15,19,20,5,14,22,24,9],[1,3,33,34,31,32,21,40,47,48],[45,35,42,36,44,49,4,29,27,17]]
Path('groups.json').write_text(json.dumps(groups))
def get(i):
 s=j['stories'][i];name=f'images/{i}.jpg';p=Path(f"../2026-12-10/videos/assets/{s['uid']}.jpg")
 if p.exists():Path(name).symlink_to(Path('..')/p);return
 if not s.get('picture'):return
 r=subprocess.run(['curl','-fsSL','--max-time','20',s['picture']],capture_output=True)
 if r.returncode: print(i,'unavailable');return
 r=subprocess.run(['ffmpeg','-loglevel','error','-y','-i','pipe:0','-vf','scale=960:-2','-frames:v','1',name],input=r.stdout)
 if r.returncode:print(i,'bad asset')
Path('images').mkdir(exist_ok=True)
with concurrent.futures.ThreadPoolExecutor(6) as ex:list(ex.map(get,range(50)))
print('Images',sorted(int(f.stem) for f in Path('images').glob('*.jpg') if f.exists()))
