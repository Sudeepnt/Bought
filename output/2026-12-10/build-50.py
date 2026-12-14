"""One-time editorial correction of the 10 December feed from collected source rows."""
import json
from pathlib import Path
from urllib.parse import urlparse, urlunparse

ROOT = Path(__file__).parent
rows = [json.loads(s) for s in (ROOT / 'candidates-400.jsonl').read_text().splitlines()]
feed = json.loads((ROOT / 'feed.json').read_text())

# Each pair is an independently written headline and source-grounded deck.
edits = {
 0: ('Chinese firms seek US access to Nvidia chips as export rules tighten', 'The Wall Street Journal reports that some Chinese companies are exploring rentals of US-based Nvidia hardware after Washington tightened remote-access rules.'),
 1: ('Auterion raises $150 million for autonomous systems', 'The drone software and avionics company secured a Valor Equity-led Series C at a reported $1.75 billion valuation.'),
 3: ('Australian data-centre group NextDC explores takeover interest', 'NextDC says it is talking to possible suitors as Goodman Group and Digital Realty lift their combined holding to 19.9%.'),
 4: ('Xage raises $65 million for industrial identity security', 'GI Partners led the Series C for a company that secures identities in critical environments.'),
 6: ('Nothing founder outlines a bigger push into AI wearables', 'Carl Pei says Nothing wants to move faster and is not yet an AI-native company in its own processes.'),
 7: ('Magic cuts staff as it pivots toward AI alignment research', 'The startup says it laid off about a third of its workforce and declined a $10 billion valuation while changing direction.'),
 8: ('Nscale pauses work on West Virginia AI campus', 'The company says construction at its planned Monarch campus, intended to support Anthropic, is paused while it addresses financing.'),
 9: ('OpenAI adds interventions for violence-related ChatGPT conversations', 'The company describes warnings, conversation endings and account restrictions among its responses to potentially harmful interactions.'),
 14: ('Amca raises $960 million to expand industrial engineering', 'Its Series C includes $660 million in equity and $300 million in debt financing, according to the company.'),
 23: ('One AI gateway sees open models dominate token traffic', 'LLM Gateway says open-weight models accounted for 70% of its tokens in November but only 18% of requests; its figures represent one service.'),
 24: ('SpaceX finance chief wants to keep ties with Tesla', 'Bret Johnsen says the companies benefit from their relationship even without a merger, according to Business Insider.'),
 30: ('Nvidia filing sets Jensen Huang salary at $1 a year', 'A delayed company filing describes a new pay structure and retention bonuses for other executives, The Guardian reports.'),
 31: ('Nscale and Anyscale end $1.65 billion acquisition plan', 'Anyscale says the parties ended their agreement; it plans to continue building a multi-cloud AI platform.'),
 36: ('AI-driven attacks hit unemployment systems in at least 17 US states', 'The Guardian reports on attacks against state benefit systems; the report does not establish that all claims succeeded.'),
 38: ('Samsung demonstrates AI features in everyday eyewear', 'A demonstration described by The Elec used a long press on the glasses to activate Google AI.'),
 42: ('OpenAI tests outbound calls by its Dots agents', 'A small test lets agents make calls on users’ behalf, Bloomberg reports; the agents disclose that they are AI.'),
 43: ('Adobe beats quarterly revenue estimates but outlook disappoints', 'Fourth-quarter revenue rose 11% to $6.87 billion, while its fiscal 2027 sales forecast missed estimates.'),
 45: ('Broadcom reports a sharp rise in AI-chip revenue', 'The chipmaker says fourth-quarter sales reached $35.4 billion and AI-chip revenue rose to $22.3 billion.'),
 46: ('World Mechanics launches with $30 million for robotics AI research', 'The new lab aims to understand how generative AI represents the physical world inside neural networks.'),
 50: ('Mazda and OpenAI test AI agents in automotive design', 'Their research explores using simulation to assess crash components and aerodynamics; these are design experiments.'),
 52: ('Brain Co. raises $150 million for enterprise AI tools', 'The company, which works with insurers, finance and real estate firms, reached a reported $1 billion valuation.'),
 55: ('More Americans expect AI to harm the environment, Pew finds', 'In a Pew survey, 52% expected a negative environmental impact over 20 years, up from 25% in 2024.'),
 56: ('MIT Technology Review checks the AI 2027 forecast', 'The publication revisits the influential 2025 forecast and examines which predictions have held up so far.'),
 57: ('Google expands Gemini agent for Workspace users', 'Google Cloud is rolling out its business agent globally and introducing customizable recurring-task agents called minis.'),
 58: ('Amazon Bee Eclipse review finds a useful but limited AI notetaker', 'Bloomberg says the $100 device offers advice from conversations but cannot save original audio under its privacy design.'),
 60: ('Megaspeed denies accused chip-diversion figure worked for it', 'The company says Shuwei Shao was never an employee or authorized representative; US prosecutors have accused him of diverting Nvidia servers.'),
 62: ('Giga Energy raises $465 million for modular data centres', 'The former bitcoin miner secured a Series B that includes $155 million in equity, Bloomberg reports.'),
 63: ('ASML warns US chip-equipment curbs could backfire', 'Its finance chief says proposed MATCH Act restrictions could ripple through the industry and help China develop domestic equipment.'),
 64: ('Exa raises $500 million for AI-agent search', 'Menlo Ventures led the Series D at a reported $7 billion valuation, Fortune says.'),
 65: ('Apple contests EU App Store fine in court', 'Apple challenged the roughly $2 billion music-streaming antitrust penalty before the EU General Court.'),
 66: ('Reflection Robotics targets rapid training for electronics assembly', 'The company is developing a model intended to learn precise manufacturing tasks from limited examples.'),
 68: ('Meta loses EU challenge over ad-data privacy order', 'The EU General Court upheld an order restricting some personal data used to target Facebook and Instagram ads.'),
 73: ('Chinese fusion company reports plasma held for more than three hours', 'The company reports a plasma-duration result of 11,339 seconds; the result does not mean the reactor produced net power.'),
 154: ('US derivatives regulator plans sole-source Claude purchase', 'The CFTC says it intends to buy Claude for Government through Carahsoft without an open competition, according to a federal procurement notice.'),
 106: ('US House passes a bill to restrict officials’ stock purchases', 'The House approved the Stop Insider Trading Act 296–126; the Senate had not acted on it at publication time.'),
 107: ('Study links Memphis AI data-centre turbines to higher NOx emissions', 'A study reported by The New York Times measured pollution from gas turbines powering SpaceXSI’s Colossus 2; the company says it is moving toward cleaner power.'),
 109: ('Rapidus and Nvidia plan AI-assisted chip-factory design', 'The Japanese chipmaker says its Rapidus Dream initiative will use AI and digital twins to speed advanced chip production.'),
 115: ('US House passes proposed ban on Chinese connected vehicles', 'The House approved the Connected Vehicle Security Act; it is not law and would need Senate approval.'),
 123: ('Google spotlights AI projects for climate and nature', 'Organizations in Google’s AI Planet Accelerator presented work applying AI to environmental challenges.'),
 125: ('Anthropic adds a shared Explore page for Claude artifacts', 'Team and Enterprise users can browse colleagues’ shared artifacts; Anthropic also opened a public Explore page in beta.'),
}
assert len(edits) == 40
existing = {x['id'] for slot in ('prime','cards','glance') for x in feed[slot]}
by_domain = {'wsj.com':'The Wall Street Journal','ft.com':'Financial Times','bloomberg.com':'Bloomberg','axios.com':'Axios','techcrunch.com':'TechCrunch','businessinsider.com':'Business Insider','cnbc.com':'CNBC','tectonicdefense.com':'Amca','llmgateway.io':'LLM Gateway','theguardian.com':'The Guardian','anyscale.com':'Anyscale','thelec.net':'The Elec','openai.com':'OpenAI','fortune.com':'Fortune','pewresearch.org':'Pew Research Center','technologyreview.com':'MIT Technology Review','reuters.com':'Reuters','apnews.com':'Associated Press','abcnews.com':'Associated Press','techstrong.ai':'Techstrong AI','asia.nikkei.com':'Nikkei Asia','moolenaar.house.gov':'US House of Representatives','blog.google':'Google','claude.com':'Anthropic','fedscoop.com':'FedScoop'}
section = {'AI':'AI','Technology':'Technology','Tech business':'Business','Founders & startups':'Founders','Product launches':'Launches','Tech geopolitics':'Geopolitics'}
extra = []
for rank,(n,(headline,dek)) in enumerate(edits.items(),start=11):
    row=rows[n]
    assert row['id'] not in existing, n
    url=row['canonical_url'].split('?')[0]
    if n==73: url='https://fusionindustry.jp/en/read/energy-singularity-hh70-11339-seconds-plasma-20261208'
    if n==106: url='https://apnews.com/article/0f800dc2e57cda07fa98c65b73d61bdb'
    domain=urlparse(url).netloc.removeprefix('www.')
    source=by_domain.get(domain,row['source'])
    image=row.get('image_url')
    if n in (73,115): image=None # aggregator image and congressional seal are not event photos
    item={'id':row['id'],'headline':headline,'summary':dek,'source':source,'category':row['category'],
          'link':url,'image_url':image,'image_credit':source if image else None,'published_at':row['published_at'],
          'editor':{'section':section.get(row['category'],'Technology'),'front':'section','rank':rank,'kick':'',
                    't':headline,'dek':dek,'gist':[],'body':[],'why':''}}
    extra.append(item)
feed['prime'] += extra[:20]
feed['cards'] += extra[20:]
feed['glance'] = feed['prime'][:10]
feed['slots']={'prime':25,'cards':25,'glance':10}
assert len({x['id'] for slot in ('prime','cards','glance') for x in feed[slot]})==50
(ROOT/'feed-50.json').write_text(json.dumps(feed,ensure_ascii=False,indent=2)+'\n')
print('50 stories:',len(feed['prime']),len(feed['cards']),'source pictures',sum(bool(x.get('image_url')) for x in extra))
