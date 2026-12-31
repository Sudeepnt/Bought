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
