"""Score the stories, size the categories, pick 65, split them into the paper and its spares. Pure functions.

A story here is a dict with id, category (paper name), source, base (today's score) and x (features); score() adds the rest.
"""
from __future__ import annotations

from . import tuning as T
from .features import ORDER, subjects
from .learn import predict


def score(stories: list, model) -> list:
    """Today's score plus, as far as the evidence reaches, predicted interest and a little for the unknown."""
    trust = (model or {}).get("trust", 0.0)
    for s in stories:
        s["interest"], s["unknown"], s["parts"] = predict(model, s["x"])
        points = max(-T.INTEREST_CAP, min(T.INTEREST_CAP, T.INTEREST_POINTS * s["interest"]))
        s["interest_points"], s["explore_points"] = trust * points, trust * T.EXPLORE_POINTS * s["unknown"]
        s["score"] = s["base"] + s["interest_points"] + s["explore_points"]
    return sorted(stories, key=lambda s: (-s["score"], s["id"]))


def bucket(ranked: list, size: int = T.BUCKET, keep: int = T.BUCKET_MIN) -> list:
    """The best `size`, with `keep` places for the best of every category. Fewer stories stay fewer: nothing is padded."""
    counts, kept = {}, set()
    for s in ranked:
        if counts.get(s["category"], 0) < keep:
            counts[s["category"]] = counts.get(s["category"], 0) + 1
            kept.add(s["id"])
    room = size - len(kept)
    for s in ranked:
        if room <= 0:
            break
        if s["id"] not in kept:
            kept.add(s["id"])
            room -= 1
    return [s for s in ranked if s["id"] in kept][:max(size, 0)]


def even(total: int = T.PAPER, categories=ORDER) -> dict:
    return {c: total // len(categories) + (i < total % len(categories)) for i, c in enumerate(categories)}


def floors(minimum: int = T.MIN_PER_CATEGORY) -> dict:
    return {c: max(minimum, T.FILM_FLOORS.get(c, 0)) for c in ORDER}


def sizes(previous, model, minimum: int = T.MIN_PER_CATEGORY, total: int = T.PAPER) -> dict:
    """How many places each category gets. Starts even; reader interest moves it, at most SIZE_STEP an issue, within the limits."""
    now = dict(previous) if previous and set(previous) == set(ORDER) and sum(previous.values()) == total else even(total)
    model, least = model or {}, floors(minimum)
    learned = {c: model.get("categories", {}).get(c, (model.get("features", {}).get(f"cat:{c}") or {}).get("effect", 0.0)) for c in ORDER}
    pull = {c: max(0.2, 1 + model.get("trust", 0.0) * T.SIZE_GAIN * learned[c]) for c in ORDER}
    low, high = 0.0, total / min(pull.values())
    for _ in range(40):                                       # the scale at which the goals, within their limits, fill the paper
        scale = (low + high) / 2
        goal = {c: min(T.MAX_PER_CATEGORY, max(least[c], scale * pull[c])) for c in ORDER}
        low, high = (scale, high) if sum(goal.values()) < total else (low, scale)
    moved = {c: 0 for c in ORDER}
    while True:
        up = [c for c in ORDER if now[c] < T.MAX_PER_CATEGORY and moved[c] < T.SIZE_STEP]
        down = [c for c in ORDER if now[c] > least[c] and moved[c] > -T.SIZE_STEP]
        if not up or not down:
            return now
        to, away = max(up, key=lambda c: (now[c] < least[c], goal[c] - now[c])), max(down, key=lambda c: now[c] - goal[c])
        # below the minimum always moves; otherwise only when it brings both closer to their goal
        if to == away or (now[to] >= least[to] and (goal[to] - now[to] <= 0.5 or now[away] - goal[away] <= 0.5)):
            return now
        now[to] += 1
        now[away] -= 1
        moved[to] += 1
        moved[away] -= 1


def _repeat(count: int, free: int) -> float:
    return (1 - T.REPEAT_FLOOR) * T.REPEAT_DECAY ** max(0, count - free) + T.REPEAT_FLOOR


class _Variety:
    def __init__(self):
        self.sources, self.subjects = {}, {}

    def value(self, s) -> float:
        m = _repeat(self.sources.get(s["source"], 0), T.FREE_SOURCE)
        m *= min((_repeat(self.subjects.get(k, 0), T.FREE_SUBJECT) for k in subjects(s["x"])), default=1.0)
        return s["score"] * m if s["score"] > 0 else s["score"]

    def add(self, s) -> None:
        self.sources[s["source"]] = self.sources.get(s["source"], 0) + 1
        for k in subjects(s["x"]):
            self.subjects[k] = self.subjects.get(k, 0) + 1


def _take(pool: list, n: int, limit: dict, variety: _Variety, counts=None) -> list:
    counts, out = dict(counts or {}), []
    while len(out) < n:
        room = [s for s in pool if counts.get(s["category"], 0) < limit.get(s["category"], 0)]
        if not room:
            break
        best = max(room, key=lambda s: (variety.value(s), s["id"]))
        pool.remove(best)
        out.append(best)
        variety.add(best)
        counts[best["category"]] = counts.get(best["category"], 0) + 1
    return out


def choose(ranked: list, size: dict, minimum: int = T.MIN_PER_CATEGORY, paper: int = T.PAPER, total: int = T.PICK) -> tuple:
    """(paper, spares). Every category's minimum first, then the best up to each size, then the best of the rest so a thin
    category never leaves the paper short. Spares: at least one for every category that has one, then by category size."""
    pool, variety, names = list(ranked), _Variety(), sorted({s["category"] for s in ranked})
    count = lambda rows: {c: sum(s["category"] == c for s in rows) for c in names}
    main = _take(pool, paper, {c: floors(minimum).get(c, minimum) for c in names}, variety)
    for limit in (size, {c: T.MAX_PER_CATEGORY for c in names}, {c: paper for c in names}):
        main += _take(pool, paper - len(main), {c: max(limit.get(c, 0), 0) for c in names}, variety, count(main))
    room = total - paper
    spares = _take(pool, room, {c: 1 for c in names}, variety)
    share = {c: max(1, round(room * n / max(1, len(main)))) for c, n in count(main).items()}
    spares += _take(pool, room - len(spares), share, variety, count(spares))
    spares += _take(pool, room - len(spares), {c: room for c in names}, variety, count(spares))
    return main, spares


def prefer_pictures(main: list, spares: list) -> tuple:
    """A story without a usable picture changes places with a spare of its own category that has one. No category changes size."""
    main, spares = list(main), list(spares)
    for i in sorted((i for i, s in enumerate(main) if s.get("picture") is False), key=lambda i: main[i]["score"]):
        j = next((j for j, s in enumerate(spares) if s["category"] == main[i]["category"] and s.get("picture")), None)
        if j is not None:
            main[i], spares[j] = spares[j], main[i]
    return main, spares


def arrange(main: list) -> list:
    """The paper's order. The first 30 are the films' stories, ten for each film's subject where there are enough, stories with
    a picture before those without. They come category by category in turn, best first. Every category keeps at least one story
    for the text sections after them (edition_contract)."""
    order = lambda s: (s.get("picture") is False, -s["score"], s["id"])
    left = {}
    for s in sorted(main, key=order):
        left.setdefault(s["category"], []).append(s)
    back = [q.pop() for q in left.values() if len(q) > 1]
    front = []
    for film in T.FILMS:
        front += sorted((s for c in film for s in left.get(c, [])), key=order)[:T.FILM_STORIES]
    taken = {s["id"] for s in front + back}
    front += sorted((s for s in main if s["id"] not in taken), key=order)[:T.FRONT - len(front)]
    taken = {s["id"] for s in front}
    queues, turns = {}, []
    for s in sorted(front, key=lambda s: (-s["score"], s["id"])):
        q = queues.setdefault(s["category"], [])
        turns.append((len(q), len(turns), s))
        q.append(s)
    return [s for _, _, s in sorted(turns, key=lambda t: t[:2])] + sorted((s for s in main if s["id"] not in taken), key=lambda s: (-s["score"], s["id"]))


def reason(s: dict, kept: bool = True) -> str:
    """Why, in a few words, from the numbers that decided."""
    from .features import words
    good = [k for k, v in sorted(s.get("parts", {}).items(), key=lambda kv: -kv[1]) if v > 0.15 and not k.startswith("shape:")][:2]
    if kept and s.get("interest_points", 0) >= 0.5 and good:
        return "Readers like " + " and ".join(words(k) for k in good)
    if s.get("interest_points", 0) <= -0.5:
        bad = [k for k, v in sorted(s.get("parts", {}).items(), key=lambda kv: kv[1]) if v < -0.15 and not k.startswith("shape:")][:2]
        if bad:
            return "Readers do less with " + " and ".join(words(k) for k in bad)
    if not kept:
        return "Other stories scored higher"
    if s.get("explore_points", 0) >= 0.5 and s.get("unknown", 0) >= 0.8:
        return "Something new to try"
    return "Trusted source and fresh"
