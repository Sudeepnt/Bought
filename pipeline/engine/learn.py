"""From what readers did to a small model of what they care about.

rewards(): per story, each action's rate among the readers who SAW it, against what is normal for that place in that issue;
then the weighted sum (tuning.WEIGHTS). What one visitor alone could have caused never lifts a story. 0 = a typical story, above 0 = more interesting than its place explains.
fit(): ridge regression of those rewards on the story's features, scaled by how often its guesses came true (proven()). predict(): the expected reward of a new story, and how
unknown its features are (the LinUCB width, 1.0 = nothing known).
"""
from __future__ import annotations

import math
from datetime import date
from statistics import median

from . import tuning as T

COUNTS = ("shares", "comments", "likes", "opens", "source_clicks", "skipped")
DEEP = ("shares", "comments", "likes", "read")


def _place(position) -> int:
    if not position:
        return -1
    return next((i for i, top in enumerate(T.POSITIONS) if position <= top), len(T.POSITIONS))


def _value(f: dict, action: str):
    """(amount, readers it is spread over), or None when this was not measured."""
    seen = f["seen"]
    if action == "read":
        readers = f.get("timed") or f.get("open_readers")
        if f.get("read_secs") is None or not readers:
            return None
        return float(f["read_secs"]), readers
    if action == "dwell":
        return None if f.get("dwell_secs") is None else (float(f["dwell_secs"]), seen)
    if action == "opens":
        v = next((f[k] for k in ("seen_open", "open_readers", "opens") if f.get(k) is not None), None)
        return None if v is None else (min(float(v), seen), seen)
    v = f.get("commenters") if action == "comments" and f.get("commenters") is not None else f.get(action)
    if v is None:
        return None
    if action == "comments" and f.get("commenters") is None and f.get("comments_opened") is not None:
        v = min(v, max(1.0, T.COMMENTERS * f["comments_opened"]))         # people, not messages: forty from one reader are not a crowd
    return min(float(v), seen), seen


def exposed(facts: list) -> list:
    """The stories readers could act on, each with how many readers that was. A story told only in a film has no card, so nobody
    counted who saw it: it gets the middle count of its issue's cards, and is compared only with other film stories."""
    rows = [f for f in facts if f.get("tracked")]
    cards = {}
    for f in rows:
        if f.get("seen"):
            cards.setdefault(f["issue"], []).append(f["seen"])
    out = []
    for f in rows:
        if f.get("seen"):
            out.append(f)
        elif f.get("has_card") is False and f["issue"] in cards:
            out.append({**f, "seen": median(cards[f["issue"]]), "position": None})
    return out


def rewards(facts: list) -> list:
    """[{issue, story, y, seen, fact}] for every story whose readers were counted."""
    rows = exposed(facts)
    values = {a: [_value(f, a) for f in rows] for a in T.WEIGHTS}
    lifts = {}
    for a, vs in values.items():
        total, readers, by_place, by_issue = 0.0, 0.0, {}, {}
        for f, v in zip(rows, vs):
            if v:
                total += v[0]
                readers += v[1]
                p = by_place.setdefault(_place(f.get("position")), [0.0, 0.0])
                p[0] += v[0]
                p[1] += v[1]
        if not readers or not total:
            continue                                                      # nobody did this yet: it says nothing about any story
        overall = total / readers
        prior = T.PRIOR_READERS * overall if a in ("read", "dwell") else T.PRIOR_EVENTS
        rate = {k: (n + 5 * prior) / (d + 5 * prior / overall) for k, (n, d) in by_place.items()}
        for f, v in zip(rows, vs):
            if v:
                i = by_issue.setdefault(f["issue"], [0.0, 0.0])
                i[0] += v[0]
                i[1] += v[1] * rate[_place(f.get("position"))]
        factor = {k: (n + prior) / (d + prior) for k, (n, d) in by_issue.items()}
        for n, (f, v) in enumerate(zip(rows, vs)):
            if v:
                expected = v[1] * rate[_place(f.get("position"))] * factor[f["issue"]]
                one = T.ONE_VISITOR.get(a, 1.0)                       # the same margin both ways, or stories few people see always look worse
                got = v[0] - one if v[0] > expected + one else v[0] + one if v[0] < expected - one else expected
                lifts.setdefault(n, {})[a] = min(T.LIFT_CAP, (got + prior) / (expected + prior))
    out = []
    for n, f in enumerate(rows):
        parts = {a: T.WEIGHTS[a] * (l - 1) for a, l in lifts.get(n, {}).items()}
        if not parts:
            continue
        deep = max(0.0, sum(parts.get(a, 0.0) for a in DEEP))
        for a in ("opens", "source_clicks"):                              # clicks only confirm what reading, sharing and talking say
            if parts.get(a, 0.0) > 0:
                parts[a] = min(parts[a], deep)
        out.append({"issue": f["issue"], "story": f["story"], "seen": f["seen"], "fact": f,
                    "y": sum(parts.values()) / sum(abs(T.WEIGHTS[a]) for a in parts)})
    middle = sum(r["y"] for r in out) / len(out) if out else 0.0
    for r in out:
        r["y"] -= middle                                                  # 0 is the typical story
    return out


def weight(row: dict, today: date) -> float:
    age = max(0, (today - date.fromisoformat(row["issue"])).days)
    return row["seen"] / (row["seen"] + T.HALF_SEEN) * 0.5 ** (age / T.HALF_LIFE_DAYS)


def _inverse(a: list) -> list:
    """Of a symmetric positive definite matrix (Gauss-Jordan, no pivoting needed). 160 x 160 takes well under a second."""
    n = len(a)
    m = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(a)]
    for c in range(n):
        p = 1.0 / m[c][c]
        pivot = m[c] = [v * p for v in m[c]]
        for r in range(n):
            if r != c and m[r][c]:
                k = m[r][c]
                m[r] = [v - k * q for v, q in zip(m[r], pivot)]
    return [row[n:] for row in m]


def _solve(rows: list) -> tuple:
    """Ridge regression: (names, inverse, raw effects, how many stories had each feature)."""
    support, mass = {}, {}
    for r in rows:
        for k in r["x"]:
            support[k] = support.get(k, 0) + 1
            mass[k] = mass.get(k, 0.0) + r["w"]
    names = sorted((k for k, n in support.items() if n >= T.MIN_STORIES), key=lambda k: (not k.startswith("cat:"), -mass[k], k))[:T.MAX_FEATURES]
    at, n = {k: i for i, k in enumerate(names)}, len(names)
    a, b = [[T.RIDGE if i == j else 0.0 for j in range(n)] for i in range(n)], [0.0] * n
    for r in rows:
        x = [(at[k], v) for k, v in r["x"].items() if k in at]
        for i, v in x:
            b[i] += r["w"] * v * r["y"]
            for j, u in x:
                a[i][j] += r["w"] * v * u
    inverse = _inverse(a)
    return names, inverse, [sum(p * q for p, q in zip(row, b)) for row in inverse], support


def _guess(rows: list, names: list, effect: list) -> list:
    known = dict(zip(names, effect))
    return [sum(v * known.get(k, 0.0) for k, v in r["x"].items()) for r in rows]


def proven(rows: list) -> float:
    """0..1: do its guesses come true? It learns from most issues, guesses the ones kept aside, and compares with what readers
    really did there. Guesses no better than chance give about 0, so a crowd without a clear taste changes nothing."""
    order = {k: n % T.FOLDS for n, k in enumerate(sorted({r.get("issue", n) for n, r in enumerate(rows)}, key=str))}
    fold = [order[r.get("issue", n)] for n, r in enumerate(rows)]
    pairs = []
    for f in set(fold) if len(order) > 1 else ():
        names, _, effect, _ = _solve([r for r, k in zip(rows, fold) if k != f])
        aside = [r for r, k in zip(rows, fold) if k == f]
        pairs += [(g, r["y"], r["w"]) for g, r in zip(_guess(aside, names, effect), aside)]
    total = sum(w for *_, w in pairs)
    if not total:
        return 0.0
    n = total ** 2 / sum(w * w for *_, w in pairs)
    mg, my = sum(g * w for g, _, w in pairs) / total, sum(y * w for _, y, w in pairs) / total
    gg, yy, gy = (sum(f(g - mg, y - my) * w for g, y, w in pairs) for f in (lambda g, y: g * g, lambda g, y: y * y, lambda g, y: g * y))
    if n < T.MIN_PROOF or gy <= 0 or not gg * yy:
        return 0.0
    r = min(0.999, gy / math.sqrt(gg * yy))
    clear = max(0.0, r * math.sqrt((n - 2) / (1 - r * r)) - 1) ** 2         # beyond the one standard error that luck often gives
    return clear / (clear + T.HALF_PROOF ** 2)


def fit(rows: list) -> dict:
    """rows: [{x: features, y: reward, w: weight, issue}] -> {features: {name: {effect, stories}}, names, inverse, evidence, trust, proven}.
    An effect of 1 is one ordinary step between a story readers like and a typical one, times how far the guesses have come true."""
    names, inverse, effect, support = _solve(rows)
    evidence = sum(r["w"] for r in rows)
    guesses = _guess(rows, names, effect)
    step = math.sqrt(sum(r["w"] * g * g for r, g in zip(rows, guesses)) / evidence) if evidence else 0.0
    sure, whole = proven(rows), {}
    for r, g in zip(rows, guesses):                           # a category as a whole: its name and what its stories are about
        for k in r["x"]:
            if k.startswith("cat:"):
                whole.setdefault(k[4:], []).append((g, r["w"]))
    mean = lambda v: sum(g * w for g, w in v) / (sum(w for _, w in v) or 1.0)
    return {"names": names, "inverse": [[round(v, 6) for v in row] for row in inverse], "evidence": round(evidence, 2),
            "trust": round(evidence / (evidence + T.HALF_TRUST), 4), "proven": round(sure, 4),
            "categories": {c: round(mean(v) * sure / step, 4) if step > 1e-9 else 0.0 for c, v in whole.items()},
            "features": {k: {"effect": round(v * sure / step, 5) if step > 1e-9 else 0.0, "stories": support[k]} for k, v in zip(names, effect)}}


def predict(model, x: dict) -> tuple:
    """(expected reward, how unknown 0..1, {feature: its part}). A story with nothing known about it: (0, 1, {})."""
    if not model or not model.get("names"):
        return 0.0, 1.0, {}
    at = model.get("_at")
    if at is None:
        at = model["_at"] = {k: i for i, k in enumerate(model["names"])}
    parts = {k: v * model["features"][k]["effect"] for k, v in x.items() if k in at}
    known = [(at[k], v) for k, v in x.items() if k in at]
    size = sum(v * v for v in x.values()) / T.RIDGE                         # features never seen keep their full uncertainty
    spread = sum(v * v for k, v in x.items() if k not in at) / T.RIDGE
    spread += sum(v * u * model["inverse"][i][j] for i, v in known for j, u in known)
    return sum(parts.values()), min(1.0, math.sqrt(max(0.0, spread) / size)) if size else 1.0, parts
