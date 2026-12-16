"""Private daily-roundup evidence from the project's intake database and fetcher.

This command never chooses, publishes or counts an embedded URL as usable footage.
It saves resumable article evidence for editorial ranking and clip review.
"""
from __future__ import annotations
import argparse, json, re, sqlite3
from datetime import datetime, timedelta, timezone
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit, parse_qsl, urlencode
from ..config import load_config
from ..ingest import LiveFetcher
from .store import read_article

def clean_url(url):
    s=urlsplit(url)
    denied={'accesstoken','token','unlocked_article_code','st','smid','reflink'}
    query=[(k,v) for k,v in parse_qsl(s.query,keep_blank_values=True) if k.lower() not in denied and not k.lower().startswith(('utm_','amp;'))]
    return urlunsplit((s.scheme,s.netloc,s.path,urlencode(query),''))

class Media(HTMLParser):
    def __init__(self,url):
        super().__init__(convert_charrefs=True);self.url=url;self.clips=[];self.dates={};self.ld=False;self.ldbuf=[]
    def add(self,value,kind):
        if not isinstance(value,str):return
        value=urljoin(self.url,unescape(value).replace('\\/','/'))
        s=urlsplit(value)
        if s.scheme not in ('http','https'):return
        yt=s.netloc.endswith(('youtube.com','youtube-nocookie.com','youtu.be'))
        if yt and not ('/embed/' in s.path or s.path=='/watch' or s.netloc=='youtu.be'):return
        av=s.netloc=='audiovisual.ec.europa.eu' and '/video/' in s.path
        if not (yt or av or 'vimeo.com' in s.netloc or re.search(r'\.(mp4|webm|m3u8)(?:$|\?)',value,re.I) or kind=='video_object'):return
        record={'url':clean_url(value),'discovered_as':kind,'verified_usable':False}
        if not any(c['url']==record['url'] for c in self.clips):self.clips.append(record)
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in ('iframe','video','source'):
            for key in ('src','data-src'):self.add(a.get(key),tag)
        if tag=='a':self.add(a.get('href'),'linked_video')
        if tag=='meta':
            key=(a.get('property') or a.get('name') or '').lower()
            if key in ('article:published_time','date','datepublished','pubdate'):self.dates[key]=a.get('content')
            if key in ('og:video','og:video:url','og:video:secure_url'):self.add(a.get('content'),'video_object')
        if tag=='script' and a.get('type')=='application/ld+json':self.ld=True;self.ldbuf=[]
    def handle_data(self,s):
        if self.ld:self.ldbuf.append(s)
    def handle_endtag(self,tag):
        if tag!='script' or not self.ld:return
        self.ld=False
        try:self.walk(json.loads(''.join(self.ldbuf)))
        except (ValueError,TypeError):pass
    def walk(self,obj):
        if isinstance(obj,list):
            for x in obj:self.walk(x)
        elif isinstance(obj,dict):
            video='VideoObject' in str(obj.get('@type',''))
            for key in ('datePublished','dateModified'):
                if obj.get(key):self.dates[('video.' if video else '')+key]=obj[key]
            if 'VideoObject' in str(obj.get('@type','')):
                for k in ('contentUrl','embedUrl'):self.add(obj.get(k),'video_object')
            for x in obj.values():
                if isinstance(x,(dict,list)):self.walk(x)

def collect(issue,output,limit=120,categories=None):
    from ..desk import data_dir
    now=datetime.now(timezone.utc);cutoff=(now-timedelta(hours=48)).strftime('%Y-%m-%dT%H:%M:%SZ')
    out=Path(output);out.mkdir(parents=True,exist_ok=True);(out/'articles').mkdir(exist_ok=True)
    con=sqlite3.connect(f'file:{data_dir()/"news.db"}?mode=ro',uri=True);con.row_factory=sqlite3.Row
    ceiling=(now+timedelta(minutes=5)).strftime('%Y-%m-%dT%H:%M:%SZ')
    query="SELECT * FROM articles WHERE published_at>=? AND published_at<=? AND status IN ('new','selected_prime','selected_card','selected_glance')"
    values=[cutoff,ceiling]
    if categories:
        query+=' AND category IN ('+','.join('?' for _ in categories)+')';values.extend(categories)
    rows=con.execute(query+' ORDER BY coalesce(score,0) DESC, published_at DESC LIMIT ?',(*values,limit)).fetchall()
    records=[{**dict(r),'canonical_url':clean_url(r['canonical_url'])} for r in rows]
    snapshot={'issue':issue,'generated_at':now.isoformat(),'collection':'project pipeline funnel intake','ranking':'project rule score; AI editorial ranking pending','candidates':records}
    (out/('candidates-balanced.json' if categories else 'candidates.json')).write_text(json.dumps(snapshot,indent=2,ensure_ascii=False))
    fetcher=LiveFetcher(load_config())
    try:
        for i,row in enumerate(records):
            f=out/'articles'/(row['id']+'.json')
            if f.exists():continue
            try:
                raw=fetcher.page(row['canonical_url']) or b''
                if isinstance(raw,str):raw=raw.encode()
                (out/'articles'/(row['id']+'.html')).write_bytes(raw)
                article=read_article(raw,row['canonical_url']);parser=Media(row['canonical_url']);parser.feed(raw.decode('utf-8','replace'))
                result={**row,'evidence':article,'page_dates':parser.dates,'video_candidates':parser.clips,'fetched_at':datetime.now(timezone.utc).isoformat(),'source_accessible':bool(raw),'footage_review':'pending'}
            except Exception as e:result={**row,'source_accessible':False,'error':type(e).__name__,'video_candidates':[]}
            f.write_text(json.dumps(result,indent=2,ensure_ascii=False));print(json.dumps({'done':i+1,'total':len(records),'id':row['id'],'words':result.get('evidence',{}).get('words',0),'video_candidates':len(result['video_candidates'])}),flush=True)
    finally:fetcher.close();con.close()
    print('SOURCE COLLECTION COMPLETE',flush=True)

def supporting_media(plan,output):
    """Follow source-linked official product pages for footage, not news selection."""
    out=Path(output)/'supporting-media';out.mkdir(parents=True,exist_ok=True)
    jobs=json.loads(Path(plan).read_text());fetcher=LiveFetcher(load_config())
    try:
        for job in jobs:
            ident=job['article_id'];results=[]
            for index,url in enumerate(job['pages']):
                raw=fetcher.page(url,max_bytes=4*1024*1024) or b'';raw=raw.encode() if isinstance(raw,str) else raw
                (out/f'{ident}-{index}.html').write_bytes(raw)
                text=unescape(raw.decode('utf-8','replace')).replace('\\/','/')
                parser=Media(url);parser.feed(text)
                for value in re.findall(r'(?:https?://|/)[^\s"\'<>]+?\.(?:mp4|webm|m3u8)(?:\?[^\s"\'<>]*)?',text,re.I):parser.add(value,'page_media_asset')
                results.append({'page':url,'source_accessible':bool(raw),'media_candidates':parser.clips})
            (out/f'{ident}.json').write_text(json.dumps({'article_id':ident,'provenance':job.get('provenance'),'purpose':'supporting footage; does not establish news date or a current event','pages':results},indent=2))
            print(json.dumps({'article_id':ident,'discovered':sum(len(x['media_candidates']) for x in results)}),flush=True)
    finally:fetcher.close()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--issue',required=True);p.add_argument('--output',required=True);p.add_argument('--limit',type=int,default=120);p.add_argument('--category',action='append');p.add_argument('--media-plan');a=p.parse_args();datetime.strptime(a.issue,'%Y-%m-%d')
    if a.media_plan:supporting_media(a.media_plan,a.output)
    else:collect(a.issue,a.output,a.limit,a.category)
