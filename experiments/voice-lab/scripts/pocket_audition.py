"""Standalone CPU audition. Never imports Bought's pipeline."""
import json, os, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
os.environ.setdefault('HF_HOME',str(ROOT/'.cache/huggingface'))
os.environ.setdefault('HF_HUB_DISABLE_XET','1')
os.environ.setdefault('OMP_NUM_THREADS','2')
import torch, soundfile as sf
from pocket_tts import TTSModel
TEXT=(ROOT/'audition.txt').read_text().strip()
torch.set_num_threads(2);torch.manual_seed(42)
started=time.perf_counter();model=TTSModel.load_model(temp=.7)
load_s=time.perf_counter()-started
results=[]
for label,voice in [('pocket-reference',str(ROOT/'inputs/reference-prompt.wav')),('pocket-marius','marius'),('pocket-bill-boerst','bill_boerst')]:
 try:
  started=time.perf_counter();state=model.get_state_for_audio_prompt(voice);condition_s=time.perf_counter()-started
  started=time.perf_counter();wave=model.generate_audio(state,TEXT).detach().cpu().numpy();elapsed=time.perf_counter()-started
  out=ROOT/'samples'/f'{label}.wav';sf.write(out,wave,model.sample_rate)
  results.append({'label':label,'path':str(out.relative_to(ROOT)),'load_seconds':load_s,'conditioning_seconds':condition_s,'generation_seconds':elapsed,'audio_seconds':len(wave)/model.sample_rate,'realtime_factor':elapsed/(len(wave)/model.sample_rate),'text':TEXT,'threads':2})
  print(json.dumps(results[-1]),flush=True)
 except Exception as e:
  results.append({'label':label,'error':str(e),'load_seconds':load_s});print(label,type(e).__name__,str(e),flush=True)
(ROOT/'research/pocket-results.json').write_text(json.dumps(results,indent=2))
