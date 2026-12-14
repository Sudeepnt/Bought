import json,re
from pathlib import Path
p=Path(__file__).parent;j=json.loads((p/'timeline.json').read_text());norm=lambda s:re.sub('[^a-z0-9]','',s.lower())
plans={
 'ev':[('in China',"China's car market"),('Fully electric cars','fully electric cars'),('just outsold ICE cars','have pulled ahead of petrol diesel and conventional hybrids combined'),('over 12 months','Over a full year')],
 'furiosa':[('Südkorea','In Seoul'),('angreifen will','can do more work per watt'),('Nvidias KI-Dominanz',"next to Nvidia's")],
 'openai':[('OpenAI',"OpenAI's"),('sets up',"It's set up"),('first mainland China subsidiary','first mainland Chinese company')],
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
 pulses={'ev':["China's",'forty-one','forty percent','plug-in hybrids'],'furiosa':['In Seoul','Furiosa','more work per watt','Samsung and LG',"Nvidia's"], 'openai':["OpenAI's",'mainland Chinese','Shanghai','source parts','supply chain'], 'nvidia':['Nvidia','Reflex Two','latest mouse movement','lower PC latency','Frame Warp']}
 s['map_pulses']=[dict(phrase=x,start=anchor(s,x)[0]) for x in pulses[s['slug']]]
(p/'timeline.json').write_text(json.dumps(j,indent=2));(p/'animation-cues.json').write_text(json.dumps([dict(story=s['slug'],headlines=s['headline_cues'],map_pulses=s['map_pulses']) for s in j['chunks'][1:]],indent=2))
print('Updated all headline and map cues against the new words')
