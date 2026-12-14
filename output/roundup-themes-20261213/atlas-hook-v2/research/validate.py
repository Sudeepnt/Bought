import json,subprocess,hashlib,re,sys
from pathlib import Path
p=Path(__file__).resolve().parents[1];timeline=json.loads((p/'timeline.json').read_text());duration=timeline['duration']
sys.path.insert(0,str(p.parents[2]/'experiments/voice-lab/scripts'))
from pause_qc import detect
assert not timeline.get('provisional_layout_only')
audit=json.loads((p/'research/pause-audit.json').read_text());assert all(not a['remaining_unapproved'] for a in audit)
spans=detect(p/'audio/narration.wav',min_seconds=.75)
assert not [(a,b) for a,b in spans if a>.05 and b<duration-.05],spans
asr=json.loads((p/'research/asr-audit.json').read_text());assert all(a['agreement']>=.82 for a in asr)
assert timeline['chunks'][0]['text']=='The last 24 hours in AI and technology.'
cue=json.loads((p/'animation-cues.json').read_text());assert len(cue)==4
out=[]
for ratio,size in [('wide',(1920,1080)),('tall',(1080,1920))]:
 f=p/f'atlas-{ratio}.mp4';probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(f)]));v=next(s for s in probe['streams'] if s['codec_type']=='video');a=next(s for s in probe['streams'] if s['codec_type']=='audio');d=float(probe['format']['duration'])
 assert (v['width'],v['height'])==size,(ratio,v['width'],v['height']);assert abs(d-duration)<.12;assert abs(float(v['duration'])-float(a['duration']))<.1;assert v['pix_fmt']=='yuv420p';assert v['r_frame_rate']=='24/1';assert a['codec_name']=='aac'
 decode=subprocess.run(['ffmpeg','-v','error','-i',str(f),'-f','null','-'],capture_output=True,text=True);assert decode.returncode==0 and not decode.stderr,decode.stderr
 peaks=subprocess.run(['ffmpeg','-hide_banner','-nostats','-i',str(f),'-vn','-af','astats=metadata=0:reset=0','-f','null','-'],capture_output=True,text=True,check=True)
 values=[float(x) for x in re.findall(r'Peak level dB: (-?[\d.]+)',peaks.stderr)];assert values and max(values)<-.5,values
 blacks=subprocess.run(['ffmpeg','-hide_banner','-nostats','-i',str(f),'-an','-vf','blackdetect=d=0.1:pix_th=0.02:pic_th=0.98','-f','null','-'],capture_output=True,text=True,check=True)
 blackspans=re.findall(r'black_start:([\d.]+) black_end:([\d.]+)',blacks.stderr);assert not [(float(x),float(y)) for x,y in blackspans if float(y)<duration-.6],blackspans
 for name,t in [('intro',.3),*[(s['slug'],s['start']+(s['end']-s['start'])*.45) for s in timeline['chunks'][1:]],('end',duration-.7)]:
  subprocess.run(['ffmpeg','-y','-v','error','-ss',str(t),'-i',str(f),'-frames:v','1','-update','1',str(p/'checks'/f'decoded-{ratio}-{name}.jpg')],check=True)
 out.append({'file':f.name,'resolution':list(size),'duration':d,'fps':v['r_frame_rate'],'audio_video_difference_seconds':abs(float(v['duration'])-float(a['duration'])),'peak_audio_dbfs':max(values),'decode':'passed','unexpected_black_intervals':[],'sha256':hashlib.sha256(f.read_bytes()).hexdigest()})
 print(ratio,'PASS',flush=True)
report={'exports':out,'hook':timeline['chunks'][0]['text'],'stories':len(timeline['chunks'])-1,'duration':duration,'internal_unapproved_silences':[],'speech_speed_changed':False,'source_dates':'9–12 December 2026, archival format preview','voice':'Approved reference-conditioned Chatterbox Nano','publication':False}
(p/'validation.json').write_text(json.dumps(report,indent=2));print('All export, pause, clipping and timing checks passed',flush=True)
