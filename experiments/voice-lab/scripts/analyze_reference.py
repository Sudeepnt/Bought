import json
from pathlib import Path
import numpy as np,soundfile as sf
ROOT=Path(__file__).resolve().parents[1]
a,sr=sf.read(ROOT/'inputs/reference.wav');segments=json.loads((ROOT/'research/reference-transcript.json').read_text());words=[w for s in segments for w in s['words']]
pauses=[words[i+1]['start']-words[i]['end'] for i in range(len(words)-1) if words[i+1]['start']-words[i]['end']>.12]
frame=round(sr*.04);rms=np.sqrt(np.mean(a[:len(a)//frame*frame].reshape(-1,frame)**2,axis=1));voiced=rms[rms>np.max(rms)*.08]
result={'source':'owner-supplied reference video','duration_seconds':len(a)/sr,'asr_word_count':len(words),'estimated_words_per_minute':len(words)/(words[-1]['end']-words[0]['start'])*60,'median_detected_pause_seconds':float(np.median(pauses)),'speech_frame_rms_db_10th_90th':(20*np.log10(np.percentile(voiced,[10,90])+1e-9)).tolist(),'limits':'ASR and waveform measurements do not identify the speaker/provider or establish perceptual similarity. Political statements in transcript are unverified reference content, not reporting for Bought.','prompt_range_seconds':[3.25,16.55]}
(ROOT/'research/reference-analysis.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
