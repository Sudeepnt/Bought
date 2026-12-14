from pathlib import Path
import json
r=Path(__file__).parent
S=[dict(id='01-scenario-male',label='1 · Scenario / male',voice='am_michael',speed=.99,lines=['A job offer arrives on WhatsApp.','The next message asks for two hundred dollars.','WhatsApp uses this example to explain the suspicious chats its new scam warning can flag.']),dict(id='02-direct-female',label='2 · Direct / female, slower',voice='bf_emma',speed=.88,lines=['The job offer comes with a two-hundred-dollar fee.','WhatsApp shows this message as an example of a scam pattern its new optional warning is meant to flag.']),dict(id='03-conversational-female',label='3 · Conversational / female, slower',voice='af_heart',speed=.87,lines=['Someone offers you a job, then asks you to pay first.','WhatsApp\'s new optional scam warning is meant to put a pause between a suspicious message and your reply.'])]
(r/'stories.json').write_text(json.dumps(S,indent=2))
for s in S:(r/s['id']).mkdir(exist_ok=True)
