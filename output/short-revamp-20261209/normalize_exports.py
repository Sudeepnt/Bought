from pathlib import Path
import subprocess,concurrent.futures,os
r=Path(__file__).parent
args=['-vf','scale=in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p','-color_range','tv','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709']
def go(f):
 tmp=f.with_name(f.stem+'-limited.mp4');subprocess.run(['ffmpeg','-y','-v','error','-i',str(f),*args,'-c:v','libx264','-preset','fast','-crf','18','-c:a','copy','-movflags','+faststart',str(tmp)],check=True);os.replace(tmp,f);print(f.name,'standard-range H.264 ready',flush=True)
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:list(ex.map(go,sorted(r.glob('0*-*.mp4'))))
p=r/'render.cjs';s=p.read_text();s=s.replace("'-c:v','libx264'",','.join(repr(x) for x in args)+",'-c:v','libx264'");p.write_text(s)
