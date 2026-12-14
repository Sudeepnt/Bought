from pathlib import Path
import os,json,time,sys
P=Path(__file__).resolve().parent
LAB=Path('/srv/bought-voice-lab')
os.environ['HF_HOME']=str(LAB/'.cache/huggingface')
os.environ['HF_HUB_OFFLINE']='1'
os.environ['OMP_NUM_THREADS']='2'
import torch,soundfile as sf,numpy as np
from huggingface_hub import snapshot_download
from chatterbox.tts_turbo import ChatterboxTurboTTS
sys.path.insert(0,str(LAB/'scripts'))
from pause_qc import clean,detect
torch.set_num_threads(2)
folder=snapshot_download('ResembleAI/chatterbox-nano',revision='71ccd1d0081b430592cea481f4307e764e07bc64',local_files_only=True,allow_patterns=['t3_nano_v1.safetensors','s3gen_meanflow.safetensors','ve.safetensors','*.json','merges.txt','vocab.json','conds.pt'])
model=ChatterboxTurboTTS.from_local(folder,device='cpu',nano=True)
model.s3gen.float();model.t3.float();model.ve.float()
model.prepare_conditionals(str(LAB/'inputs/reference-prompt-normalized.wav'),norm_loudness=False)
audit=[]
for j in json.loads((P/'jobs.json').read_text()):
 target=P/'audio'/f"{j['slug']}.wav"
 if target.exists():continue
 torch.manual_seed(42)
 start=time.time()
 w=model.generate(j['text'],temperature=.75).detach().cpu().numpy().squeeze()
 active=np.flatnonzero(abs(w)>.0025)
 assert len(active)
 w=w[max(0,active[0]-1440):min(len(w),active[-1]+2400)]
 raw=target.with_name(target.stem+'-raw.wav');sf.write(raw,w,model.sr)
 audit.append(dict(slug=j['slug'],**clean(raw,target)))
 (P/'pause-audit.json').write_text(json.dumps(audit,indent=2))
 print(j['slug'],round(len(w)/model.sr,2),'seconds generated in',round(time.time()-start,1),flush=True)
