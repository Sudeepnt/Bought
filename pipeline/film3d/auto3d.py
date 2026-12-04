"""Scene plans by rule, for any story: the first line is the hook; a number becomes a big number in a 3D scene; a percentage lights that share of a crowd;
a list of names becomes a hub of boxes; other lines rotate through server rooms, terrain, pillars and crowds. Words and digits come only from the story's own lines."""
import hashlib, re

PALETTES = [("#8fe05a", "#e8f5d8"), ("#f2c14e", "#9ad1ff"), ("#ff7a8a", "#7be0d0"), ("#ffd27a", "#bcd7ff"), ("#3ddc97", "#ffb020"),
            ("#ffd23f", "#4ea8ff"), ("#a98bff", "#ffd166"), ("#ff6a3d", "#ffd166"), ("#38d6c4", "#ff9f5a"), ("#ff7ad9", "#7cf0b8")]
MUSIC = ["breach", "signal", "foundry"]
MONEY = re.compile(r"[$€£]\s?\d[\d,]*(?:\.\d+)?\s?(?:billion|million|trillion|bn|m|b)?", re.I)
PCT = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s?%")
NAME = re.compile(r"\b[A-Z][A-Za-z0-9&.'-]+(?:\s[A-Z][A-Za-z0-9&.'-]+)*")
ROTATE = ["racks", "terrain", "ring", "grid"]

def _trim(t, n=78): t = re.sub(r"\s+", " ", t).strip(); return (t[:n].rsplit(" ", 1)[0] + "…") if len(t) > n else t

def spec(story_id, title, outlet, lines, tag=""):
    h = int(hashlib.sha1(story_id.encode()).hexdigest(), 16); acc, acc2 = PALETTES[h % len(PALETTES)]
    scenes = [dict(kind="type", text=_trim(title or lines[0], 90), tag=tag)]
    for i, ln in enumerate(lines[1:], 1):
        m, pc = MONEY.findall(ln), PCT.findall(ln); names = [n for n in NAME.findall(ln) if len(n) > 2][1:6]
        base = ROTATE[(h + i) % len(ROTATE)]
        sc = {"racks": dict(kind="racks", rows=10, flag=2 + i % 3), "terrain": dict(kind="terrain", variant="field", count=30), "ring": dict(kind="ring", n=8 + i % 3, hi=1 + i % 3),
              "grid": dict(kind="grid", cols=30, rows=16, hi=1 + i % 4)}[base]
        if pc:
            p = min(100, float(pc[0])); sc = dict(kind="grid", cols=25, rows=20, hi=max(1, round(500 * p / 100)), big=f"{pc[0]}%", sub=_trim(ln, 70).upper(), bigAt=1.6)
        elif m:
            sc.update(big=m[0].strip(), sub=_trim(ln, 70).upper(), bigAt=1.6)
        elif len(names) >= 3 and ("," in ln or " and " in ln):
            lab = list(dict.fromkeys(names))[:5]; n = len(lab)
            import math
            nodes = [[ln.split()[0] if False else "Story", 0, 0, 0]] + [[x, math.cos(2 * math.pi * k / n + .4) * 4.2, 0.2 * math.sin(k * 2.1), math.sin(2 * math.pi * k / n + .4) * 2.4] for k, x in enumerate(lab)]
            sc = dict(kind="flow", nodes=nodes, edges=[[k + 1, 0] for k in range(n)], hot=[0])
            sc["nodes"][0][0] = _trim(title, 28)
        else:
            sc["text"] = _trim(ln, 100)
        sc.setdefault("tag", ""); scenes.append(sc)
    return dict(id=story_id, music=MUSIC[h % 3], accent=acc, accent2=acc2, outlet=outlet, tag=tag, scenes=scenes)
