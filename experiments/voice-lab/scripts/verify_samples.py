"""Check audible exports and wording, not subjective voice quality."""
import json,re,hashlib,difflib,subprocess
from pathlib import Path
import numpy as np,soundfile as sf
from faster_whisper import WhisperModel
ROOT=Path(__file__).resolve().parents[1]
expected=(ROOT/'audition.txt').read_text().strip();norm=lambda t:re.findall(r"[a-z0-9]+",t.lower())
model=WhisperModel('base',device='cpu',compute_type='int8',cpu_threads=4,local_files_only=True)
results=[]
for p in sorted((ROOT/'samples').glob('*.wav')):
 if p.stem.endswith(('-raw','-review')):continue
 wave,sr=sf.read(p);assert np.all(np.isfinite(wave)) and np.std(wave)>.001
 subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(p),'-f','null','-'],check=True,capture_output=True)
 segments,_=model.transcribe(str(p),language='en',condition_on_previous_text=False)
 transcript=' '.join(s.text for s in segments).strip();agreement=difflib.SequenceMatcher(None,norm(expected),norm(transcript),autojunk=False).ratio()
 results.append({'file':str(p.relative_to(ROOT)),'duration_seconds':len(wave)/sr,'sample_rate':sr,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'transcript':transcript,'asr_word_agreement':agreement,'full_decode':'passed','peak_amplitude':float(np.abs(wave).max()),'wording_check':'passed' if agreement>=.9 else 'review needed','perceptual_voice_match':'owner review required'})
(ROOT/'research/verification.json').write_text(json.dumps(results,indent=2));print(json.dumps(results,indent=2))
