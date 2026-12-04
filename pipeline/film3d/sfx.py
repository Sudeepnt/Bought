"""Sounds on the word: find when each word is spoken, then lay a short sound under that moment.

A cue is (word, sound, options). The word is looked up in the script, timed from the voice track itself, and the sound starts a
moment before it, plays softly under the voice and fades away. Recordings are openly licensed (sfx/meta.json); the rest are made
here in code."""
import difflib, json, os, re, subprocess, sys, wave
from pathlib import Path
import numpy as np

SR = 44100
HERE = Path(__file__).resolve().parent
norm = lambda w: re.sub(r"[^a-z0-9]", "", w.lower())

# ---------------------------------------------------------------- word times

def hear(wav: Path) -> list:
    """[(word, start, end)] heard in a voice track, by faster-whisper in its own environment (all local)."""
    code = ("import json,sys\nfrom faster_whisper import WhisperModel\n"
            "m=WhisperModel('base',device='cpu',compute_type='int8',local_files_only=True)\n"
            "s,_=m.transcribe(sys.argv[1],language='en',word_timestamps=True,condition_on_previous_text=False)\n"
            "print(json.dumps([(w.word.strip(),w.start,w.end) for x in s for w in x.words]))")
    out = subprocess.run([os.environ.get("BOUGHT_FW_PYTHON", str(HERE / "fw/bin/python")), "-I", "-c", code, str(wav)], capture_output=True, text=True, timeout=600)
    if out.returncode: raise RuntimeError("word timing failed: " + out.stderr.strip()[-400:])
    return json.loads(out.stdout.strip().splitlines()[-1])


def word_times(wav: Path, cues: list) -> list:
    """Every script word with its time: [{"w", "start", "line"}]. Heard words are matched to the script line by line; a word the
    listener spelt differently (a name, a number) is placed between its neighbours by letter count."""
    heard = hear(wav)
    out = []
    for n, c in enumerate(cues):
        script = c["text"].split()
        inside = [h for h in heard if c["start"] - 0.25 <= h[1] < c["end"] + 0.05]
        at = [None] * len(script)
        m = difflib.SequenceMatcher(a=[norm(w) for w in script], b=[norm(h[0]) for h in inside], autojunk=False)
        for i, j, size in m.get_matching_blocks():
            for k in range(size):
                at[i + k] = inside[j + k][1]
        size = np.cumsum([0] + [len(w) + 1 for w in script]).astype(float)
        known = [(0.0, c["start"])] + [(size[i], t) for i, t in enumerate(at) if t is not None] + [(size[-1], c["end"])]
        xs, ts = zip(*sorted(known))
        for i, w in enumerate(script):
            out.append({"w": norm(w), "start": float(at[i] if at[i] is not None else np.interp(size[i], xs, ts)), "line": n, "heard": at[i] is not None})
    return out

# ---------------------------------------------------------------- sounds made in code

def _t(sec): return np.arange(int(sec * SR)) / SR
def _band(x, lo, hi):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / SR)
    X *= 1 / np.sqrt(1 + (lo / np.maximum(f, 1)) ** 6) / np.sqrt(1 + (f / hi) ** 6)
    return np.fft.irfft(X, len(x))


def synth(name: str, sec: float, rng) -> np.ndarray:
    t = _t(sec); n = len(t); x = np.zeros(n)
    def add(sig, at):
        i = int(at * SR); m = min(len(sig), n - i)
        if m > 0: x[i:i + m] += sig[:m]
    if name == "stamp":                                    # a rubber stamp: a dull thud and a short slap
        u = _t(0.5)
        add(np.sin(2 * np.pi * np.cumsum(55 + 110 * np.exp(-u * 30)) / SR) * np.exp(-u * 14), 0.02)
        add(_band(rng.standard_normal(len(u)), 700, 4000) * np.exp(-u * 45) * 0.7, 0.02)
    elif name == "beep":                                   # an instrument taking a reading
        for k, at in enumerate((0.0, 0.16)):
            u = _t(0.1); add(np.sin(2 * np.pi * (1760 + 440 * k) * u) * np.minimum(1, u * 400) * np.clip((0.1 - u) * 60, 0, 1), at)
    elif name == "alert":                                  # a calm two-note warning
        for k, at in enumerate((0.0, 0.28, 0.62, 0.9)):
            u = _t(0.24); f = 880 if k % 2 == 0 else 660
            add((np.sin(2 * np.pi * f * u) + 0.25 * np.sin(2 * np.pi * 2 * f * u)) * np.minimum(1, u * 200) * np.exp(-u * 8), at)
    elif name == "ticks":                                  # a quick count
        for k in range(int(sec / 0.11)):
            u = _t(0.03); add(np.sin(2 * np.pi * (1300 + 60 * k) * u) * np.exp(-u * 150), k * 0.11)
    elif name == "clock":
        for k in range(int(sec / 0.42) + 1):
            u = _t(0.09); add((_band(rng.standard_normal(len(u)), 1800 if k % 2 else 1100, 5000) * np.exp(-u * 90)
                               + 0.5 * np.sin(2 * np.pi * (950 if k % 2 else 720) * u) * np.exp(-u * 60)), k * 0.42)
    elif name == "servo":                                  # a small motor winding up and down
        f = 190 + 260 * np.sin(np.pi * np.clip(t / sec, 0, 1)) ** 0.5
        ph = 2 * np.pi * np.cumsum(f) / SR
        x = (np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.35 * np.sin(3.01 * ph)) * (0.75 + 0.25 * np.sin(2 * np.pi * 34 * t))
        x += 0.25 * _band(rng.standard_normal(n), 1500, 6000)
    elif name == "fans":                                   # a room of server fans
        x = _band(rng.standard_normal(n), 120, 2600)
        for f, a in ((117, 0.5), (234, 0.3), (351, 0.12), (1210, 0.04)):
            x += a * np.sin(2 * np.pi * f * t + rng.uniform(0, 6))
    elif name == "debris":                                 # small metal pieces knocking about
        for _ in range(16):
            u = _t(0.4); f = rng.uniform(900, 4200); at = rng.beta(1.3, 2.2) * (sec - 0.4)
            add(sum(np.sin(2 * np.pi * f * m * u) * np.exp(-u * (18 + 9 * m)) / m for m in (1, 2.32, 3.9)) * rng.uniform(0.3, 1), at)
    elif name == "rail":                                   # wheels over rail joints: da-dum, da-dum, a rumble and a thin motor
        x = 0.35 * _band(rng.standard_normal(n), 40, 240) + 0.05 * _band(rng.standard_normal(n), 1800, 5500)
        ph = 2 * np.pi * np.cumsum(430 + 170 * np.clip(t / sec, 0, 1)) / SR
        x += 0.05 * (np.sin(ph) + 0.4 * np.sin(2.01 * ph))
        beat = 0.0
        while beat < sec:
            for k, off in enumerate((0.0, 0.115, 0.30, 0.415)):
                u = _t(0.22)
                add((np.sin(2 * np.pi * (96 if k % 2 else 118) * u) * np.exp(-u * 30)
                     + 0.7 * _band(rng.standard_normal(len(u)), 500, 3200) * np.exp(-u * 70)
                     + 0.12 * np.sin(2 * np.pi * 2350 * u) * np.exp(-u * 40)) * (1.0 if k < 2 else 0.75), beat + off)
            beat += 0.74
    elif name == "laser":                                  # a short falling zap
        ph = 2 * np.pi * np.cumsum(380 + 2600 * np.exp(-t * 9)) / SR
        x = (np.sin(ph) + 0.3 * np.sin(2 * ph)) * np.exp(-t * 7) * np.minimum(1, t * 500)
    elif name == "whoosh":
        x = _band(rng.standard_normal(n), 300, 2500) * np.sin(np.pi * t / sec) ** 3
    else:
        raise ValueError(name)
    return x

# ---------------------------------------------------------------- the track

def load(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).T.astype(float)


def loudest(x: np.ndarray, sec: float) -> int:
    """Where the loudest stretch of this length starts."""
    n = int(sec * SR); step = SR // 20
    if x.shape[1] <= n: return 0
    p = np.concatenate([[0], np.cumsum((x ** 2).mean(0))])
    starts = np.arange(0, x.shape[1] - n, step)
    return int(starts[np.argmax(p[starts + n] - p[starts])])


def onset(x: np.ndarray, sec: float) -> int:
    """The start of the loudest stretch, moved up to where it first really sounds, so a short sound is never cut off."""
    i = loudest(x, sec); part = np.abs(x[:, i:i + int(sec * SR)]).max(0)
    first = int(np.argmax(part > 0.3 * part.max())) if part.max() > 0 else 0
    return max(0, i + first - int(0.03 * SR))


def clip(sound: str, o: dict, meta: dict, rng) -> np.ndarray:
    sec = o.get("sec", 1.2)
    if sound.startswith("file:"):
        x = load(HERE / "sfx" / meta[sound[5:]]["file"])
        i = int(o["from"] * SR) if "from" in o else onset(x, sec)
        x = x[:, i:i + int(sec * SR)]
        if "rate" in o:                                    # the same recording a little higher or lower
            idx = np.arange(0, x.shape[1] - 1, o["rate"]); x = np.array([np.interp(idx, np.arange(len(c)), c) for c in x])
        if "band" in o: x = np.array([_band(c, *o["band"]) for c in x])
    else:
        s = synth(sound, sec, rng); x = np.array([s, s])
    n = x.shape[1]; t = np.arange(n) / SR
    fi, fo = o.get("fadein", 0.02), o.get("fadeout", min(0.5, sec * 0.35))
    x = x * np.clip(t / fi, 0, 1) * np.clip((n / SR - t) / fo, 0, 1)
    w = int(0.4 * SR)                                       # level by the loudest 0.4 s, so a thud and a hum sit equally
    p = np.concatenate([[0], np.cumsum((x ** 2).mean(0))])
    rms = np.sqrt(max((p[min(n, i + w)] - p[i]) / w for i in range(0, max(1, n - w + 1), 441)))
    x = x * 10 ** (o.get("db", -25) / 20) / max(rms, 1e-6)
    peak = np.abs(x).max()
    return x * min(1.0, 0.4 / peak) if peak > 0 else x


def track(spec: list, words: list, dur: float, seed: int = 5):
    """Spec: [(word, sound, options)]. options: line (which spoken line), nth, lead, sec, db, from, band, pan.
    Returns (stereo track, placed cues). A word that is not in the script stops the build: a sound is never placed by guess."""
    meta = json.loads((HERE / "sfx/meta.json").read_text()); rng = np.random.default_rng(seed)
    out = np.zeros((2, int(dur * SR))); placed = []
    for word, sound, o in spec:
        hits = [w for w in words if w["w"] == norm(word) and ("line" not in o or w["line"] == o["line"])]
        if len(hits) <= o.get("nth", 0): raise ValueError(f"no spoken word {word!r} for the sound {sound}")
        w = hits[o.get("nth", 0)]
        at = max(0.0, w["start"] - o.get("lead", 0.1)) + o.get("delay", 0.0)
        x = clip(sound, o, meta, rng); pan = o.get("pan", 0.0)
        x = x * np.array([[1 - max(0, pan)], [1 + min(0, pan)]])
        i = int(at * SR); n = min(x.shape[1], out.shape[1] - i)
        if n > 0: out[:, i:i + n] += x[:, :n]
        placed.append({"word": word, "sound": sound, "at": round(at, 3), "word_at": round(w["start"], 3), "heard": w["heard"], "sec": round(x.shape[1] / SR, 2)})
    return out, placed


def mix(voice_wav: Path, cues: list, dur: float, bed: np.ndarray, fx: np.ndarray, out: Path, bed_db: float = -27.0, lufs: float = -15.0):
    """Voice in front; the music and the sounds sit behind it, and both step back a little while someone speaks."""
    N = bed.shape[1]; t = np.arange(N) / SR
    with wave.open(str(voice_wav)) as w:
        v = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float) / 32768; vr = w.getframerate()
    v = np.interp(t, np.arange(len(v)) / vr, v); sp = np.zeros(N)
    for c in cues: sp[int(c["start"] * SR):int(c["end"] * SR)] = 1
    rms = lambda x: np.sqrt(np.mean(x ** 2))
    v *= 10 ** (-17 / 20) / rms(v[sp > 0]); bed = bed * 10 ** (bed_db / 20) / rms(bed)
    sm = np.interp(np.arange(N), np.arange(0, N, 441), np.convolve(sp[::441], np.ones(30) / 30, "same"))
    fx = np.pad(fx, ((0, 0), (0, max(0, N - fx.shape[1]))))[:, :N]
    active = np.sqrt(np.convolve((fx ** 2).mean(0)[::441], np.ones(40) / 40, "same"))        # music makes room for a sound
    room = np.interp(np.arange(N), np.arange(len(active)) * 441, np.clip(active / 0.035, 0, 1))
    total = bed * (1 - 0.40 * sm) * (1 - 0.35 * room) + fx * (1 - 0.25 * sm) + v
    raw = out.with_name("raw.wav")
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(total.T * 0.8, -1, 1) * 32767).astype(np.int16).tobytes())
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af", f"loudnorm=I={lufs}:TP=-1.2:LRA=8", "-ar", str(SR), str(out)], check=True)
