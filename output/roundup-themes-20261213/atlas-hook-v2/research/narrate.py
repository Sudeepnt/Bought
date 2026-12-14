import os,json,time
from pathlib import Path
ROOT=Path('/srv/bought-voice-lab');os.environ['HF_HOME']=str(ROOT/'.cache/huggingface');os.environ['HF_HUB_DISABLE_XET']='1';os.environ['OMP_NUM_THREADS']='2'
import torch,soundfile as sf
from huggingface_hub import snapshot_download
from chatterbox.tts_turbo import ChatterboxTurboTTS
p=ROOT/'roundup-hook-v2-20261213';brief=json.loads((p/'brief.json').read_text());torch.set_num_threads(2);torch.manual_seed(42)
folder=snapshot_download('ResembleAI/chatterbox-nano',revision='71ccd1d0081b430592cea481f4307e764e07bc64',allow_patterns=['t3_nano_v1.safetensors','s3gen_meanflow.safetensors','ve.safetensors','*.json','merges.txt','vocab.json','conds.pt'])
m=ChatterboxTurboTTS.from_local(folder,device='cpu',nano=True);m.s3gen.float();m.t3.float();m.ve.float();m.prepare_conditionals(str(ROOT/'inputs/reference-prompt-normalized.wav'),norm_loudness=False)
chunks=[('intro',brief['intro'])]+[(s['slug'],s['text']) for s in brief['stories']];results=[]
for slug,text in chunks:
 start=time.time();w=m.generate(text,temperature=.75).detach().cpu().numpy().squeeze();sf.write(p/(slug+'.wav'),w,m.sr)
 r=dict(slug=slug,text=text,seconds=len(w)/m.sr,generation_seconds=time.time()-start);results.append(r);(p/'timings.json').write_text(json.dumps(results,indent=2));print(r,flush=True)
