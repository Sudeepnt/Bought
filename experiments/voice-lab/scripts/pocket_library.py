"""Add CC0 catalog voice auditions without altering the approved review samples."""
import os,json,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
os.environ.setdefault('HF_HOME',str(ROOT/'.cache/huggingface'))
os.environ.setdefault('HF_HUB_DISABLE_XET','1')
import torch,soundfile as sf
from pocket_tts import TTSModel
torch.set_num_threads(2);text=(ROOT/'audition.txt').read_text().strip()
model=TTSModel.load_model(temp=.7);results=[]
for voice in ['javert','caro_davy','peter_yearsley','stuart_bell']:
 torch.manual_seed(42);start=time.perf_counter();state=model.get_state_for_audio_prompt(voice);conditioning=time.perf_counter()-start
 start=time.perf_counter();wave=model.generate_audio(state,text).detach().cpu().numpy();elapsed=time.perf_counter()-start
 label='pocket-'+voice.replace('_','-')+'-vps';sf.write(ROOT/'samples'/f'{label}.wav',wave,model.sample_rate)
 result=dict(label=label,voice=voice,license='CC0 source voice',text=text,device='cpu',threads=2,conditioning_seconds=conditioning,generation_seconds=elapsed,audio_seconds=len(wave)/model.sample_rate,path=f'samples/{label}.wav')
 results.append(result);print(json.dumps(result),flush=True)
(ROOT/'research/library-pocket-results.json').write_text(json.dumps(results,indent=2)+'\n')
