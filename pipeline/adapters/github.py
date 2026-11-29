"""GitHub, new and rising: repositories created in the last few days that gain stars fast (REST search API).

Terms, read 2026-11-27 (docs.github.com): with a token 5,000 requests an hour and 30 search requests a minute; a 304 answer
to a conditional request (ETag) made with the Authorization header doesn't count against the primary limit. The API terms
forbid excessive requests, sharing tokens to beat limits and using the API for spam; GitHub offers paid access for resale.
We make one search per fast run with a read-only token, send If-None-Match, stop when the remaining count is 0, and link to
the repository. Releases of watched repos come from their public releases.atom feeds (no token), see sources.live.yaml.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .. import keys
from ..ingest import Item
from ..text import untrusted
from . import MAX_PAYLOAD


def fetch(source, fetcher, cfg, conn, now, state, brief=None, settings=None):
    import json
    token = keys.get(source.key_env or "GITHUB_TOKEN")
    if not token:
        raise PermissionError("needs a GitHub token (Sources page, GITHUB_TOKEN)")
    since = (now - timedelta(days=cfg.github_rising_days)).strftime("%Y-%m-%d")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if state and state["etag"]:
        headers["If-None-Match"] = state["etag"]
    status, data, h = fetcher.api_get(source.url, params={"q": f"created:>{since} stars:>20", "sort": "stars", "order": "desc", "per_page": "30"}, headers=headers)
    if status == 304:
        return None, state["etag"]
    if status in (403, 429):
        raise PermissionError(f"GitHub rate limit (resets {h.get('x-ratelimit-reset', '?')})")
    if status != 200 or len(data or b"") > MAX_PAYLOAD:
        raise ValueError(f"GitHub search answered {status}")
    try:
        body = json.loads(data)
    except ValueError:
        raise ValueError("GitHub search answer was not JSON") from None
    items = []
    for r in (body.get("items") if isinstance(body, dict) else None) or []:
        if not isinstance(r, dict) or not isinstance(r.get("stargazers_count"), int):
            continue
        try:
            created = datetime.strptime(str(r.get("created_at")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        days = max(0.25, (now - created).total_seconds() / 86400)
        if r["stargazers_count"] / days < cfg.github_rising_stars_per_day:
            continue
        name, url = untrusted(r.get("full_name"), 140), r.get("html_url")
        if not name or not isinstance(url, str) or not url.startswith("https://github.com/"):
            continue
        desc = untrusted(r.get("description"), 200)
        items.append(Item(title=f"{name}: {desc}" if desc else name, link=url, published=now, summary=desc))
    return items, h.get("etag")
