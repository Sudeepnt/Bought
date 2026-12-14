import json
from pathlib import Path
p=Path(__file__).resolve().parents[1];f=p/'brief.json';j=json.loads(f.read_text())
for s in j['stories']:
 if s['slug']=='openai':s['text']="OpenAI has set up its first mainland Chinese company, in Shanghai. A spokesperson says it will support the supply chain for consumer electronics. Before a new gadget can reach customers, OpenAI needs the specialised parts that go inside it. This unit will help source them."
f.write_text(json.dumps(j,indent=2));(p/'script.txt').write_text('\n\n'.join([j['intro']]+[s['text'] for s in j['stories']]))
s=(p/'research/narrate.py').read_text().replace("chunks=[('intro',brief['intro'])]+[(s['slug'],s['text']) for s in brief['stories']]", "chunks=[(s['slug'],s['text']) for s in brief['stories'] if s['slug']=='openai']").replace("p/'timings.json'", "p/'timings-openai-v2.json'")
(p/'research/narrate-openai-v2.py').write_text(s)
