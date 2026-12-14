from faster_whisper import WhisperModel
import json,pathlib
model=WhisperModel('base',device='cpu',compute_type='int8',local_files_only=True,cpu_threads=1)
for n in sum(json.load(open('groups.json')),[]):
 path=pathlib.Path(f'audio/{n}.wav')
 if path.with_suffix(".asr").exists() and path.with_suffix(".asr").stat().st_size>50:continue
 seg,_=model.transcribe(str(path),language='en',beam_size=5,word_timestamps=True,condition_on_previous_text=False)
 words=[dict(word=x.word.strip(),start=x.start,end=x.end) for z in seg for x in z.words]
 path.with_suffix('.asr').write_text(json.dumps(words))
 print(n,' '.join(w['word'] for w in words[:10]),flush=True)
