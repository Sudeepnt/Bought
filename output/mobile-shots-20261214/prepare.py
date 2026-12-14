from pathlib import Path
import json
P=Path(__file__).resolve().parent
ROOT=P.parents[1]
page=json.loads((P.parent/'three-roundups/original.json').read_text())
# Editorial ranking made for this archive preview, independently of page layout.
rank=[44,4,2,7,32,34,45,8,30,11,19,35,42,0,49,33,24,36,21,3,27,13,16,40,39,31,15,26,12,9,23,41,43,37,47,48,29,6,22,14,1,46,38,20,5,10,17,25,28,18]
scripts={
2:"Attackers are exploiting a critical Microsoft server flaw. Huntress counted more than four hundred affected servers. Disclosure has already turned into attacks.",
0:"Rivian is preparing a hands-free driving trial. Drivers still have to watch the road. This is supervised assistance, even when the car handles turns.",
8:"OpenAI is adding warnings and account restrictions for potentially violent ChatGPT conversations. The company is describing its safeguards, rather than promising they catch everything.",
19:"Google is expanding its Gemini business agent worldwide. Workspace users will also get customizable agents for recurring tasks, potentially cutting repetitive office work.",
13:"OpenAI is testing agents that make phone calls for users. Bloomberg says the test is small, and the agents tell people they're AI.",
24:"Rapidus and Nvidia plan to use AI and digital twins in chip-factory design. The Japanese chipmaker wants to speed production of advanced chips.",
15:"Mazda and OpenAI are testing agents in car design. They're exploring crash components and aerodynamics through simulation. These are research experiments.",
26:"Anthropic has added an Explore page for shared Claude artifacts. Teams can browse colleagues' work, while a separate public page is in beta.",
12:"Samsung has demonstrated Google AI in everyday eyewear. The Elec describes activation through a long press on the glasses. It's a demonstration.",
9:"Open models carried seventy percent of November tokens on LLM Gateway. They represented eighteen percent of requests. That's one service's traffic.",
7:"Nscale has paused its planned West Virginia AI campus while it addresses financing. The project was intended to support Anthropic. Funding can delay computing capacity.",
32:"Nscale and Anyscale have ended their proposed one-point-six-five-billion-dollar acquisition. Anyscale says it will keep building its multi-cloud AI platform independently.",
34:"Broadcom reports sharply higher AI-chip revenue. It puts quarterly AI sales at twenty-two-point-three billion dollars. The figures show the scale of demand.",
33:"Adobe beat quarterly revenue estimates, with sales up eleven percent. Its next-year forecast disappointed. Investors are weighing future growth alongside the latest results.",
3:"Odoo reached a ten-billion-euro valuation in a secondary share sale. Existing investors are buying shares. The transaction was still awaiting completion.",
21:"Exa has raised five hundred million dollars for search built for AI agents. Fortune reports a seven-billion-dollar valuation. Investors are betting on agent infrastructure.",
16:"Brain Company has raised a hundred and fifty million dollars for enterprise AI. Its reported valuation reached a billion dollars, with customers across several industries.",
40:"Giga Energy has raised four hundred and sixty-five million dollars for modular data centres. Bloomberg says that includes a hundred and fifty-five million in equity.",
39:"Amca announced nine hundred and sixty million dollars in financing for industrial engineering. The total includes debt as well as equity.",
31:"Australian data-centre operator NextDC is talking to potential buyers. Two property groups have increased their combined holding to nineteen-point-nine percent. Talks are still underway.",
44:"The US House has passed a proposed ban on Chinese connected vehicles. Senate approval is still needed. The vote has not made it law.",
4:"Chinese companies are exploring access to US-based Nvidia chips through rentals, the Wall Street Journal reports. Washington has tightened the rules on remote access.",
45:"Britain is investigating Meta's limits on rival AI assistants in WhatsApp. Regulators are considering temporary access. They have made no finding of wrongdoing.",
35:"Apple is challenging the EU's roughly two-billion-dollar App Store fine in court. The dispute concerns music-streaming competition. The appeal keeps the regulatory fight alive.",
42:"Meta has lost an EU court challenge over an ad-data privacy order. Restrictions on some personal data used for targeted ads remain in place.",
49:"China has objected to reported CIA briefings for American AI companies. The report says intelligence officials shared analysis of China's AI work.",
36:"The US House passed restrictions on officials buying stocks, by two hundred and ninety-six votes to a hundred and twenty-six. The Senate had not acted.",
11:"The Guardian reports AI-driven attacks against unemployment systems in at least seventeen US states. The report doesn't establish that every fraudulent claim succeeded.",
30:"A study links gas turbines at a Memphis AI data centre to higher nitrogen-oxide emissions. The company says it's moving toward cleaner power.",
27:"Britain's new cyber plan asks organizations to adopt established safeguards. The government is considering further rules if resilience stays weak. Basic defenses remain central."
}
groups=[
dict(title='Tech & AI',ids=[2,0,8,19,13,24,15,26,12,9]),
dict(title='Business & the Economy',ids=[7,32,34,33,3,21,16,40,39,31]),
dict(title='Geopolitics & Policy',ids=[44,4,45,35,42,49,36,11,30,27])]
assert set(sum([g['ids'] for g in groups],[]))==set(rank[:30])
reasons={}
for i in rank:
 s=page['stories'][i]
 reasons[i]=('Direct security, policy or environmental consequences' if i in [44,4,2,45,30,11,35,42,49,36,27] else
 'Material financing, revenue or infrastructure change' if i in [7,32,34,33,21,3,16,40,39,31] else
 'Broad user reach or change in technology capability' if i in rank[:30] else 'Narrower audience or earlier-stage finding within this archive pool')
(P/'ranking.json').write_text(json.dumps(dict(created_for='14 December 2026 local archive review',method='AI editorial judgment of impact, breadth, immediacy and evidence, applied to the preserved 50-article archive before grouping',source_issue=page['issue'],stories=[dict(rank=n+1,id=page['stories'][i]['uid'],title=page['stories'][i]['t'],reason=reasons[i],selected=n<30) for n,i in enumerate(rank)]),indent=2))
(P/'groups.json').write_text(json.dumps(groups,indent=2))
jobs=[dict(slug='intro',text="Here's what happened in the last 24 hours in tech and geopolitics.")]
for i in rank[:30]:jobs.append(dict(slug=str(i),text=scripts[i],uid=page['stories'][i]['uid'],source=page['stories'][i]['src']))
(P/'jobs.json').write_text(json.dumps(jobs,indent=2))
(P/'script.txt').write_text('\n\n'.join(j['slug']+'\n'+j['text'] for j in jobs))
(P/'original.json').write_text(json.dumps(page,indent=1))
