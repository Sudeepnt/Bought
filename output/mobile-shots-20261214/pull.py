import subprocess,time,json
from pathlib import Path
P=Path(__file__).resolve().parent
for j in json.loads((P/'jobs.json').read_text()):
 name=f"{j['slug']}.wav"
 while not (P/'audio'/name).exists():
  result=subprocess.run(['scp','-q',f'root@179.67.229.9:/srv/bought-voice-lab/mobile-shots-20261214/audio/{name}',str(P/'audio'/(name+'.tmp'))],capture_output=True)
  if result.returncode==0:(P/'audio'/(name+'.tmp')).rename(P/'audio'/name)
  else:time.sleep(8)
 print(name,flush=True)
subprocess.run(['scp','-q','root@179.67.229.9:/srv/bought-voice-lab/mobile-shots-20261214/pause-audit.json',str(P/'pause-audit.json')],check=True)
