"""Hacker News, early: stories in their first hours, through Algolia's HN search API (hn.algolia.com/api/v1/search_by_date).

Terms, read 2026-11-27: the official HN API (github.com/HackerNews/API, MIT licence) says "There is currently no rate limit".
Algolia's API page did not load for review; its search endpoint answered. We make one request per fast run (every few
minutes), keep the title and the link only, and send readers to the article itself.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..ingest import Item
from ..text import untrusted
from . import json_of


def fetch(source, fetcher, cfg, conn, now, state, brief=None, settings=None):
    since = int((now - timedelta(hours=cfg.hn_early_hours)).timestamp())
    data = json_of(fetcher.api_get(source.url, params={"tags": "story", "numericFilters": f"created_at_i>{since}", "hitsPerPage": "200"}))
    if not isinstance(data, dict) or not isinstance(data.get("hits"), list):
        raise ValueError("the HN search answer was not the expected JSON")
    items = []
    for h in data["hits"][:500]:
        if not isinstance(h, dict):
            continue
        title = untrusted(h.get("title"), 300)
        points = h.get("points") if isinstance(h.get("points"), int) else 0
        created = h.get("created_at_i") if isinstance(h.get("created_at_i"), int) else None
        oid = str(h.get("objectID") or "")
        if not title or created is None or not oid.isdigit():
            continue
        on_brief = bool(brief and brief.hits(title))
        if points < cfg.hn_early_points and not on_brief:
            continue
        url = h.get("url") if isinstance(h.get("url"), str) and h["url"].startswith(("http://", "https://")) else f"https://news.ycombinator.com/item?id={oid}"
        items.append(Item(title=title, link=url, published=datetime.fromtimestamp(created, timezone.utc), summary=""))
    return items, None
