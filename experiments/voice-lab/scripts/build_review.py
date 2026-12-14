from pathlib import Path
import html,json
import numpy as np,soundfile as sf
ROOT=Path(__file__).resolve().parents[1]
e=html.escape
choices=[('chatterbox-nano-reference','Liked · Reference-conditioned · Chatterbox Nano','Uses the supplied reference excerpt. Owner review is required to judge the voice match.'),('pocket-bill-boerst-vps','Pocket · Bill Boerst · generated on the VPS','A licensed stock-voice comparison; not a clone of the reference.'),('pocket-marius-vps','Liked · Pocket · Marius · generated on the VPS','Stock-voice baseline. Actual VPS test: 12.08 seconds of audio in 8.68 seconds under a one-core CPU limit.')]
for slug,name in [('javert','Javert'),('caro-davy','Caro Davy'),('peter-yearsley','Peter Yearsley'),('stuart-bell','Stuart Bell')]:
 choices.extend([(f'pocket-{slug}-vps',f'Pocket · {name} · new','CC0 library voice. Same audition text, generated on the VPS.'),(f'nano-{slug}',f'Chatterbox Nano · {name} · new','Reference-conditioned from the same CC0 source voice, generated on the VPS.')])
verified={Path(x['file']).stem:x for x in json.loads((ROOT/'research/verification.json').read_text())} if (ROOT/'research/verification.json').exists() else {}
cards=[]
def level_match(path):
 wave,sr=sf.read(path);gain=min(.1/max(float(np.sqrt(np.mean(wave**2))),1e-9),.9/max(float(np.abs(wave).max()),1e-9));out=path.with_stem(path.stem+'-review');sf.write(out,wave*gain,sr);return out
level_match(ROOT/'inputs/reference-prompt.wav')
for key,title,note in choices:
 p=ROOT/'samples'/f'{key}.wav'
 if not p.exists():continue
 matched=level_match(p);v=verified.get(key,{});duration=v.get('duration_seconds',0)
 cards.append(f'<section><h2>{e(title)}</h2><p>{e(note)}</p><audio controls preload="metadata" src="samples/{key}-review.wav"></audio><small>{duration:.1f} seconds · synthetic audition · wording check: {e(v.get("wording_check","pending"))}</small><p><a href="samples/{key}-review.wav" download>Download WAV</a></p></section>')
text=e((ROOT/'audition.txt').read_text().strip())
catalog=json.loads((ROOT/'research/pocket-catalog.json').read_text()) if (ROOT/'research/pocket-catalog.json').exists() else None
catalog_html=''
if catalog:
 rows=''.join('<tr><td>'+e(v['voice'])+'</td><td>'+e(v['source_license'])+'</td></tr>' for v in catalog['voices'])
 catalog_html=f'<details><summary>All {catalog["named_voice_count"]} named Pocket voices in this installed version</summary><p>Licences differ by source. The four new audition voices use CC0 source recordings.</p><table><thead><tr><th>Voice</th><th>Source licence</th></tr></thead><tbody>{rows}</tbody></table></details>'

page='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Bought Voice Lab · Review</title><style>*{box-sizing:border-box}body{background:#f3f0e7;color:#202222;font:17px/1.6 system-ui;margin:auto;padding:38px 22px;max-width:1000px}h1{font-size:38px;line-height:1.1}h2{font-size:22px;line-height:1.3}section{background:#fffdf7;border:1px solid #d6d1c6;padding:24px;border-radius:14px;margin:18px 0}audio{width:100%;margin:12px 0}small{display:block;color:#59605e}a{color:#00756f}.label{font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:#626967}blockquote{margin:0;border-left:3px solid #0b7770;padding-left:18px}details{margin-top:24px}</style><p class="label">Isolated experiment · 13 December 2026</p><h1>Compare the delivery.</h1><p>Same words across the models. Playback volumes are matched with constant gain; timing and pitch are unchanged. Listen for emphasis, natural pauses, vocal character and clarity. You liked Marius and the original reference-conditioned Nano sample. Four additional CC0 source voices now have Pocket and Nano auditions. These remain review samples; no voice has been integrated into Bought.</p><section><h2>Your reference</h2><p>Excerpt from your supplied video. Reference content is not verified Bought reporting.</p><audio controls preload="metadata" src="inputs/reference-prompt-review.wav"></audio></section>'''+''.join(cards)+catalog_html+f'<section><h2>The audition text</h2><blockquote>{text}</blockquote></section><p>VPS sandbox: CPU only. No paid API was used. Pocket’s reference-cloning weights require gated access; its stock voices are labelled accordingly.</p><script>document.querySelectorAll("audio").forEach(a=>a.addEventListener("play",()=>document.querySelectorAll("audio").forEach(b=>{{if(b!==a)b.pause()}})))</script></html>'
(ROOT/'review.html').write_text(page)
print('Built review with',len(cards),'auditions')
