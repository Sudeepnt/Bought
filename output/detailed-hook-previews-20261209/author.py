from pathlib import Path
import json,shutil
r=Path(__file__).parent;S=[]
def add(id,title,dur,voice,lines,shots,source):
 d=dict(id=id,title=title,short=title,duration=dur,w=1920 if dur==30 else 1080,h=1080 if dur==30 else 1920,voice=voice,lines=lines,source_url=source,shots=[],theme='Copper / Motion' if dur==30 else 'Light / Matter',bg='#080c10',ink='#f4f0e6',accent='#ffae65' if dur==30 else '#88e8e0');t=0
 for length,kind,asset,headline,sub in shots:
  d['shots'].append(dict(start=t,end=round(t+length,3),kind=kind,asset=asset,headline=headline,sub=sub));t=round(t+length,3)
 assert t==dur;S.append(d)
add('01-motor-cinema-30s','What replaces the magnets?',30,'am_michael',[
'An electric motor without rare-earth magnets?',
'Oak Ridge and BorgWarner are developing one that also eliminates brushes, the contacts that wear out.',
'A rotary transformer sends power across a gap into the spinning rotor.',
'That powers its windings without a sliding connection.',
'The goal is fewer wear parts and less reliance on scarce materials.',
'This is still an engineering development. Manufacturing, cooling and durability will determine whether it reaches the road.'
],[(2.7,'car',None,'Lose the rare earths?','Representative concept car · illustration'),(3.4,'photo','motor-render','The hardware is real.','ORNL / BorgWarner · prototype photograph'),(3.2,'motor',None,'What changes inside?','Explanatory model · not an exact engineering drawing'),(3.6,'photo','motor-cad','A brushless design','BorgWarner · published 2025 CAD archive'),(3.3,'coupler',None,'Power across a gap.','Rotary transformer · conceptual cutaway'),(4.2,'photo','motor-comparison','Remove the wear parts.','BorgWarner · published design comparison'),(3.2,'windings',None,'Windings make the field.','Representative energized rotor'),(3.0,'testbench',None,'Now test durability.','Manufacturing and endurance remain the challenge'),(3.4,'drivetrain',None,'Can it reach the road?','Conceptual powertrain · not a production announcement')], 'https://www.ornl.gov/news/brushless-magnet-free-electric-motor-could-reduce-reliance-on-rare-earth-materials/')
add('02-atom-cinema-15s','A computer held by light',15,'bf_emma',[
'Lasers hold this computer\'s building blocks.',
'Atom Computing uses individual atoms as quantum bits.',
'It has raised three hundred fifty-five million dollars to expand production and deployment.',
'The challenge now: turning fragile quantum states into dependable computing.'
],[(2.7,'opticalbench',None,'Held by light.','Neutral-atom computing · explanatory model'),(3.1,'photo','atom-team','Individual atoms.','Atom Computing · company laboratory archive'),(2.7,'trap',None,'$355 million raised','Company announcement · 8 December'),(3.5,'photo','atom-engineer','Build. Deploy. Prove.','Atom Computing · optical engineering archive'),(3.0,'controlrack',None,'Dependability is the test.','Representative control electronics · illustration')], 'https://atom-computing.com/atom-computing-raises-355-million-series-d-at-a-6-billion-post-money-valuation-following-record-year-of-commercial-and-technical-milestones/')
(r/'stories.json').write_text(json.dumps(S,indent=2))
old=Path('output/short-revamp-20261209')
s=(old/'tts.py').read_text().replace('speed=1.04','speed=1.10');(r/'tts.py').write_text(s)
s=(old/'audio.py').read_text().replace('roots=[43,50,40,57,48,52]','roots=[45,54,40,57,48,52]').replace('[[0,7,12,10],[0,4,7,12]','[[0,12,7,15],[0,7,11,16]');(r/'audio.py').write_text(s)
s=(old/'render.cjs').read_text().replace('8986','8987');(r/'render.cjs').write_text(s)
for s in S:(r/s['id']).mkdir(exist_ok=True)
print([(s['id'],len(' '.join(s['lines']).split())) for s in S])
