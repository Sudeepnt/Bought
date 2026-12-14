from pathlib import Path
import urllib.request,concurrent.futures,json
p=Path(__file__).resolve().parents[1]/'assets'
items={
'trade.jpg':'https://images.ctfassets.net/pjshm78m9jt4/898a8d3c5539491481376ec88ed6d729/e2b64f105fc7b35be9b3a0f0bfc24321/898a8d3c5539491481376ec88ed6d729?f=faces&fit=fill&fm=jpg&h=720&q=90&w=1280',
'ev.jpg':'https://electrek.co/wp-content/uploads/sites/3/2026/11/BYD-Tang-EV-launch.jpeg?quality=85&strip=all&w=1400',
'openai.jpg':'https://img.etimg.com/thumb/width-1200,height-900,imgsize-1657435,resizemode-75,msid-136672709/tech/artificial-intelligence/openai-sets-up-first-mainland-china-subsidiary.jpg',
'furiosa.jpg':'https://www.srf.ch/static/cms/images/1280w/2ed47f.jpg',
'furiosa-racks.jpg':'https://www.srf.ch/static/cms/images/1280w/546b801.jpg',
'nvidia.jpg':'https://www.nvidia.com/content/dam/en-zz/nvidiaweb/geforce/news/reflex-2-the-finals-pc-latency-optimization-guide/reflex-2-frame-warp-available-now-in-the-finals-ogimage.jpg',
'earth.png':'https://eoimages.gsfc.nasa.gov/images/imagerecords/57000/57730/land_ocean_ice_2048.png'}
def get(k,u):
 try:
  b=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=35).read();(p/k).write_bytes(b);return k,len(b)
 except Exception as e:return k,str(e)
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
 for r in ex.map(lambda kv:get(*kv),items.items()):print(r,flush=True)
(p/'asset-urls.json').write_text(json.dumps(items,indent=2))
