"""Text as it should be spoken. The voice reads "$20M" as "20 M", so money and big counts are written out before speaking.
Captions and the page keep the short form."""
from __future__ import annotations

import re

SCALE = {"k": "thousand", "m": "million", "b": "billion", "bn": "billion", "t": "trillion"}
CURRENCY = {"$": "dollars", "€": "euros", "£": "pounds"}
NUMBER = r"\d[\d,]*(?:\.\d+)?"
MONEY = re.compile(rf"(~)?([$€£])\s?({NUMBER})\s?(bn|[KkMmBbTt])?(?![A-Za-z0-9])(\+)?")
BARE = re.compile(rf"(?<![A-Za-z0-9$€£.])({NUMBER})(bn|M|B)(?![A-Za-z0-9])(\+)?")      # a count with no currency: 125B, 3.5M


def spoken(text: str) -> str:
    def money(m):
        about, sign, n, scale, plus = m.groups()
        words = " ".join(w for w in (n, SCALE.get((scale or "").lower()), CURRENCY[sign]) if w)
        return ("about " if about else "") + ("over " if plus else "") + words

    def bare(m):
        n, scale, plus = m.groups()
        return ("over " if plus else "") + f"{n} {SCALE[scale.lower()]}"

    return BARE.sub(bare, MONEY.sub(money, str(text or "")))
