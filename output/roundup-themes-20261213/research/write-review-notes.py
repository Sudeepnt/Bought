from pathlib import Path
import json
p=Path(__file__).resolve().parents[1];d=json.loads((p/'timeline.json').read_text());dur=d['duration'];f=p/'review.html';f.write_text(f.read_text().replace('About 94 seconds each.',f'About {round(dur)} seconds each.'))
f=p/'REFERENCE-BREAKDOWN.md';s=f.read_text();s+='\n## Our finished timing\n\n';s+='| Time | Story | Evidence |\n|---|---|---|\n'
for c in d['chunks'][1:]:
 evidence='Genuine source photograph'
 if c['slug']=='furiosa':evidence='Two genuine SRF photographs, second in latter half'
 if c['slug']=='nvidia':evidence='Official demo at %.2f–%.2f s; then company image'%(c['start']+2,c['start']+8)
 s+=f"| {c['start']:.2f}–{c['end']:.2f} s | {c['title']} | {evidence} |\n"
s+=f'\nFinished duration: {dur:.2f} s. No narration time compression. Map and source evidence are simultaneous layers, so their on-screen percentages overlap.\n';f.write_text(s)
(p/'README.md').write_text(f'''# Bought · Two themes, four previews

Open [review.html](review.html). Each export is {dur:.2f} seconds, five stories.

- Atlas: [16:9](atlas-wide.mp4) / [9:16](atlas-tall.mp4)
- Dispatch: [16:9](dispatch-wide.mp4) / [9:16](dispatch-tall.mp4)

Same spoken script and soundtrack. Original approved reference-conditioned
Chatterbox Nano, no post-generation speed change. Independently composed ratios.
No custom 3D. Headlines, map outlines, genuine source photos and one official
six-second demo excerpt. Source dates are shown (9–12 December).

[Script](script.txt) · [Reference study](REFERENCE-BREAKDOWN.md) ·
[Sources and credits](SOURCES.md) · [Export validation](validation.json).

Everything remains in this private review folder and the isolated voice lab.
Production application, release services and newspaper media were not changed.
No Git push or publication was performed.

Rebuild locally: generate approved-voice WAVs in the isolated VPS sandbox,
then run `research/build-audio.py` using the existing faster-whisper environment.
Run `node render.cjs atlas wide`, `atlas tall`, `dispatch wide`, `dispatch tall`.
The renderer streams frames into FFmpeg. It does not write full frame sequences.
Run `python3 research/validate.py` after all four exports complete.
''')
def stamp(t):
 ms=round(t*1000);return f'{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d}.{ms%1000:03d}'
cues=[]
for c in d['chunks']:
 g=[]
 for w in c['words']:
  g.append(w)
  if len(g)>=5 or w['word'].endswith(('.', '?','!')):
   cues.append(f"{stamp(g[0]['start'])} --> {stamp(g[-1]['end'])}\n"+' '.join(x['word'] for x in g));g=[]
 if g:cues.append(f"{stamp(g[0]['start'])} --> {stamp(g[-1]['end'])}\n"+' '.join(x['word'] for x in g))
(p/'captions.vtt').write_text('WEBVTT\n\n'+'\n\n'.join(cues)+'\n')
print('Duration',dur)
