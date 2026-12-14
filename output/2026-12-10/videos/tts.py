from pathlib import Path
import json,os,shutil
import soundfile as sf
from kokoro_onnx import Kokoro
r=Path(__file__).parent;cache=Path.home()/'.cache/bought/tts';k=Kokoro(str(cache/'kokoro-v1.0.int8.onnx'),str(cache/'voices-v1.0.bin'))
for i,job in enumerate(json.loads((r/'tts-jobs.json').read_text())):
 out=Path(job['out'])
 if out.exists():continue
 samples,sr=k.create(job['text'],voice=job['voice'],speed=job['speed'],lang='en-gb');tmp=out.with_suffix('.tmp.wav');sf.write(tmp,samples,sr);os.replace(tmp,out)
 if i%8==0:print('Speech',i,'/',len(json.loads((r/'tts-jobs.json').read_text())),flush=True)
print('All story voices generated locally.',flush=True)
