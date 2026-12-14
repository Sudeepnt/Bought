"""Restore the four pinned CC0 audition references from their provenance record."""
import hashlib,json,subprocess,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];folder=ROOT/'inputs/library';folder.mkdir(parents=True,exist_ok=True)
for voice in json.loads((ROOT/'research/library-provenance.json').read_text()):
 assert voice['license']=='CC0' and voice['source'].startswith('https://huggingface.co/kyutai/tts-voices/resolve/')
 p=folder/(voice['voice']+'.wav')
 if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest()!=voice['sha256']:
  data=urllib.request.urlopen(voice['source'],timeout=60).read()
  assert hashlib.sha256(data).hexdigest()==voice['sha256'],'Reference checksum mismatch'
  p.write_bytes(data)
 subprocess.run(['ffmpeg','-y','-v','error','-i',str(p),'-t','12','-ac','1','-ar','24000','-af','loudnorm=I=-27:TP=-3:LRA=11',str(p.with_stem(p.stem+'-normalized'))],check=True)
 print(voice['voice'],'ready')
