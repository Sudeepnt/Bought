from pathlib import Path
import subprocess,json,hashlib
p=Path(__file__).resolve().parent;r=p.parent
start=254/24;end=306/24;removed=end-start
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
dispatch={f.name:sha(f) for f in r.glob('dispatch-*.mp4')};result=[]
for ratio in ['wide','tall']:
 src=r/f'atlas-{ratio}.mp4';out=p/src.name
 filters=(f'[0:v]split=2[v0][v1];[v0]trim=end={start},setpts=PTS-STARTPTS[va];'
 f'[v1]trim=start={end},setpts=PTS-STARTPTS[vb];'
 f'[0:a]asplit=2[a0][a1];[a0]atrim=end={start},asetpts=PTS-STARTPTS,afade=t=out:st={start-.005}:d=0.005[aa];'
 f'[a1]atrim=start={end},asetpts=PTS-STARTPTS,afade=t=in:d=0.005[ab];'
 '[va][aa][vb][ab]concat=n=2:v=1:a=1[v][a]')
 subprocess.run(['ffmpeg','-y','-v','error','-i',str(src),'-filter_complex',filters,'-map','[v]','-map','[a]','-map_metadata','0','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-r','24','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-c:a','aac','-b:a','192k','-movflags','+faststart',str(out)],check=True)
 result.append(dict(file=out.name,original_sha256=sha(src),corrected_sha256=sha(out),cut_start_original_seconds=start,cut_end_original_seconds=end,removed_seconds=removed));print(out.name,'trimmed',flush=True)
assert all(sha(r/name)==digest for name,digest in dispatch.items())
(p/'edit-report.json').write_text(json.dumps(dict(reason='Unplanned Chatterbox internal silence; previous edge trim did not check internal pauses',original_silence_seconds=2.457,retained_silence_seconds=2.457-removed,source_silence_global=[10.460375,12.917375],edits=result,dispatch_unchanged=dispatch,narration_regenerated=False,theme_rendered=False),indent=2))
# Keep source-time words available while rebasing all subsequent captions/scenes.
j=json.loads((r/'timeline.json').read_text())
def shift(t):return t if t<start else start if t<end else t-removed
j['duration']-=removed
for c in j['chunks']:
 c['start']=shift(c['start']);c['end']=shift(c['end'])
 for w in c['words']:w['start']=shift(w['start']);w['end']=shift(w['end'])
(p/'timeline.json').write_text(json.dumps(j,indent=2))
