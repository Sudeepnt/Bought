from pathlib import Path
import json,shutil
r=Path(__file__).parent
S=[dict(id='01-firefox-3d',title='What the Firefox VPN switch covers',w=1920,h=1080,voice='am_michael',speed=1.0,target_wpm=142,accent='#6ec9ff',theme='Connection / Inside the phone',source_url='https://support.mozilla.org/en-US/kb/mobile-ios-vpn',report_url='https://www.macrumors.com/2026/12/08/firefox-iphone-vpn/',lines=[
'Switch on a VPN, then open a different app.',
'You might expect both connections to be covered.',
'Firefox\'s new free iPhone feature works differently.',
'Mozilla says it hides your internet address while you are browsing in Firefox.',
'You get five gigabytes a month, and you do not need an account.',
'But your other apps keep using their own connections.',
'So that switch gives you more private browsing inside Firefox.',
'Covering the whole phone takes a separate, device-wide VPN.'
],scenes=['phone-switch','phone-explode','browser-close','proxy-path','allowance','other-apps','browser-resolve','device-wide']),
dict(id='02-home-camera-3d',title='The camera that looks away when you get home',w=1080,h=1920,voice='bf_emma',speed=.9,target_wpm=128,accent='#edc392',theme='Home / Lens down',source_url='https://9to5mac.com/2026/12/08/lgs-new-apple-home-indoor-camera-does-something-clever-to-protect-your-privacy/',lines=[
'You are home. The lens turns away.',
'LG\'s indoor camera is designed to stop monitoring when the first household member returns.',
'Its lens physically tilts down, instead of continuing to face the room.',
'You can also tilt it yourself, or control the view in Apple\'s Home app.',
'The feature was announced in October; this week\'s report explains it.',
'The privacy action is visible: the camera that was watching the room is now looking down.'
],scenes=['camera-hero','room-arrival','camera-tilt','home-control','camera-detail','home-resolve'])]
for s in S:
 (r/s['id']).mkdir(exist_ok=True)
 s['duration']='natural, maximum 40 seconds';s['word_count']=len(' '.join(s['lines']).replace('-',' ').split())
(r/'stories.json').write_text(json.dumps(S,indent=2));(r/'scripts.txt').write_text('\n\n'.join(s['title']+'\n\n'+'\n'.join(s['lines']) for s in S))
# Reuse only local speech generation; the visual scenes and scripts are new.
p=Path('output/hook-voice-tests-20261209/tts.py').read_text();(r/'tts.py').write_text(p)
print([(s['id'],s['word_count'],round(s['word_count']/s['target_wpm']*60,1)) for s in S])
