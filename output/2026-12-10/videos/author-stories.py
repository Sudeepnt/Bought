"""Editorial narration and visual assignments for the private 10 December issue."""
import json
from pathlib import Path

root = Path(__file__).resolve().parent
draft = json.loads((root.parent / 'editorial-draft.json').read_text())
by_id = {s['id']: s for s in draft['stories']}

specs = [
 ('0375c3d017bc3142', 'A car that still needs you', ['car','road','sensor'], 'motion', [
  'A Rivian can now plan a route through city streets, but the driver still has a job. Eyes stay on the road.',
  'The company says early access to its Point to Point assisted driving begins next week in selected markets. A wider release is expected in mid twenty twenty-seven.',
  'On eligible R1 and R2 vehicles, the feature can steer, accelerate, brake, and handle lights and intersections on the way to a destination.',
  'It is hands free, not driverless. Rivian says the human behind the wheel must supervise throughout the trip.',
  'The company trains its driving model with camera and radar data collected from its vehicle fleet. It has not said that the new rollout removes the need for supervision.',
  'Rivian also showed D2, a separate vehicle planned for driverless rides through Uber in twenty twenty-eight. That is a future plan, not next week’s product.',
  'So the immediate change is a supervised route feature. The bigger leap, a car with nobody driving, remains years away and still must be delivered.'
 ]),
 ('ae39e5ceab3025dd', 'The Ubisoft financing deal', ['game','contract','valuation'], 'market', [
  'Ubisoft has agreed to a new investment from Tencent, but the money is not in the bank yet.',
  'The companies signed a binding deal for four hundred forty-eight million euros, aimed at supporting game development and easing upcoming debt pressures.',
  'The proposed funding has three parts. Tencent would buy one hundred seventy-five million euros of new shares in Vantage Studios.',
  'It would also buy one hundred seventy-five million euros of Vantage convertible bonds, plus ninety-eight million euros of bonds issued by Ubisoft itself.',
  'Vantage houses some of Ubisoft’s major game brands. The financing is meant to give the group more room to deliver its coming releases.',
  'The agreement still needs regulatory review. Ubisoft expects closing in the coming months, so an announcement today does not mean all three tranches have been paid. Vantage shares are priced against a three-point-eight-billion-euro pre-money valuation.',
  'For players, the promised outcome is a stronger production pipeline. For the company, the immediate fact is a financing agreement awaiting completion.'
 ]),
 ('33956c8b72114a89', 'An IIS patch race', ['router','security','database'], 'breach', [
  'A newly disclosed Microsoft web-server flaw was being exploited within a day, leaving administrators little time to patch.',
  'The vulnerability is in Internet Information Services, or IIS. It can allow an attacker to run code with the permissions of an affected application.',
  'Huntress told Cybersecurity Dive it had seen more than four hundred exploited servers across two hundred organizations. Those are the figures in the linked report.',
  'Researchers also warned that attackers were trying to steal ASP dot NET secrets. Those keys can help an intruder hide later activity.',
  'This is not a claim that every IIS server is compromised. It is evidence of active attacks against systems still exposed to the flaw. The vulnerability carries a critical nine-point-eight severity score.',
  'Microsoft issued a patch and told customers running affected self-hosted services to apply updates and restart servers promptly.',
  'The practical sequence is clear: identify exposed servers, install the fix, restart, and investigate systems that may already have been reached.'
 ]),
 ('fbcff0a31a573beb', 'Odoo’s ten-billion mark', ['windowstack','filetree','handshake'], 'market', [
  'A sale of existing Odoo shares has put a ten-billion-euro price tag on the Belgian business-software company.',
  'General Atlantic and Summit Partners are investing three hundred million euros in the secondary transaction, according to Tech dot EU.',
  'Secondary matters here. The transaction lets existing holders sell shares; it is not three hundred million euros of new operating cash going into Odoo.',
  'The valuation rises from a reported seven billion euros in January. The deal is expected to close in the first quarter of next year.',
  'Odoo’s software connects accounting, sales, inventory, manufacturing, online commerce and other everyday business work in one platform.',
  'Its founder Fabien Pinckaers still holds a majority of the company’s share capital, the report says. The company employs about seven thousand people and sells both open-source and subscription software.',
  'The milestone shows how investors are pricing a large software platform. It does not itself measure new customers, profits, or the success of Odoo’s AI plans.'
 ]),
 ('daf1d7ce4eb859c6', 'Britain’s cyber basics', ['council','network','controls'], 'breach', [
  'Britain has unveiled a national cyber plan with a blunt message: many organizations still miss basic defenses.',
  'The government wants businesses and public institutions to use established controls, rehearse recovery, and sign up for the National Cyber Security Centre’s Early Warning service.',
  'The Record reports that the plan sets out voluntary steps for much of society, while ministers say they may intervene further if resilience stays weak.',
  'It also describes national defenses, including a vulnerability centre and an AI-driven Cyber Shield.',
  'Some of the spending cited with the announcement had already been committed. It would be misleading to present every pound as new money.',
  'The plan does not impose sweeping new legal duties on every organization today. It does ask boards and suppliers to treat cyber risk as routine work. Larger businesses are urged to make the risk a board-level priority.',
  'The test is whether those familiar controls reach organizations that have not adopted them, before the next attack exposes the gap.'
 ]),
 ('2f162acc9687e13f', 'WhatsApp’s AI gate', ['phone','scales','handshake'], 'signal', [
  'The United Kingdom is investigating whether Meta can keep rival AI assistants away from WhatsApp while its own assistant reaches users there.',
  'The competition regulator says it is considering temporary measures that would restore earlier access terms for competing agents during its investigation.',
  'Its concern follows Meta’s launch of Muse in the United Kingdom and changes to access through the WhatsApp Business API.',
  'Meta disputes the case. It says Muse does not use that API and argues the regulator misunderstands how chatbots reach people.',
  'The regulator must first assess Meta’s market position, then decide whether the conduct breaks competition law. It has not made that finding. The proposed interim measures would apply while that full process continues.',
  'For rival developers, the near-term question is whether they can return to the platform while the case runs.',
  'For users, the outcome could affect which assistants appear in a familiar messaging app. For now, this is an investigation, not a verdict.'
 ]),
 ('ab6d0f7efd4221eb', 'A market says it is speech', ['chart','scales','contract'], 'signal', [
  'Polymarket has asked a court to stop Utah from treating its US prediction exchange as something the state can ban under gambling rules.',
  'The company argues that market probabilities express what participants believe about public events, and that this information deserves First Amendment protection.',
  'Utah has pushed back against prediction-market operators under its gambling restrictions. Polymarket’s new lawsuit puts those competing views before a judge. The state has also pursued another operator, Kalshi, in a separate case.',
  'The company describes itself as a publisher and a marketplace of ideas. Those are its legal claims, not findings the court has accepted.',
  'The suit focuses on Polymarket US, its newer federally regulated exchange, rather than the original global platform.',
  'A decision could clarify how speech protections interact with state gambling law for event contracts.',
  'Today’s development is the filing itself. The court has not ruled that the exchange is protected speech or that Utah’s restrictions are invalid.'
 ]),
 ('0eeb31ffd3474741', 'AI enters trial paperwork', ['lab','trial','proofgraph'], 'lab', [
  'A new drug does not reach patients just because a molecule looks promising. Clinical trials and regulatory review take years of careful evidence work.',
  'Valkai says its AI agents can help teams analyze trial data and prepare filings. Its focus is the development process, not discovering molecules.',
  'Forbes reports that the young startup has raised two hundred fifty million dollars from Sequoia, Andreessen Horowitz and Index Ventures.',
  'The investment values the company at one and a half billion dollars. Valkai says it has customers including large drug and medical-device companies.',
  'Its founder says the agents are chained together and evaluated independently, but also recommends that customers check their work. The company says those agents handle different pieces of a trial or regulatory workflow.',
  'That human review matters: a filing can affect trial decisions, and an AI-generated answer is not evidence by itself.',
  'The funding shows investor interest in speeding paperwork. It does not yet prove that a medicine has reached patients faster or more safely.'
 ]),
 ('d22663ac1cac9799', 'Fresh money for Navi', ['datacards','database','valuation'], 'market', [
  'Navi has raised another one hundred million dollars as it tries to expand financial services from one digital platform.',
  'Elevation Capital led the Series B round with Prosus. The new money follows a separate one hundred million dollar Prosus investment in August.',
  'Founded by Sachin Bansal, Navi operates lending, insurance, mutual funds and UPI payments in India.',
  'Entrackr reports that its payment app handled more than one hundred ten crore monthly transactions in September. That is the company’s stated figure.',
  'The report also describes rising profit at its lending arm, based on unaudited results for the quarter ended September. Navi says its payment volume more than doubled from a year earlier.',
  'Funding can help Navi build products and reach more customers, but it says little by itself about loan quality or long-term returns.',
  'The original story was published on December eighth. Its later appearance in an aggregator is not a new funding announcement.'
 ]),
 ('1a5cee8a505d04c2', 'Intelligence and AI rivalry', ['research','security','contract'], 'signal', [
  'China has objected to a report that US intelligence officials brief American AI companies on Chinese AI work.',
  'The Washington Post cited current and former officials in describing those briefings. Euronews reported Beijing’s response on December ninth.',
  'A Chinese foreign-ministry spokesperson said the report raised serious concern and accused US agencies of distorting competition.',
  'Those accusations are China’s stated position. The available reporting does not establish that foreign trade secrets were handed to companies.',
  'The account matters because national-security analysis and commercial advantage can become difficult to separate in a race to build advanced AI. The Post described the reported briefings as a break with a long-standing policy.',
  'US AI companies have also made their own allegations about technology misuse by Chinese rivals. Those are separate claims, not proof of this reported briefing practice.',
  'What is clear today is the public dispute. The precise content of the reported intelligence briefings remains undisclosed.'
 ])
]

stories=[]
labels={
 '0375c3d017bc3142':{'car':['Supervised Rivian feature · representative car'],'road':['Lights and intersections · illustration'],'sensor':['Fleet camera and radar data']},
 'ae39e5ceab3025dd':{'game':['Ubisoft game development · illustration'],'contract':['Binding agreement · closing pending']},
 '33956c8b72114a89':{'router':['Exposed web-server path'],'security':['Patch the vulnerability'],'database':['Application secrets · illustration']},
 'fbcff0a31a573beb':{'windowstack':['Sales','Inventory','Accounting'],'filetree':['Business modules','Connected workflows','Odoo platform'],'handshake':['Existing holders','Secondary buyers']},
 'daf1d7ce4eb859c6':{'council':['National Cyber Action Plan'],'network':['Organizations','Early Warning','National defenses'],'controls':['Basic security controls']},
 '2f162acc9687e13f':{'phone':['WhatsApp access · illustration'],'scales':['Rival access','Meta response'],'handshake':['Existing API access','Interim measures']},
 'ab6d0f7efd4221eb':{'chart':['Market probabilities · illustration'],'scales':['Speech claim','Gambling rules'],'contract':['Court filing · Utah']},
 '0eeb31ffd3474741':{'lab':['Drug development work'],'trial':['Trial data','Regulatory filing','Human review'],'proofgraph':['Evidence checks · illustration']},
 'd22663ac1cac9799':{'datacards':['Lending','Insurance','UPI payments'],'database':['Navi platform · illustration']},
 '1a5cee8a505d04c2':{'research':['Reported briefings'],'security':['National security boundary'],'contract':['Post report · claims attributed']}
}
for index,(uid,short,worlds,music,lines) in enumerate(specs):
    s=by_id[uid]
    channel='newspaper' if uid in draft['landscape_story_ids'] else 'clips'
    stories.append(dict(id=index,uid=uid,short=short,t=short,cat=s['section'],channel=channel,
        format='16x9' if channel=='newspaper' else '9x16',voice='bf_emma',voice_speed=1.12,
        lines=lines,worlds=worlds,music={'motion':'foundry','market':'signal','lab':'foundry'}.get(music,music),source_name=s['source_url'].split('/')[2],
        src=[s['title'],s['source_url']],
        source_caption=('CIA headquarters · archive photograph; not a briefing image' if uid=='1a5cee8a505d04c2' else
                        'Server racks · archive photograph; not the affected systems' if uid=='33956c8b72114a89' else
                        'Valkai founders Vignesh Rajendran and Steven Takeshita' if uid=='0eeb31ffd3474741' else
                        'Navi founder Sachin Bansal · archive graphic' if uid=='d22663ac1cac9799' else s['title']),
        image_credit=('Carol M. Highsmith / Library of Congress · public domain' if uid=='1a5cee8a505d04c2' else
                      'Wikimedia Commons / public domain · archive' if uid=='33956c8b72114a89' else
                      'Valkai via Forbes / Yahoo Finance' if uid=='0eeb31ffd3474741' else
                      'Source: '+s['source_url'].split('/')[2]),image_fit='contain' if uid=='0eeb31ffd3474741' else 'cover',
        image_position='50% 0%' if uid=='ae39e5ceab3025dd' else '76% 35%' if uid=='d22663ac1cac9799' else '50% 30%',
        image_scale=1.0 if uid in {'ae39e5ceab3025dd','0eeb31ffd3474741'} else 1.10,
        photo_assets=['rivian-p2p','rivian-d2',uid] if uid=='0375c3d017bc3142' else [uid],
        scene_labels=labels[uid],scene_data=(
            {'values':[175,175,98],'value_labels':['Vantage shares','Vantage bonds','Ubisoft bonds']}
            if uid=='ae39e5ceab3025dd' else
            {'values':[100,100],'value_labels':['August round · $100M','Latest round · $100M']}
            if uid=='d22663ac1cac9799' else {}),facts=[]))
    words=sum(len(x.split()) for x in lines)
    print(uid,short,channel,words)
    (root/uid/'audio').mkdir(parents=True,exist_ok=True)
(root/'stories.json').write_text(json.dumps(stories,indent=2,ensure_ascii=False)+'\n')
(root/'tts-jobs.json').write_text(json.dumps([
    {'text':line,'out':str(root/s['uid']/'audio'/f'line-{i:02d}.wav'),'voice':s['voice'],'speed':s['voice_speed']}
    for s in stories for i,line in enumerate(s['lines'])],indent=2,ensure_ascii=False)+'\n')
(root/'edition-meta.json').write_text(json.dumps({'issue':'2026-12-10','revision':'private-v1','newspaper':5,'clips':5},indent=2)+'\n')
