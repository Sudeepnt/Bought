"""Conservatively skip likely repeats during intake. Editors still check the actual event."""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date as Date, timedelta

from ..text import title_tokens


@dataclass(frozen=True)
class Report:
    uid: str
    title: frozenset
    words: frozenset
    anchors: frozenset


def describe(uid, headline, text):
    title = title_tokens(headline or '')
    opening = (text or '').split()[:140]
    names = title_tokens(' '.join(t for t in opening if re.match('[^a-zA-Z0-9]*[A-Z0-9]', t)))
    return Report(uid, title, title | title_tokens(' '.join(opening)), title | names)


def recent_reports(public, issue):
    """Compare against the recent public editions, including their video stories."""
    day = Date.fromisoformat(issue)
    for back in range(1, 4):
        path = public / 'issues' / (day - timedelta(days=back)).isoformat() / 'issue.json'
        if not path.is_file():
            continue
        for i, article in enumerate(json.loads(path.read_text()).get('stories', [])):
            body = article.get('body') or []
            parts = [article.get('dek'), article.get('why')] + (body if isinstance(body, list) else [body])
            yield describe(article.get('uid') or f'{path.parent.name}#{i+1}', article.get('t'),
                           ' '.join(t for t in parts if isinstance(t, str)))


class EventCheck:
    """Weight specific words more than feed boilerplate or repeated company names."""

    def __init__(self, reports):
        frequency = Counter(term for r in reports for term in r.words)
        weights = {term: math.log((len(reports)+1)/(count+1))**1.4
                   for term, count in frequency.items() if len(term) > 1 and count < max(3, len(reports)/3)}
        self.weights = weights
        self.norm = {r: math.sqrt(sum(weights.get(k, 0) * (4 if k in r.title else 1) for k in sorted(r.words)))
                     for r in reports}

    def match(self, candidate, prior):
        if not candidate.title or not self.norm[candidate]:
            return None
        for other in prior:
            if not other.title or not self.norm[other]:
                continue
            shared = candidate.words & other.words
            if len(shared) < 5:
                continue
            anchors = (candidate.anchors & other.anchors) & self.weights.keys()
            if len(anchors) < 4:
                continue
            # A common company, or background paragraphs about the same industry,
            # do not establish a shared event. Require headline evidence as well.
            coverage = max(len(shared & r.title) / len(r.title) for r in (candidate, other))
            if coverage < 0.45:
                continue
            total = sum(self.weights.get(k, 0) * (2 if k in candidate.title else 1) *
                        (2 if k in other.title else 1) for k in sorted(shared))
            score = total / (self.norm[candidate] * self.norm[other])
            if score >= 0.235 or (score >= 0.19 and len(anchors) >= 5 and coverage >= 0.5):
                return dict(id=other.uid, similarity=round(score, 4),
                            shared_terms=sorted(anchors, key=lambda k: (-self.weights[k], k))[:8])
        return None
