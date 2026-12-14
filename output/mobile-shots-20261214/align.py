from pathlib import Path
import json,time,re,difflib
from faster_whisper import WhisperModel
P=Path(__file__).resolve().parent
model=WhisperModel('base',device='cpu',compute_type='int8',local_files_only=True,cpu_threads=2)
for j in json.loads((P/'jobs.json').read_text()):
 file=P/'audio'/f"{j['slug']}.wav"
 while not file.exists():time.sleep(5)
 time.sleep(.3)
 segments,_=model.transcribe(str(file),word_timestamps=True,language='en',beam_size=5,condition_on_previous_text=False)
 words=[dict(word=w.word.strip(),start=w.start,end=w.end) for s in segments for w in s.words]
 norm=lambda w:re.sub('[^a-z0-9]','',w.lower())
 matcher=difflib.SequenceMatcher(None,[norm(w) for w in j['text'].split()],[norm(w['word']) for w in words],autojunk=False)
 result=dict(script=j['text'],agreement=matcher.ratio(),words=words)
 (P/'audio'/f"{j['slug']}.json").write_text(json.dumps(result,indent=2))
 print(j['slug'],round(matcher.ratio(),3),flush=True)
