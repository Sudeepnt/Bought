"""Caption times for the narration, on this server: python align_words.py JOBS.json   (run with the faster-whisper environment)

JOBS is [{"raw", "wav", "script", "out"}]. For each one: shorten unplanned long silences (VIDEO_RULES: over 0.75 s becomes about
0.30 s, never faster speech), listen to the result, and write out = {status, script, words: [{word, start, end}], ...}.
The script supplies the words. The recogniser only supplies the times, so its spelling never reaches a caption.
"""
import difflib
import json
import re
import subprocess
import sys
import wave

RATE = 24000
LONG, KEEP = 0.75, 0.15
norm = lambda w: re.sub(r"[^a-z0-9]", "", w.lower())


def silences(levels, step, quiet):
    """[(start, end)] seconds where the level stays under quiet."""
    out, start = [], None
    for i, level in enumerate([*levels, quiet + 1]):
        if level < quiet and start is None:
            start = i
        elif level >= quiet and start is not None:
            out.append((start * step, i * step))
            start = None
    return out


def cuts(quiet_parts, duration):
    """The middle of every long pause goes, 0.15 s stays on each side. Leading and trailing silence is trimmed to 0.15 s."""
    out = []
    for a, b in quiet_parts:
        if a <= 0.011 and b - a > KEEP:
            out.append((0.0, b - KEEP))
        elif b >= duration - 0.011 and b - a > KEEP:
            out.append((a + KEEP, duration))
        elif b - a > LONG:
            out.append((a + KEEP, b - KEEP))
    return out


def clean(raw, wav):
    import numpy as np
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", raw, "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(pcm, dtype="<i2")
    if len(x) < RATE // 2:
        raise ValueError("the narration is empty")
    hop = RATE // 100
    level = np.sqrt(np.mean(x[:len(x) // hop * hop].reshape(-1, hop).astype("float64") ** 2, axis=1))
    parts = silences(level, 0.01, max(40.0, float(np.percentile(level, 95)) * 0.02))
    removed = cuts(parts, len(level) / 100)
    keep, at = [], 0
    for a, b in removed:
        keep.append(x[at:int(a * RATE)])
        at = int(b * RATE)
    keep.append(x[at:])
    y = np.concatenate(keep)
    with wave.open(wav, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(y.tobytes())
    return dict(pauses_shortened=[[round(a, 2), round(b, 2)] for a, b in removed], seconds=round(len(y) / RATE, 3), clipped=int((abs(y.astype("int32")) >= 32767).sum()))


def match(script, heard, duration):
    """Times for every word of the script from [(word, start, end)] heard. Returns (words, share matched, longest unmatched run)."""
    said = script.split()
    m = difflib.SequenceMatcher(a=[norm(w) for w in said], b=[norm(h[0]) for h in heard], autojunk=False)
    at = [None] * len(said)
    for i, j, size in m.get_matching_blocks():
        for k in range(size):
            if norm(said[i + k]):
                at[i + k] = (heard[j + k][1], heard[j + k][2])
    known = [n for n, t in enumerate(at) if t]
    run = longest = 0
    for t in at:
        run = 0 if t else run + 1
        longest = max(longest, run)
    if not known:
        return [], 0.0, len(said)
    n = 0
    while n < len(said):                                  # words the recogniser spelt differently share the gap by their length
        if at[n]:
            n += 1
            continue
        stop = n
        while stop < len(said) and not at[stop]:
            stop += 1
        left = at[n - 1][1] if n else 0.0
        right = at[stop][0] if stop < len(said) else duration
        size = [len(w) + 1 for w in said[n:stop]]
        t = left
        for k, s in enumerate(size):
            end = t + max(0.0, right - left) * s / sum(size)
            at[n + k] = (t, end)
            t = end
        n = stop
    words, last = [], 0.0
    for w, (a, b) in zip(said, at):
        a = min(max(a, last), duration)
        b = min(max(b, a + 0.02), duration)
        words.append(dict(word=w, start=round(a, 3), end=round(b, 3)))
        last = a
    return words, len(known) / len(said), longest


def main(path):
    from faster_whisper import WhisperModel
    model = WhisperModel("base", device="cpu", compute_type="int8", cpu_threads=2, local_files_only=True)
    for job in json.load(open(path)):
        audit = clean(job["raw"], job["wav"])
        found, _ = model.transcribe(job["wav"], language="en", word_timestamps=True, condition_on_previous_text=False)
        heard = [(w.word.strip(), w.start, w.end) for part in found for w in part.words]
        words, share, longest = match(job["script"], heard, audit["seconds"])
        rate = len(job["script"].split()) / audit["seconds"] * 60
        ok = share >= 0.8 and longest <= 5 and audit["clipped"] < 50 and 90 <= rate <= 260
        with open(job["out"], "w") as f:
            json.dump(dict(status="passed" if ok else "failed", script=job["script"], words=words, matched=round(share, 3),
                           longest_unmatched=longest, words_per_minute=round(rate), **audit), f, ensure_ascii=False, indent=1)
        print(json.dumps(dict(out=job["out"], status="passed" if ok else "failed", matched=round(share, 3))), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
