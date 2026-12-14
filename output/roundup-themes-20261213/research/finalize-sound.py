from pathlib import Path
import subprocess,json,hashlib
p=Path(__file__).resolve().parents[1]
for f in p.glob('*.mp4'):
 temp=f.with_suffix('.final.mp4');subprocess.run(['ffmpeg','-y','-v','error','-i',str(f),'-i',str(p/'audio/soundtrack-final.wav'),'-map','0:v:0','-map','1:a:0','-map_metadata','0','-c:v','copy','-c:a','aac','-b:a','192k','-shortest','-movflags','+faststart',str(temp)],check=True);temp.replace(f);print('Final audio:',f.name,flush=True)
(p/'audio/soundtrack-final.wav').replace(p/'audio/soundtrack.wav')
f=p/'research/voice-settings.json';j=json.loads(f.read_text());j['final_wav_sha256']['soundtrack.wav']=hashlib.sha256((p/'audio/soundtrack.wav').read_bytes()).hexdigest();f.write_text(json.dumps(j,indent=2))
