"""Original publication times for the daily paper, kept separate from feed times."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

# Earlier issues have date-only records. Never infer a time for those archives.
STRICT_FROM = "2026-12-31"


def instant(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Expected an original publication timestamp")
    stamp = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Original publication time needs a time zone")
    return stamp.astimezone(timezone.utc)


def in_window(stamp: datetime, now: datetime, due: datetime) -> bool:
    """A story must be known now and still current when the paper goes live."""
    return max(now, due).astimezone(timezone.utc) - timedelta(hours=24) <= stamp <= now


def require_dates(dates, ids, now, due):
    if not isinstance(dates, dict) or set(dates) != set(ids):
        raise ValueError("Original source dates must cover the issue")
    invalid = []
    for uid, value in dates.items():
        try:
            if in_window(instant(value), now, due):
                continue
        except (ValueError, OverflowError):
            pass
        invalid.append(uid)
    if invalid:
        raise ValueError("Original publication outside the last 24 hours or missing a precise time: "
                         + ", ".join(invalid))


class PublicationTime(HTMLParser):
    """Read only publication fields. Ignore edits, related links, video and comment dates."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.values = []
        self.ld = None

    def add(self, label, value):
        if isinstance(value, str) and value.strip():
            self.values.append((label, value[:100]))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
        if tag == "meta" and key in ("article:published_time", "datepublished", "pubdate",
                                     "parsely-pub-date", "og:article:published_time"):
            self.add(key, a.get("content"))
        elif tag == "time" and (key == "datepublished" or "pubdate" in a):
            self.add("time.datePublished", a.get("datetime"))
        elif tag == "script" and (a.get("type") or "").lower().split(";")[0].strip() == "application/ld+json":
            self.ld = []

    def handle_data(self, data):
        if self.ld is not None:
            self.ld.append(data)

    def handle_endtag(self, tag):
        if tag != "script" or self.ld is None:
            return
        data, self.ld = "".join(self.ld), None
        try:
            self.article(json.loads(data))
        except (ValueError, RecursionError):
            pass

    def article(self, node):
        if isinstance(node, list):
            for item in node:
                self.article(item)
        elif isinstance(node, dict):
            types = node.get("@type", [])
            types = types if isinstance(types, list) else [types]
            if any(str(t).rsplit("/", 1)[-1].lower().endswith(("article", "blogposting", "newsrelease"))
                   for t in types):
                self.add("article.datePublished", node.get("datePublished"))
            for field in ("@graph", "mainEntity"):
                if field in node:
                    self.article(node[field])

    def result(self):
        times = {}
        for key, raw in self.values:
            try:
                stamp = instant(raw)
            except (ValueError, OverflowError):
                continue
            times[stamp] = key
        if not times:
            return None, "no_original_timestamp"
        if max(times) - min(times) >= timedelta(minutes=1):
            return None, "conflicting_original_timestamps"
        # Equivalent publisher fields may differ in sub-minute precision.
        return min(times).isoformat(), times[min(times)]
