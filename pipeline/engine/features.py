"""What is known about a story before anyone reads it. {feature: value}, small values so no single one dominates."""
from __future__ import annotations

import math
import re

from ..editorial.store import find_names
from ..funnel.publish import ORDER, SECTIONS

MONEY = re.compile(r"[$€£₹¥]\s?\d|\b\d[\d.,]*\s?(million|billion|trillion|crore|bn|mn)\b", re.I)
KINDS = {"cat": "category", "topic": "topic", "name": "name", "src": "source", "shape": "headline"}


def category(value: str) -> str:
    return SECTIONS.get(value, value or "")


def subjects(x: dict) -> list:
    return [k for k in x if k.startswith(("topic:", "name:"))]


def describe(title: str, section: str, source: str, *, brief=None, freshness=None, outlets=1, velocity=0.0) -> dict:
    title = " ".join(str(title or "").split())
    x = {f"cat:{category(section)}": 1.0, f"src:{source}": 1.0}
    topics = []
    if brief is not None:
        topics = sorted({k.casefold() for name, patterns in brief._compiled.items() for k, p in zip(brief.keywords[name], patterns) if p.search(title)})
    names = [n for n, _ in find_names(title, "") if n.casefold() not in topics][:4]
    topics = sorted(topics, key=lambda t: (-len(t), t))[:4]       # the longest are the most specific
    for kind, values in (("topic", topics), ("name", names)):
        for v in values:
            x[f"{kind}:{v}"] = round(1 / math.sqrt(len(values)), 4)
    words = len(title.split())
    for shape, there in (("number", bool(re.search(r"\d", title))), ("money", bool(MONEY.search(title))), ("question", title.endswith("?")),
                         ("short", words <= 7), ("long", words >= 14)):
        if there:
            x[f"shape:{shape}"] = 0.5
    if outlets and outlets > 1:
        x["outlets"] = round(min(1.0, math.log2(outlets) / 3), 4)
    if velocity:
        x["trend"] = round(min(1.0, velocity / 4), 4)
    if freshness is not None:
        x["fresh"] = round(max(0.0, min(1.0, freshness)) * 0.5, 4)
    return x


def words(feature: str) -> str:
    """A feature as the owner reads it."""
    kind, _, value = feature.partition(":")
    if kind == "shape":
        return {"number": "a number in the headline", "money": "money in the headline", "question": "a question as headline",
                "short": "a short headline", "long": "a long headline"}.get(value, value)
    if not value:
        return {"outlets": "covered by several outlets", "trend": "talked about on social media", "fresh": "very fresh news"}.get(kind, kind)
    return value.capitalize() if kind == "topic" and value.islower() and value not in ("ai", "eu", "ipo") else value.upper() if kind == "topic" and len(value) <= 3 else value


__all__ = ["ORDER", "KINDS", "category", "describe", "subjects", "words"]
