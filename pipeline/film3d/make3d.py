"""Make the 3D films. Usage: make3d.py [--stills] [--only 16|9] id-prefix ...   (run with the Kokoro environment's python)"""
import dataclasses, json, os, re, subprocess, sys, time, wave
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent; REPO = HERE.parents[1]
sys.path.insert(0, str(REPO)); sys.path.insert(0, str(HERE))
from pipeline.config import load_config
from pipeline.explainer import voice as V
import sfx, score as SC, page
from stories3d import STORIES

for k, v in dict(GAP=0.40, LEAD=0.6, TAIL=0.6, FIRST_LEAD=1.2, END_CARD=5.0).items(): setattr(V, k, v)
cfg = dataclasses.replace(load_config(None), tts_speed=1.03)
paper = json.loads((HERE / "paper.json").read_text())
SR = 44100
GL_ARGS = ["--use-angle=metal", "--ignore-gpu-blocklist"] if sys.platform == "darwin" else ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
OUT = Path(os.environ.get("FILM3D_OUT", HERE / "out"))
SND = dict(stamp=dict(sec=0.55, db=-21), beep=dict(sec=0.5, db=-25), alert=dict(sec=1.2, db=-24), ticks=dict(sec=1.0, db=-26), servo=dict(sec=0.9, db=-27),
           whoosh=dict(sec=0.9, db=-26), laser=dict(sec=0.9, db=-25), debris=dict(sec=1.0, db=-26))
norm = lambda w: re.sub(r"[^a-z0-9]", "", w.lower())

def narrations(sid):
    st = next(s for s in paper["stories"] if s["id"].startswith(sid))
    return st["id"], st["t"], [sc["narration"] for sc in st["video"]["scenes"] if sc.get("narration")]

def build(S, only=None, stills=False, lines=None):
    if lines is None: sid, title, lines = narrations(S["id"])
    assert len(lines) == len(S["scenes"]), (S["id"], len(lines), len(S["scenes"]))
    out = OUT / S["id"]; work = out / "work"; out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    plan = {"scenes": [{"template": "x", "narration": l} for l in lines] + [{"template": "end_card"}]}
    voiced = V.make_voice(plan, work, cfg, "bf_emma+af_nova"); dur, TM = voiced["duration"], voiced["timing"]
    words = sfx.word_times(work / "voice.wav", voiced["cues"])
    rng = np.random.default_rng(7); meta = json.loads((HERE / "sfx/meta.json").read_text()) if (HERE / "sfx/meta.json").exists() else {}; fx = np.zeros((2, int(dur * SR))); log = []
    def put(sound, at, pan=0.0, **o):
        x = sfx.clip(sound, {**SND.get(sound, {}), **o}, meta, rng); x = x * np.array([[1 - max(0, pan)], [1 + min(0, pan)]]); i = int(max(0, at) * SR); n = min(x.shape[1], fx.shape[1] - i)
        if n > 0: fx[:, i:i + n] += x[:, :n]
    for i, sc in enumerate(S["scenes"]):
        a, b = TM[i]["start"], TM[i]["end"]
        if i: put("whoosh", a - 0.12, sec=0.7, db=-31)
        for item in sc.get("fx", []):
            word, sound = item[0], item[1]; hits = [w for w in words if w["w"] == norm(word) and a - 0.05 <= w["start"] < b]
            if not hits: log.append(f"  scene {i + 1}: no word {word!r}"); continue
            put(sound, hits[0]["start"] - 0.1, pan=(0.3 if i % 2 else -0.3)); log.append(f"  scene {i + 1}: {sound} on {word!r} at {hits[0]['start']:.2f}s")
    bed = SC.score(S["music"], dur, TM, np.random.default_rng(11)); sfx.mix(work / "voice.wav", voiced["cues"], dur, bed, fx, work / "mix.wav", bed_db=-24, lufs=-14.5)
    (out / "captions.vtt").write_text(V.vtt(voiced["cues"]), encoding="utf-8")
    scenes = []
    for i, sc in enumerate(S["scenes"] + [dict(kind="end", src=f"Reporting: {S['outlet']}")]):
        d = dict(sc); d["start"], d["end"] = TM[i]["start"], TM[i]["end"] + (0.05 if i == len(S["scenes"]) else 0); d["len"] = d["end"] - d["start"]
        d.setdefault("tag", S["tag"]); scenes.append(d)
    scenes[0]["tag"] = S["tag"]
    print(f"[{S['id']}] voice+music {time.time() - t0:.0f}s, {dur:.1f}s film"); print("\n".join(log))
    jobs = []
    for name, size in (("16x9", [1920, 1080]), ("9x16", [1080, 1920])):
        if only and not name.startswith(only): continue
        data = dict(size=size, accent=S["accent"], accent2=S["accent2"], scenes=scenes, duration=dur)
        html = out / f"{name}.html"; page.write(html, data)
        job = out / f"{name}.json"; job.write_text(json.dumps(dict(page=str(html), duration=dur, fps=30, audio=str(work / "mix.wav"), timing=[dict(start=s["start"], end=s["end"]) for s in scenes], size=size, args=GL_ARGS)))
        if stills:
            (out / f"stills-{name}").mkdir(exist_ok=True); jobs.append(subprocess.Popen(["node", str(HERE / "render.cjs"), str(job), str(out / f"stills-{name}"), "--stills", "0.35,0.9"]))
        else: jobs.append(subprocess.Popen(["node", str(HERE / "render.cjs"), str(job), str(out / f"{name}.mp4")]))
    for p in jobs: assert p.wait() == 0, "render failed"
    if not stills:
        for name in ("16x9", "9x16"):
            if (out / f"{name}.mp4").exists(): subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "9", "-i", str(out / f"{name}.mp4"), "-frames:v", "1", "-q:v", "3", str(out / f"{name}.jpg")], check=True)
    print(f"[{S['id']}] done in {time.time() - t0:.0f}s")

if __name__ == "__main__":
    args = sys.argv[1:]; stills = "--stills" in args; only = None
    if "--only" in args: only = args[args.index("--only") + 1]
    ids = [a for a in args if a not in ("--stills", "--only", only)]
    for S in STORIES:
        if not ids or S["id"] in ids: build(S, only, stills)
