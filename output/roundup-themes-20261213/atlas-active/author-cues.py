import json,re
from pathlib import Path
p=Path(__file__).parent;j=json.loads((p/'timeline.json').read_text());norm=lambda s:re.sub('[^a-z0-9]','',s.lower())
plans={
 'trade': [('Canada and India','Canada and India'),('conclude trade talks','finished talks on a trade deal'),('to cut or eliminate tariffs','cut or remove tariffs'),('on over 95% of trade,','on ninety-five percent of trade between them'),('Carney says','Mark Carney says')],
 'ev':[('in China','In China'),('Fully electric cars','fully electric cars'),('just outsold ICE cars','pulled ahead of petrol diesel and conventional hybrids combined'),('over 12 months','over twelve months')],
 'furiosa':[('Südkorea','In Seoul'),('angreifen will','trying to win AI customers'),('Nvidias KI-Dominanz','another option alongside Nvidia')],
 'openai':[('OpenAI','OpenAI'),('sets up','has set up'),('first mainland China subsidiary','first mainland Chinese company in Shanghai')],
 'nvidia':[('NVIDIA','Nvidia'),('Reflex 2','Reflex Two'),('Available Now','has released'),('with Frame Warp','Frame Warp')]
}
def anchor(s,phrase):
 words=[norm(w['word']) for w in s['words']];toks=[norm(x) for x in phrase.split()]
 for i in range(len(words)-len(toks)+1):
  if words[i:i+len(toks)]==toks:return s['words'][i]['start'],s['words'][i+len(toks)-1]['end']
 raise ValueError((s['slug'],phrase))
for s in j['chunks'][1:]:
 cues=[]
 for title,spoken in plans[s['slug']]:
  start,end=anchor(s,spoken);a=s['headline'].index(title);cues.append(dict(text=title,spoken=spoken,start=start,end=max(end,start+.22),first=a,last=a+len(title)))
 s['headline_cues']=cues
 pulses={'trade':['Canada','India','trade deal','ninety-five percent'], 'ev':['In China','forty-one percent','forty percent','Plug-in hybrids'],'furiosa':['In Seoul','Furiosa','less electricity','Samsung and LG','Nvidia'], 'openai':['OpenAI','mainland Chinese','Shanghai','supply chain','specialised parts'], 'nvidia':['Nvidia','Reflex Two','latest mouse movement','lower PC latency','Frame Warp']}
 s['map_pulses']=[dict(phrase=x,start=anchor(s,x)[0]) for x in pulses[s['slug']]]
 if s['slug']=='trade':s['link_start']=anchor(s,'trade deal')[0];s['link_label']='BILATERAL TRADE · SCHEMATIC LINK'
(p/'timeline.json').write_text(json.dumps(j,indent=2));(p/'animation-cues.json').write_text(json.dumps([dict(story=s['slug'],headlines=s['headline_cues'],map_pulses=s['map_pulses'],link_start=s.get('link_start')) for s in j['chunks'][1:]],indent=2))
