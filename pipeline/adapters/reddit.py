"""Reddit: new posts in watched subreddits, read as signals. Built, shipped OFF, and it refuses to run without approval.

Terms, 2026-11-27: Reddit's own pages (redditinc.com Data API Terms, the Reddit Data API wiki, the developer platform help)
could NOT be read: they refused automated reads (blocked or 403). What we were told and could not confirm: Reddit requires
approval and a written agreement for commercial use, and may not accept new API applications. So this adapter needs all of:
REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET and REDDIT_USER_AGENT for an app Reddit approved, AND the owner ticking "Reddit
approved our use" on the Sources page (setting reddit_approved). No unofficial endpoint, no scraping, no workaround.
It uses the official OAuth endpoints only (www.reddit.com/api/v1/access_token, oauth.reddit.com).
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone

from .. import keys, watchlists
from ..ingest import Item
from ..text import untrusted
from . import json_of


def ready(settings: dict) -> str:
    """'' when it may run, else why not."""
    missing = [k for k in ("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USER_AGENT") if not keys.get(k)]
    if missing:
        return f"needs approved Reddit credentials ({', '.join(missing)})"
    if str(settings.get("reddit_approved", "0")) != "1":
        return "Reddit's approval is not confirmed on the Sources page"
    return ""


def fetch(source, fetcher, cfg, conn, now, state, brief=None, settings=None):
    why = ready(settings or {})
    if why:
        raise PermissionError(why)
    ua = keys.get("REDDIT_USER_AGENT")
    basic = base64.b64encode(f"{keys.get('REDDIT_CLIENT_ID')}:{keys.get('REDDIT_CLIENT_SECRET')}".encode()).decode()
    tok = json_of(fetcher.api_post("https://www.reddit.com/api/v1/access_token", data={"grant_type": "client_credentials"},
                                   headers={"Authorization": f"Basic {basic}", "User-Agent": ua}))
    token = (tok or {}).get("access_token") if isinstance(tok, dict) else None
    if not token:
        raise PermissionError("Reddit refused the credentials")
    items = []
    for sub in watchlists.load("accounts")["reddit"]["subreddits"]:
        data = json_of(fetcher.api_get(f"{source.url}/r/{sub}/new", params={"limit": "50", "raw_json": "1"}, headers={"Authorization": f"Bearer {token}", "User-Agent": ua}))
        for child in (((data or {}).get("data") or {}).get("children") or []) if isinstance(data, dict) else []:
            p = (child or {}).get("data") if isinstance(child, dict) else None
            if not isinstance(p, dict) or not str(p.get("id", "")).isalnum() or p.get("over_18"):
                continue
            link = p.get("url_overridden_by_dest") or p.get("url")
            created = p.get("created_utc") if isinstance(p.get("created_utc"), (int, float)) else None
            items.append(Item(title=untrusted(p.get("title"), 280), link=f"https://www.reddit.com/r/{sub}/comments/{p['id']}/", summary=untrusted(p.get("title"), 280),
                              published=datetime.fromtimestamp(created, timezone.utc) if created else now, author=untrusted(p.get("author"), 40),
                              post_id=p["id"], links=[link] if isinstance(link, str) else [],
                              metrics={"score": p.get("score", 0) if isinstance(p.get("score"), int) else 0, "replies": p.get("num_comments", 0) if isinstance(p.get("num_comments"), int) else 0}))
    return items, None
