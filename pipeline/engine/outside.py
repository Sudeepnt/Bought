"""The same learning, for outside the paper. Advice only: nothing here posts, adds a source or drops one."""
from __future__ import annotations

from . import learn, tuning as T
from .features import describe


def guidance(model) -> dict:
    """Topics, names and sources that do better or worse than a typical story, best first, with how much stands behind each."""
    out = {"subjects": [], "sources": []}
    for k, f in ((model or {}).get("features") or {}).items():
        kind, _, value = k.partition(":")
        if kind == "src":
            out["sources"].append({"source": value, **f})
        elif kind in ("topic", "name"):
            out["subjects"].append({"subject": value, "kind": kind, **f})
    for rows in out.values():
        rows.sort(key=lambda r: (-r["effect"], -r["stories"]))
    return out


def post_rows(desk, today, features_of) -> list:
    """Our own posts as further evidence for the learning: [{issue, x, y, w}]. A film's result is compared with the other films
    on the same network (social/learn.py scores them), and shared by the stories it shows. A network that gives no numbers back
    says nothing. features_of(issue, story id) -> that story's features, or None. Reads only."""
    import json
    from datetime import date
    from ..social import learn as posts
    films = {}
    for r in posts.scored(desk):
        if r["post"]["kind"] == "roundup":
            films.setdefault(r["platform"], []).append(r)
    out = []
    for rows in films.values():
        if len(rows) < 3 or not any(r["raw"] > 0 for r in rows):
            continue
        lifts = [max(-1.0, min(T.LIFT_CAP - 1, r["rel"] - 1)) for r in rows]
        middle = sum(lifts) / len(lifts)
        for r, lift in zip(rows, lifts):
            p = r["post"]
            ids = [c.get("id") for c in (json.loads(p["media"] or "{}").get("chapters") or []) if isinstance(c, dict)]
            xs = [x for x in (features_of(p["issue"], i) for i in ids if i) if x]
            age = max(0, (today - date.fromisoformat(p["issue"])).days)
            out += [{"issue": p["issue"], "x": x, "y": lift - middle, "w": T.POST_WEIGHT / len(xs) * 0.5 ** (age / T.HALF_LIFE_DAYS), "post": p["id"]} for x in xs]
    return out


def rank_for_social(stories: list, model, numbers=(), brief=None) -> list:
    """Stories likeliest to do well as posts, best first: [{id, score, from_readers, from_posts}]. Not connected to anything yet.

    stories: [{id, title, category, source}]. numbers: our own posts, when there are any: [{title, category, source, rel}], where
    rel is the post's result against a typical post on its network (1.0 = typical, as in social/learn.py). The more posts
    there are, the more they count against what the paper's readers like."""
    x = lambda s: describe(s["title"], s["category"], s["source"], brief=brief)
    posts = learn.fit([{"x": x(n), "y": max(-1.0, min(T.LIFT_CAP - 1, n["rel"] - 1)), "w": 1.0} for n in numbers])
    out = []
    for s in stories:
        a, b = learn.predict(model, x(s))[0] * (model or {}).get("trust", 0.0), learn.predict(posts, x(s))[0]
        share = len(numbers) / (len(numbers) + 50.0)
        out.append({"id": s["id"], "score": round((1 - share) * a + share * b, 5), "from_readers": round(a, 5), "from_posts": round(b, 5)})
    return sorted(out, key=lambda r: (-r["score"], r["id"]))
