"""Pinned, standalone Chatterbox Nano/Turbo CPU auditions; no Bought imports."""
import argparse,json,os,time,resource,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
os.environ.setdefault('HF_HOME',str(ROOT/'.cache/huggingface'))
os.environ.setdefault('HF_HUB_DISABLE_XET','1')
os.environ.setdefault('OMP_NUM_THREADS','2')
import torch,soundfile as sf
from huggingface_hub import snapshot_download
from chatterbox.tts_turbo import ChatterboxTurboTTS
p=argparse.ArgumentParser();p.add_argument('--engine',choices=['nano','turbo'],default='nano');p.add_argument('--device',default='cpu');p.add_argument('--temperature',type=float,default=.75);p.add_argument('--label');p.add_argument('--reference',default='inputs/reference-prompt-normalized.wav');a=p.parse_args()
repo='ResembleAI/chatterbox-'+a.engine
revision={'nano':'71ccd1d0081b430592cea481f4307e764e07bc64','turbo':'749d1c1a46eb10492095d68fbcf55691ccf137cd'}[a.engine]
text=(ROOT/'audition.txt').read_text().strip();torch.set_num_threads(2);torch.manual_seed(42)
start=time.perf_counter();folder=snapshot_download(repo,revision=revision,allow_patterns=[f't3_{a.engine}_v1.safetensors','s3gen_meanflow.safetensors','ve.safetensors','*.json','merges.txt','vocab.json','conds.pt'])
model=ChatterboxTurboTTS.from_local(folder,device=a.device,nano=a.engine=='nano');model.s3gen.float();model.t3.float();model.ve.float();load=time.perf_counter()-start
start=time.perf_counter();model.prepare_conditionals(str(ROOT/a.reference),norm_loudness=False);conditioning=time.perf_counter()-start
start=time.perf_counter();wave=model.generate(text,temperature=a.temperature).detach().cpu().numpy().squeeze();generation=time.perf_counter()-start
label=a.label or ('chatterbox-'+a.engine+'-reference');out=ROOT/'samples'/f'{label}.wav';sf.write(out,wave,model.sr)
peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;peak_mb=peak/(1024*1024) if sys.platform=='darwin' else peak/1024
result=dict(label=label,model=repo,revision=revision,device=a.device,threads=2,temperature=a.temperature,text=text,reference=a.reference,load_seconds=load,conditioning_seconds=conditioning,generation_seconds=generation,audio_seconds=len(wave)/model.sr,realtime_factor=generation/(len(wave)/model.sr),peak_process_rss_mb=peak_mb,path=str(out.relative_to(ROOT)),watermark='upstream Perth watermark retained',compatibility='Explicit float32 inference and pre-normalized input avoid upstream Float/Double mismatch on modern CPU dependencies')
(ROOT/'research'/f'{label}.json').write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)
