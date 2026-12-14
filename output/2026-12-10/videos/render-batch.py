from pathlib import Path
import concurrent.futures,subprocess,json,sys
r=Path(__file__).parent;stills='--stills' in sys.argv
jobs=json.loads((r/'batch-manifest.json').read_text())
def run(s):
 out=r/s['uid'];target=out/(s['ratio']+'.mp4')
 if not stills and target.exists() and target.stat().st_size>1000000:
  print(s['title'],'already rendered',flush=True);return
 with (out/('stills.log' if stills else 'render.log')).open('w') as log:subprocess.run(['node',str(r/'render.cjs'),str(out)]+(['--stills'] if stills else []),stdout=log,stderr=subprocess.STDOUT,check=True)
 print(s['title'],'STILLS' if stills else 'DONE',flush=True)
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(run,jobs))
