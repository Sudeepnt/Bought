"""Keep dollar denominations tied to the amount in each original report."""
from __future__ import annotations

from decimal import Decimal
import re


RULE = ("Keep the source's dollar label on each amount, including in figures and scripts. "
        "Write $1bn as $1 billion. Never add A$, US$ or another denomination from geography, "
        "or strip a stated prefix such as NZ$.")

# The empty code is intentional. A bare dollar sign does not imply USD.
_LABELS = {
    "": ("$", "dollar"),
    "AUD": ("A$", "AU$", "AUD", "Australian dollar"),
    "USD": ("US$", "USD", "US dollar", "U.S. dollar", "American dollar"),
    "NZD": ("NZ$", "NZD", "New Zealand dollar"),
    "CAD": ("C$", "CA$", "CAD", "Canadian dollar"),
    "HKD": ("HK$", "HKD", "Hong Kong dollar"),
    "SGD": ("S$", "SG$", "SGD", "Singapore dollar"),
    "TWD": ("NT$", "TWD", "New Taiwan dollar"),
}
_CODES = {name.casefold(): code for code, names in _LABELS.items() for name in names}
_SCALE = {"k": 3, "thousand": 3, "m": 6, "mn": 6, "million": 6, "b": 9, "bn": 9,
          "billion": 9, "t": 12, "tn": 12, "trillion": 12}
_NUMBER = r"\d+(?:,\d{3})*(?:\.\d+)?"
_UNIT = r"(?:\s*(?:" + "|".join(_SCALE) + r")\b)?"
_PREFIX = "|".join(re.escape(k) for k in _CODES if not k.endswith("dollar"))
_SUFFIX = "|".join(re.escape(k) for k in _CODES if not k.endswith("$"))
# Also used by the front page so extracting a figure cannot turn NZ$90m into $90.
DOLLAR_FIGURE = rf"(?<!\w)(?:{_PREFIX})\s*{_NUMBER}{_UNIT}"
_PREFIXED = re.compile(rf"(?<!\w)({_PREFIX})\s*({_NUMBER})({_UNIT})", re.I)
_NAMED = re.compile(rf"\b({_NUMBER}|one|a(?=\s+(?:\w+\s+){{0,3}}dollars?\b))({_UNIT})\s+({_SUFFIX})s?\b", re.I)
_NAMES = "|".join(re.escape(k) for k in _CODES if k.endswith(" dollar"))
_SPOKEN = re.compile(rf"\b({_NAMES})s?\b", re.I)


def has_dollars(fields):
    return any(pattern.search(field) for field in fields if field for pattern in (_PREFIXED, _NAMED, _SPOKEN))


def _amounts(text):
    for pattern in (_PREFIXED, _NAMED):
        for match in pattern.finditer(text):
            if pattern is _PREFIXED:
                label, value, scale = match.groups()
            else:
                value, scale, label = match.groups()
            n = Decimal(value.replace(",", "")) if value[0].isdigit() else Decimal(1)
            yield n.scaleb(_SCALE.get(scale.strip().lower(), 0)), _CODES[label.casefold()], match


def require_dollar_labels(uid, evidence, *fields):
    """Check currency qualifiers, without treating calculated bare totals as new currencies."""
    if not has_dollars(fields):
        return
    known = {}
    for amount, code, _ in _amounts(evidence):
        known.setdefault(amount, set()).add(code)
    labels = {code for codes in known.values() for code in codes}
    for text in fields:
        if not text:
            continue
        for amount, code, match in _amounts(text):
            if (code or amount in known) and code not in known.get(amount, ()):
                raise ValueError(f"{uid}: dollar label for {match[0]!r} differs from the source. {RULE}")
        # In spoken scripts the number can be entirely in words.
        for match in _SPOKEN.finditer(text):
            code = _CODES[match[1].casefold()]
            if code and code not in labels:
                raise ValueError(f"{uid}: no source amount in {code}. {RULE}")
