from pathlib import Path
import json,html,zipfile,hashlib
r=Path(__file__).parent;S=[json.loads(p.read_text()) for p in sorted(r.glob('*/manifest.json'))]
A=json.loads((r/'asset-provenance.json').read_text())+json.loads((r/'asset-provenance-extra.json').read_text())
final=[]
for s in S:
 photos=[x['asset'] for x in s['shots'] if x['kind']=='photo'];kinds=[x['kind'] for x in s['shots'] if x['kind'] not in ['photo','map']]
 assert len(photos)==len(set(photos));assert len(kinds)==len(set(kinds));assert len(kinds)>=2
 secs=sum(x['end']-x['start'] for x in s['shots'] if x['kind']=='photo')
 z=dict(id=s['id'],title=s['title'],duration=s['duration'],width=s['w'],height=s['h'],theme=s['theme'],voice=s['voice'],script=s['lines'],narration_end=s['narration_end'],words_per_minute=s['words_per_minute'],source_seconds=round(secs,2),unique_source_assets=len(photos),source_url=s['source_url'],shots=s['shots'],visual_beats=s['visual_beats'],new_3d_scene_families=kinds,assets=[a for a in A if a['id'] in photos],review_only=True)
 final.append(z)
(r/'delivery-manifest.json').write_text(json.dumps(final,indent=2,ensure_ascii=False))
wide=[s for s in S if s['duration']==30];tall=[s for s in S if s['duration']==15]
blocks=[]
for label,items in [('30 seconds · Landscape 16:9',wide),('15 seconds · Portrait 9:16',tall)]:
 cards=''.join(f'<article><video controls playsinline preload="metadata" poster="{s["id"]}/check-00.jpg" src="{s["id"]}.mp4"></video><h2>{html.escape(s["title"])}</h2><p>{html.escape(s["theme"])} · {s["duration"]} seconds</p><a href="{s["id"]}.mp4" download>Download MP4</a></article>' for s in items)
 blocks.append(f'<section><h1>{label}</h1><div class="grid">{cards}</div></section>')
(r/'review.html').write_text('''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Bought · Six short-form previews</title><style>body{background:#f0ede4;color:#172228;font:17px system-ui;margin:0;padding:5vw}header{max-width:850px}header h1{font:600 64px Georgia;margin:0}header p{line-height:1.5;color:#526166}.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:22px}section{margin-top:50px}section>h1{font-size:25px}article{background:#fffcf4;padding:15px;border:1px solid #ddd8c9;border-radius:15px}video{width:100%;max-height:640px;background:#101715;border-radius:6px}h2{font-size:20px}article p{font-size:14px;color:#596767}a{color:#245f83}@media(max-width:800px){.grid{grid-template-columns:1fr}header h1{font-size:46px}}</style></head><body><header><h1>Bought. Shorter.</h1><p>Six different news stories. Three 30-second landscape edits and three 15-second portrait Clips. New story-specific scenes, distinct source images, narration, captions and original background music. Local review batch: the published newspaper has not been replaced.</p><p>Editorial inspiration: <a href="https://tldr.tech/">TLDR</a> — concise hooks and essential context. Source credits appear inside each video; full provenance and timelines accompany the batch.</p></header>'''+''.join(blocks)+'</body></html>')
(r/'README.txt').write_text('Bought short-form review · 9 December 2026\n\nOpen review.html or play the six MP4 files.\n3 landscape videos: 30 seconds, 1920 × 1080.\n3 separate portrait stories: 15 seconds, 1080 × 1920.\nEach source asset appears once in its own video; scene sequences do not loop.\nSource photography, company product imagery and archive material are credited.\nIllustrative 3D is labelled. Voices and music generated locally without paid APIs.\nThis is a review batch. Nothing in this package changes the production edition.\nSee delivery-manifest.json for scripts, timelines and asset provenance.\n')
print(json.dumps([{k:s[k] for k in ['id','duration','source_seconds','unique_source_assets']} for s in final],indent=2))
