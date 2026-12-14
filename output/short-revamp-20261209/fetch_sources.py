from pathlib import Path
import json,urllib.request,concurrent.futures
from html.parser import HTMLParser
class Parser(HTMLParser):
 def __init__(self):super().__init__();self.images=[];self.text=[]
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if tag=="img":self.images.append({"url":a.get("src") or a.get("data-src"),"alt":a.get("alt",""),"srcset":a.get("srcset","")})
  if tag=="meta" and a.get("property")=="og:image":self.images.insert(0,{"url":a.get("content"),"alt":"Open Graph"})
 def handle_data(self,d):self.text.append(d)
r=Path(__file__).parent
urls={
'motor':'https://www.ornl.gov/news/brushless-magnet-free-electric-motor-could-reduce-reliance-on-rare-earth-materials',
'france':'https://www.semafor.com/article/12/08/2026/france-announces-plans-for-eight-nuclear-reactors',
'overland':'https://www.globenewswire.com/news-release/2026/12/08/3417127/0/en/overland-ai-raises-360-million-series-b-to-rapidly-scale-production-of-proven-autonomous-systems.html',
'mophie':'https://www.macrumors.com/2026/12/08/mophie-juice-pack-extreme/',
'nothing':'https://nothing.community/d/65479/1',
'atom':'https://atom-computing.com/atom-computing-raises-355-million-series-d-at-a-6-billion-post-money-valuation-following-record-year-of-commercial-and-technical-milestones/',
'atom-tech':'https://atom-computing.com/quantum-computing-technology/',
}
def fetch(x):
 name,u=x
 try:
  data=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=35).read();(r/(name+'-source.html')).write_bytes(data);s=Parser();s.feed(data.decode("utf-8",errors="replace"));imgs=s.images
  out={'url':u,'images':imgs,'text':' '.join(s.text)};(r/(name+'-source.json')).write_text(json.dumps(out,indent=2));print(name,json.dumps(imgs)[:6000],flush=True)
 except Exception as e:print(name,type(e).__name__,str(e),flush=True)
with concurrent.futures.ThreadPoolExecutor(max_workers=7) as ex:list(ex.map(fetch,urls.items()))
