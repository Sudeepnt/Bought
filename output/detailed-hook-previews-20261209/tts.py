from pathlib import Path
import json,os
import soundfile as sf
from kokoro_onnx import Kokoro
r=Path(__file__).parent;p=Path.home()/'.cache/bought/tts';k=Kokoro(str(p/'kokoro-v1.0.int8.onnx'),str(p/'voices-v1.0.bin'))
for s in json.loads((r/'stories.json').read_text()):
 out=r/s['id'];(out/'audio').mkdir(parents=True,exist_ok=True)
 for i,line in enumerate(s['lines']):
  f=out/'audio'/f'line-{i:02}.wav'
  if f.exists():continue
  wav,sr=k.create(line,voice=s['voice'],speed=1.10,lang='en-gb' if s['voice'].startswith(('bf','bm')) else 'en-us');sf.write(f,wav,sr)
 print(s['id'],'speech generated',flush=True)
