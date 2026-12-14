import urllib.request,re,json
from pathlib import Path
p=Path(__file__).parent
urls={
'canada':'https://www.itv.com/news/2026-12-12/canada-india-conclude-free-trade-talks-to-cut-or-eliminate-tariffs-on-over-95-of-trade',
'ev':'https://electrek.co/2026/12/11/fully-electric-cars-just-outsold-ice-cars-in-china-over-12-months/',
'openai':'https://economictimes.indiatimes.com/tech/artificial-intelligence/openai-sets-up-first-mainland-china-subsidiary/articleshow/136672709.cms',
'furiosa':'https://www.srf.ch/news/international/wettlauf-um-ki-chips-wie-suedkorea-nvidias-ki-dominanz-angreifen-will',
'nvidia':'https://www.nvidia.com/en-gb/geforce/news/reflex-2-frame-warp-available-now-in-the-finals/'}
for k,u in urls.items():
 try:
  s=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=30).read().decode();(p/(k+'.html')).write_text(s)
  imgs=re.findall(r'<meta[^>]*(?:property|name)=[\"\']og:image[\"\'][^>]*>',s)
  media=re.findall(r'https?[^\s\"<>]+(?:\.mp4|\.m3u8)[^\s\"<>]*',s)
  yt=re.findall(r'.{0,80}(?:youtube.com/embed|youtu.be|video-id|videoId).{0,100}',s)
  print(k,imgs[:2],media[:8],yt[:5],flush=True)
 except Exception as e:print(k,str(e))
