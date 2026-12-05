"""What goes up and what falls. Plain statistics, no model: each post gets a score from its numbers, every feature value (network, style,
section, hour, number in the headline, ...) gets the average score of its posts against the network's median, shrunk toward 1.0 so two lucky
posts do not look like a law. The composer reads these lifts to order the day's stories and pick styles; learnings.txt is the same thing
in words, to paste to the editor's AI."""
from __future__ import annotations

import json
import statistics
from datetime import datetime
from pathlib import Path

from . import store

SHRINK = 5            # a value with n posts counts n against SHRINK posts of "no news"
MIN_POSTS = 3         # shown on the page only from this many posts
WEIGHTS = {"likes": 1.0, "shares": 2.0, "replies": 3.0, "clicks": 5.0, "views": 0.02}
FEATURES = ("platform", "kind", "style", "category", "hour", "weekday", "has_video", "has_number", "len_bucket", "position")


def raw_score(m: dict) -> float:
    return sum(WEIGHTS[k] * (m.get(k) or 0) for k in WEIGHTS)


def scored(desk) -> list:
    """Every posted post with its newest numbers: [{post, features, platform, metrics, raw, rel}], rel = raw / the network's median (1.0 = typical)."""
    store.migrate(desk)
    rows = []
    for p in desk.execute("SELECT * FROM social_posts WHERE status='posted'").fetchall():
        m = store.latest_metrics(desk, p["id"])
        if not m:
            continue
        humans, _ = store.clicks(desk, p["id"])
        met = {"views": m["views"], "likes": m["likes"], "shares": m["shares"], "replies": m["replies"], "clicks": humans}
        rows.append({"post": p, "features": {**json.loads(p["features"]), "platform": p["platform"]}, "platform": p["platform"], "metrics": met, "raw": raw_score(met)})
    for plat in {r["platform"] for r in rows}:
        mine = [r["raw"] for r in rows if r["platform"] == plat]
        med = statistics.median(mine) if len(mine) >= 3 else 0
        base = med if med > 0 else (statistics.mean(mine) if mine and statistics.mean(mine) > 0 else 1.0)
        for r in rows:
            if r["platform"] == plat:
                r["rel"] = r["raw"] / base
    return rows


def lifts(rows: list) -> dict:
    """{feature: {value: {"n", "lift"}}} with lift shrunk toward 1.0."""
    out = {}
    for f in FEATURES:
        groups = {}
        for r in rows:
            v = r["features"].get(f)
            if v is not None and v != "":
                groups.setdefault(str(v), []).append(r["rel"])
        out[f] = {v: {"n": len(xs), "lift": round((sum(xs) + SHRINK) / (len(xs) + SHRINK), 3)} for v, xs in groups.items()}
    return out


def analyse(desk, now: datetime) -> dict:
    rows = scored(desk)
    lf = lifts(rows)
    ranked = sorted(((f, v, d["n"], d["lift"]) for f, vs in lf.items() if f != "platform" for v, d in vs.items() if d["n"] >= MIN_POSTS), key=lambda x: -x[3])
    best = [{"feature": f, "value": v, "n": n, "lift": l} for f, v, n, l in ranked if l > 1.1][:8]
    worst = [{"feature": f, "value": v, "n": n, "lift": l} for f, v, n, l in reversed(ranked) if l < 0.9][:8]
    top = sorted(rows, key=lambda r: -r["rel"])[:5]
    return {"generated_at": store.stamp(now), "posts_scored": len(rows), "lifts": lf, "best": best, "worst": worst,
            "viral": [{"platform": r["platform"], "text": r["post"]["text"].split("\n")[0][:140], "rel": round(r["rel"], 1), "metrics": r["metrics"]} for r in top if r["rel"] >= 3],
            "top": [{"platform": r["platform"], "id": r["post"]["id"], "text": r["post"]["text"].split("\n")[0][:140], "rel": round(r["rel"], 1), "metrics": r["metrics"]} for r in top]}


def words(a: dict) -> str:
    """The learnings as plain text for the editor's AI."""
    if not a["posts_scored"]:
        return "No social posts have numbers yet, so there is nothing to learn from. Keep stories and styles varied until there are."
    lines = [f"Bought social, {a['posts_scored']} posts with numbers. Score 1.0 = a typical post on that network; 2.0 = twice as good. Small samples are pulled toward 1.0."]
    for title, items in (("Works better than usual", a["best"]), ("Works worse than usual", a["worst"])):
        if items:
            lines.append(title + ": " + "; ".join(f"{i['feature'].replace('_', ' ')} = {i['value']} ({i['lift']:.2f}x, {i['n']} posts)" for i in items))
    if a["viral"]:
        lines.append("Went far (3x or more): " + " | ".join(f"[{v['platform']}] {v['text']}" for v in a["viral"]))
    return "\n".join(lines)


def folder() -> Path:
    from .. import desk as dk
    d = dk.data_dir() / "social"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write(desk, now: datetime) -> dict:
    a = analyse(desk, now)
    d = folder()
    (d / "learnings.json").write_text(json.dumps(a, indent=1))
    (d / "learnings.txt").write_text(words(a) + "\n")
    return a


def read() -> dict:
    try:
        return json.loads((folder() / "learnings.json").read_text())
    except (OSError, ValueError):
        return {"lifts": {}, "posts_scored": 0}
