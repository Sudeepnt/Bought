"""Conservative internal-silence cleanup, before alignment/music. No TTS imports."""
import json,re,subprocess
from pathlib import Path

def detect(path,threshold_db=-42,min_seconds=.75):
    r=subprocess.run(['ffmpeg','-hide_banner','-nostats','-i',str(path),'-af',f'silencedetect=noise={threshold_db}dB:d={min_seconds}','-f','null','-'],capture_output=True,text=True,check=True)
    spans=[];start=None
    for line in r.stderr.splitlines():
        a=re.search(r'silence_start: ([\d.]+)',line)
        if a:start=float(a[1])
        b=re.search(r'silence_end: ([\d.]+)',line)
        if b and start is not None:spans.append((start,float(b[1])));start=None
    return spans

def clean(source,destination,*,max_pause=.75,keep=.30,intentional=()):
    import numpy as np,soundfile as sf
    source,destination=Path(source),Path(destination)
    if source.resolve()==destination.resolve():raise ValueError('Preserve the input WAV; use a separate destination')
    if not 0<keep<max_pause:raise ValueError('keep must be positive and less than max_pause')
    wave,sr=sf.read(source);duration=len(wave)/sr
    def allowed(a,b):return any(a>=x-.03 and b<=y+.03 for x,y in intentional)
    pauses=detect(source,min_seconds=max_pause)
    # Edge trimming is a separate step. Require a little speech-side context.
    cuts=[(a+keep/2,b-keep/2) for a,b in pauses if a>.05 and b<duration-.05 and b-a>max_pause and not allowed(a,b)]
    parts=[];cursor=0
    for a,b in cuts:
        lo,hi=round(a*sr),round(b*sr);part=wave[cursor:lo].copy()
        # Five-ms fades stay inside silence, avoiding a waveform discontinuity.
        n=min(round(.005*sr),len(part))
        if n:part[-n:]*=np.linspace(1,0,n).reshape((-1,)+(1,)*(part.ndim-1))
        parts.append(part);cursor=hi
        n=min(round(.005*sr),len(wave)-cursor)
        if n:wave[cursor:cursor+n]*=np.linspace(0,1,n).reshape((-1,)+(1,)*(wave.ndim-1))
    parts.append(wave[cursor:]);result=np.concatenate(parts);sf.write(destination,result,sr,subtype='PCM_24')
    # Rebase explicitly planned pauses for the second check.
    def shifted(t):return t-sum(max(0,min(t,b)-a) for a,b in cuts if t>a)
    planned=[(shifted(a),shifted(b)) for a,b in intentional];remaining=detect(destination,min_seconds=max_pause)
    unexpected=[(a,b) for a,b in remaining if a>.05 and b<len(result)/sr-.05 and not any(a>=x-.03 and b<=y+.03 for x,y in planned)]
    if unexpected:raise RuntimeError(f'Unapproved internal pauses remain: {unexpected}')
    return dict(source=str(source),destination=str(destination),threshold_db=-42,max_pause=max_pause,retained_pause=keep,detected=pauses,cuts=cuts,removed_seconds=(len(wave)-len(result))/sr,remaining_unapproved=unexpected)

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('destination');p.add_argument('--audit',required=True);a=p.parse_args();r=clean(a.source,a.destination);Path(a.audit).write_text(json.dumps(r,indent=2));print(json.dumps(r,indent=2))
