from pathlib import Path
import json,soundfile as sf
from kokoro_onnx import Kokoro
r=Path(__file__).parent;p=Path.home()/'.cache/bought/tts';k=Kokoro(str(p/'kokoro-v1.0.int8.onnx'),str(p/'voices-v1.0.bin'))
for s in json.loads((r/'stories.json').read_text()):
 for i,line in enumerate(s['lines']):
  if i<4:continue
  a,sr=k.create(line,voice=s['voice'],speed=s['speed'],lang='en-gb' if s['voice'].startswith('b') else 'en-us');sf.write(r/s['id']/f'line-{i}.wav',a,sr)
 print(s['id'],'voice ready',flush=True)
