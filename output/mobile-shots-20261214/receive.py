import subprocess,json,base64
from pathlib import Path
P=Path(__file__).resolve().parent
remote="""import time,json,base64
from pathlib import Path
p=Path('/srv/bought-voice-lab/mobile-shots-20261214')
for j in json.loads((p/'jobs.json').read_text()):
 f=p/'audio'/(j['slug']+'.wav')
 while not f.exists():time.sleep(4)
 time.sleep(.4)
 print(json.dumps({'name':f.name,'data':base64.b64encode(f.read_bytes()).decode()}),flush=True)
f=p/'pause-audit.json'
print(json.dumps({'name':'pause-audit.json','data':base64.b64encode(f.read_bytes()).decode()}),flush=True)
"""
import shlex
proc=subprocess.Popen(['ssh','-o','BatchMode=yes','root@179.67.229.9','python3 -c '+shlex.quote(remote)],stdout=subprocess.PIPE,text=True)
for line in proc.stdout:
 j=json.loads(line);target=P/j['name'] if j['name']=='pause-audit.json' else P/'audio'/j['name']
 tmp=target.with_suffix('.tmp');tmp.write_bytes(base64.b64decode(j['data']));tmp.rename(target);print(target.name,flush=True)
assert proc.wait()==0
