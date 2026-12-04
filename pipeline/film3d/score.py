import numpy as np
SR = 44100
def lowpass(x, hz):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / SR); X *= 1 / np.sqrt(1 + (f / hz) ** 6); return np.fft.irfft(X, len(x))
def band(x, lo, hi):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / SR); X[(f < lo) | (f > hi)] = 0; return np.fft.irfft(X, len(x))
sine = lambda f, tt, ph=0: np.sin(2 * np.pi * f * tt + ph)
midi = lambda n: 440 * 2 ** ((n - 69) / 12)
def tone(f, length, decay, partials=((1, 1),), attack=0.004):
    tt = np.arange(int(length * SR)) / SR
    return sum(a * sine(f * m, tt) * np.exp(-tt * decay * (1 + (m - 1) * 0.6)) for m, a in partials) * np.minimum(1, tt / attack)
def kick(f0=95, f1=42, d=7):
    tt = np.arange(int(0.7 * SR)) / SR; return np.sin(2 * np.pi * np.cumsum(f1 + (f0 - f1) * np.exp(-tt * 20)) / SR) * np.exp(-tt * d) * np.minimum(1, tt * 400)

def score(kind, dur, TM, rng):
    N = int(dur * SR); t = np.arange(N) / SR
    layers = {}
    def lay(name): return layers.setdefault(name, np.zeros((2, N)))
    def put(name, sig, at, pan=0.0, amp=1.0):
        a = lay(name); i = int(at * SR); n = min(len(sig), N - i)
        if n > 0 and i >= 0: a[0, i:i + n] += sig[:n] * amp * (1 - max(0, pan)); a[1, i:i + n] += sig[:n] * amp * (1 + min(0, pan))
    starts = [s["start"] for s in TM] + [dur]
    def pads(name, chords, bright, amp):
        for i, (a, b) in enumerate(zip(starts, starts[1:])):
            ch = chords[i % len(chords)]; n = int((b - a + 1.5) * SR); tt = np.arange(n) / SR
            env = np.minimum(1, tt / 1.4) * np.clip((b - a + 1.5 - tt) / 1.4, 0, 1)
            for side, det in ((-1, 0.996), (1, 1.004)):
                s = sum(sine(midi(m) * det, tt, j) + bright * sine(midi(m) * 2 * det, tt, j * 2) for j, m in enumerate(ch)) / len(ch)
                put(name, s * env * (0.8 + 0.2 * sine(0.13, tt, side)), a, pan=side * 0.8, amp=amp)
    if kind == "foundry":          # warm, wooden, walking: marimba figure over D dorian, brushes
        bpm = 94; step = 60 / bpm / 2; chords = [(50, 57, 65), (48, 55, 64), (53, 60, 69), (45, 52, 60)]
        pads("pad", chords, 0.15, 0.20); pat = [62, 69, 65, 72, 64, 69, 67, 74]
        for k in range(int(dur / step)):
            a = k * step; i = max(0, np.searchsorted(starts, a, "right") - 1); shift = [0, -2, 3, -5][i % 4]
            if k % 8 in (0, 2, 3, 5, 6): put("motif", tone(midi(pat[k % 8] + shift), 0.9, 7, ((1, 1), (3.9, 0.28))), a, (k % 4 - 1.5) / 4, 0.20)
            if k % 8 == 0 or k % 8 == 5: put("bass", tone(midi(chords[i % 4][0] - 12), 1.1, 3.2, ((1, 1), (2, 0.25)), 0.01), a, 0, 0.42)
            if k % 2: put("perc", band(rng.standard_normal(int(0.09 * SR)), 4000, 9000) * np.exp(-np.arange(int(0.09 * SR)) / SR * 55), a, 0.3, 0.07)
            if k % 8 == 0: put("perc", kick(80, 45, 9), a, 0, 0.30)
            if k % 16 == 12: put("high", tone(midi(86 + shift), 2.4, 1.6, ((1, 1), (2.76, 0.2)), 0.02), a, -0.4, 0.07)
        plan = ["pad motif", "pad motif bass", "pad bass motif perc", "pad bass perc high", "pad", "pad motif bass", "pad bass perc motif", "pad high", "pad motif"]
    elif kind == "signal":         # glass and breath: slow heartbeat, bell arpeggios, airy chord
        bpm = 64; beat = 60 / bpm; chords = [(52, 59, 68, 71), (50, 57, 66, 69), (47, 54, 63, 70), (49, 56, 64, 71)]
        pads("pad", chords, 0.35, 0.17)
        for k in range(int(dur / beat)):
            a = k * beat; i = max(0, np.searchsorted(starts, a, "right") - 1); ch = chords[i % 4]
            put("bass", kick(70, 40, 8), a, 0, 0.55); put("bass", kick(62, 38, 10), a + 0.27, 0, 0.28)
            for j in range(4): put("motif", tone(midi(ch[(j * 3 + k) % 4] + 12), 1.6, 3.4, ((1, 1), (2.01, 0.3), (3.02, 0.12))), a + j * beat / 4, (j - 1.5) / 2, 0.075)
            if k % 4 == 2: put("high", tone(midi(ch[2] + 24), 3.5, 0.9, ((1, 1), (1.005, 0.8)), 0.5), a, 0.5, 0.05)
            if k % 2: put("perc", band(rng.standard_normal(int(0.05 * SR)), 6000, 11000) * np.exp(-np.arange(int(0.05 * SR)) / SR * 90), a + beat / 2, -0.5, 0.06)
        for i in range(len(starts) - 1): n = int(3 * SR); tt = np.arange(n) / SR; put("pad", band(rng.standard_normal(n), 500, 1600) * np.sin(np.pi * tt / 3) ** 2, starts[i], 0, 0.05)
        plan = ["pad high", "pad motif", "pad bass", "pad bass motif", "pad motif perc high", "pad bass motif perc", "pad motif high", "pad high"]
    else:                          # tense: fast synth pulse, ticking, glitches, a held warning tone
        bpm = 116; step = 60 / bpm / 4; chords = [(45, 52, 60), (43, 50, 58), (41, 48, 56), (44, 52, 59)]
        pads("pad", chords, 0.08, 0.19); gate = [1, 0, 1, 1, 0, 1, 1, 0, 1, 0, 1, 1, 0, 1, 0, 1]
        for k in range(int(dur / step)):
            a = k * step; i = max(0, np.searchsorted(starts, a, "right") - 1); root = chords[i % 4][0] - 12
            if gate[k % 16]: put("bass", tone(midi(root + (12 if k % 16 in (7, 15) else 0)), 0.16, 18, ((1, 1), (2, 0.5), (3, 0.33), (4, 0.2), (5, 0.12))), a, 0, 0.30)
            if k % 2 == 0: put("perc", band(rng.standard_normal(int(0.03 * SR)), 5000, 12000) * np.exp(-np.arange(int(0.03 * SR)) / SR * 160), a, 0.6 if k % 4 else -0.6, 0.09 if k % 8 else 0.16)
            if k % 16 == 0: put("perc", kick(110, 44, 8), a, 0, 0.42)
            if k % 32 in (0, 6, 12): put("motif", tone(midi(chords[i % 4][1] + 12 + (k % 32) // 6), 0.7, 5, ((1, 1), (2, 0.35))), a, 0.2, 0.12)
            if rng.random() < 0.012: put("motif", band(rng.standard_normal(int(0.07 * SR)), 900, 5000) * np.sign(sine(rng.integers(25, 70), np.arange(int(0.07 * SR)) / SR)), a, rng.uniform(-0.8, 0.8), 0.10)
        tt = t; put("high", sine(midi(81), tt) * (0.6 + 0.4 * sine(5.3, tt)) + 0.5 * sine(midi(82), tt), 0, 0.2, 0.022)
        plan = ["pad motif", "pad bass", "pad bass perc", "pad bass perc motif", "pad perc motif", "pad high", "pad high bass", "pad bass perc", "pad motif"]
    # layers enter and leave with the chapters
    for name, a in layers.items():
        env = np.zeros(N)
        for i, (s, e) in enumerate(zip(starts, starts[1:])):
            if name in plan[min(i, len(plan) - 1)].split(): env[int(s * SR):int(e * SR)] = 1
        k = int(0.7 * SR); env = np.convolve(env[::441], np.ones(70) / 70, "same"); env = np.interp(np.arange(N), np.arange(len(env)) * 441, env)
        a *= env
    mixd = sum(layers.values())
    names = {"foundry": "tiles lift iris slats tear zoom card shutter", "signal": "iris zoom shutter tiles card slats lift tear", "breach": "shutter tear tiles zoom slats iris card lift"}[kind].split()
    for i, s0 in enumerate(starts[1:-1]):                 # each kind of scene change has its own small sound
        kind_ = names[i % len(names)]; n = int(0.7 * SR); tt = np.arange(n) / SR; x = np.zeros(n)
        if kind_ in ("tiles", "slats", "shutter"):
            for j in range(9): m = int(0.035 * SR); o = int(j * 0.06 * SR); x[o:o + m] += band(rng.standard_normal(m), 1500 + j * 400, 5000 + j * 500) * np.exp(-np.arange(m) / SR * 120)
            amp = 0.20
        elif kind_ == "tear": x = band(rng.standard_normal(n), 1200, 7000) * (rng.random(n) ** 3) * np.sin(np.pi * tt / 0.7); amp = 0.30
        elif kind_ in ("lift", "card"): x = band(rng.standard_normal(n), 250, 2200) * np.sin(np.pi * tt / 0.7) ** 2; amp = 0.22
        else: x = np.sin(2 * np.pi * np.cumsum(220 + 700 * tt / 0.7) / SR) * np.sin(np.pi * tt / 0.7) ** 2; amp = 0.07
        i0 = int(s0 * SR); m = min(n, N - i0); mixd[:, i0:i0 + m] += x[:m] * amp
    def boom(at, amp):
        n = int(2.0 * SR); tt = np.arange(n) / SR; i = int(at * SR); m = min(n, N - i)
        s = (lowpass(rng.standard_normal(n), 200) * np.exp(-tt * 2.6) * 0.9 + np.pad(kick(90, 36, 3.5), (0, n))[:n]) * amp; mixd[:, i:i + m] += s[:m]
    for i, s in enumerate(starts[1:-1], 1):            # a different turn each time: a rise, a hit, or just the layers changing
        if i % 3 == 1:
            n = int(1.3 * SR); tt = np.arange(n) / SR; i0 = int((s - 1.3) * SR); mixd[:, i0:i0 + n] += band(rng.standard_normal(n), 400, 5000) * (tt / 1.3) ** 3 * 0.12
        if i % 3 == 0: boom(s, 0.5)
    drop = starts[-3]                                    # one breath of near silence before the last chapters, then back
    env = np.ones(N); i0, i1 = int((drop - 1.1) * SR), int(drop * SR); ramp = int(0.25 * SR)
    env[i0:i0 + ramp] = np.linspace(1, 0.07, ramp); env[i0 + ramp:i1] = 0.07; env[i1:i1 + ramp] = np.linspace(0.07, 1, ramp); mixd *= env; boom(drop, 0.65)
    mixd += lowpass(rng.standard_normal(N), 700) * 0.012
    return mixd * np.minimum(1, t / 1.0) * np.clip((dur - t) / 2.8, 0, 1)

