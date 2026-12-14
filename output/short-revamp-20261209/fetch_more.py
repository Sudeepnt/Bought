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
'atom-media':'https://atom-computing.com/news-resources/media-resources/',
'overland-home':'https://www.overland.ai/',
'motor-primary':'https://www.ornl.gov/news/brushless-magnet-free-electric-motor-could-reduce-reliance-on-rare-earth-materials/',
'mophie-primary':'https://www.zagg.com/juice-pack-extreme/',
}

def fetch(x):
 name,u=x
 try:
  data=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=35).read();(r/(name+'-source.html')).write_bytes(data);s=Parser();s.feed(data.decode("utf-8",errors="replace"));imgs=s.images
  out={'url':u,'images':imgs,'text':' '.join(s.text)};(r/(name+'-source.json')).write_text(json.dumps(out,indent=2));print(name,json.dumps(imgs)[:6000],flush=True)
 except Exception as e:print(name,type(e).__name__,str(e),flush=True)
with concurrent.futures.ThreadPoolExecutor(max_workers=7) as ex:list(ex.map(fetch,urls.items()))
