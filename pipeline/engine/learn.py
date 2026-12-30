"""From what readers did to a small model of what they care about.

rewards(): per story, each action's rate among the readers who SAW it, against what is normal for that place in that issue;
then the weighted sum (tuning.WEIGHTS). What one visitor alone could have caused never lifts a story. 0 = a typical story, above 0 = more interesting than its place explains.
fit(): ridge regression of those rewards on the story's features. predict(): the expected reward of a new story, and how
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
                got = max(min(v[0], expected), v[0] - T.ONE_VISITOR.get(a, 1.0))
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


def fit(rows: list) -> dict:
    """rows: [{x: features, y: reward, w: weight}] -> {features: {name: {effect, stories}}, names, inverse, evidence, trust}."""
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
    effect = [sum(p * q for p, q in zip(row, b)) for row in inverse]
    evidence = sum(r["w"] for r in rows)
    return {"names": names, "inverse": [[round(v, 6) for v in row] for row in inverse], "evidence": round(evidence, 2),
            "trust": round(evidence / (evidence + T.HALF_TRUST), 4),
            "features": {k: {"effect": round(effect[i], 5), "stories": support[k]} for k, i in at.items()}}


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
