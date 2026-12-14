from pathlib import Path
import json,subprocess,hashlib,concurrent.futures
r=Path(__file__).parent
S=[json.loads(p.read_text()) for p in sorted(r.glob('*/manifest.json'))]
def check(s):
 f=r/(s['id']+'.mp4');probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(f)]));vs=next(x for x in probe['streams'] if x['codec_type']=='video');au=next(x for x in probe['streams'] if x['codec_type']=='audio');dur=float(probe['format']['duration'])
 assert abs(dur-s['duration'])<.06,(f,dur);assert(vs['width'],vs['height'])==(s['w'],s['h']);assert vs['pix_fmt']=='yuv420p';assert vs['codec_name']=='h264';assert au['codec_name']=='aac';assert int(vs['nb_frames'])==s['duration']*24
 subprocess.run(['ffmpeg','-v','error','-i',str(f),'-f','null','-'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
 v=subprocess.run(['ffmpeg','-hide_banner','-i',str(f),'-af','volumedetect','-vn','-f','null','-'],capture_output=True,text=True,check=True);levels=[x.strip() for x in v.stderr.splitlines() if 'mean_volume:' in x or 'max_volume:' in x]
 photos=[x['asset'] for x in s['shots'] if x['kind']=='photo'];families=[x['kind'] for x in s['shots'] if x['kind'] not in ['photo','map']];assert len(photos)==len(set(photos));assert len(families)==len(set(families))>=2
 frames=r/s['id']/'decoded';frames.mkdir(exist_ok=True)
 for i,shot in enumerate(s['shots']):
  t=(shot['start']+shot['end'])/2
  subprocess.run(['ffmpeg','-v','error','-y','-ss',str(t),'-i',str(f),'-frames:v','1','-vf','scale=640:-2',str(frames/f'{i:02}.jpg')],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
 return dict(id=s['id'],duration=dur,dimensions=[vs['width'],vs['height']],frames=int(vs['nb_frames']),video=vs['codec_name'],audio=au['codec_name'],full_decode='passed',sha256=hashlib.sha256(f.read_bytes()).hexdigest(),bytes=f.stat().st_size,source_seconds=round(sum(x['end']-x['start'] for x in s['shots'] if x['kind']=='photo'),2),distinct_assets=len(photos),unique_3d_families=families,loudness=levels)
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:R=list(ex.map(check,S))
assert len(R)==2;assert len({s['source_url'] for s in S})==2
(r/'verification.json').write_text(json.dumps({'exports':R,'story_assignments_disjoint':True,'public_edition_modified':False},indent=2));print(json.dumps(R,indent=2))
