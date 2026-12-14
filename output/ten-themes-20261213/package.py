from pathlib import Path
import zipfile,json
p=Path(__file__).resolve().parent
v=json.loads((p/'validation.json').read_text());assert v['status']=='passed' and v['theme_count']==10
files=[p/'index.html',p/'script.txt',p/'captions.vtt',p/'SOURCES.md',p/'SOURCES-original.md',p/'asset-manifest.json',p/'validation.json',p/'themes.json']
files+=sorted(f for f in p.glob('*.mp4') if '.partial.' not in f.name)
files+=sorted((p/'checks').glob('*-poster.jpg'))+sorted((p/'checks').glob('*-story-2.jpg'))+sorted((p/'checks').glob('decoded-*.jpg'))
files+=[p/'research/selected-voice.json',p/'research/pause-audit.json',p/'research/asr-audit.json']
readme='Bought — ten theme previews\n\nOpen index.html to watch all ten. Each is 1080x1920, 24 fps, about 91 seconds.\nSame five stories and narration; ten different reusable visual identities.\nThese are PRIVATE archive format previews using reports dated 9–12 Dec 2026.\nNo theme is finally selected, and nothing was published or pushed.\nSee SOURCES.md for attribution and validation.json for measured checks.\n'
out=p/'Bought-ten-theme-previews.zip'
with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_STORED) as z:
 z.writestr('Bought-ten-theme-previews/README.txt',readme)
 for file in files:z.write(file,'Bought-ten-theme-previews/'+str(file.relative_to(p)))
with zipfile.ZipFile(out) as z:assert z.testzip() is None
print('Created',out.name,round(out.stat().st_size/1024/1024,1),'MB;',len([f for f in files if f.suffix=='.mp4']),'videos')
