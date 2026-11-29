"""X (Twitter): posts from an allow-list of accounts, read as signals. Built, shipped OFF.

Terms, read 2026-11-27: docs.x.com/x-api/getting-started/pricing says pay-per-usage with no subscription: "$0.005 per
resource" for a post read, at most 3 million post reads a month, and "All resources are deduplicated within a 24-hour UTC
day window" (called a soft guarantee). The rate-limit page lists GET /2/users/:id/tweets at 10,000 per 15 minutes per app
with an app-only bearer token. X's developer agreement (developer.x.com, agreement and policy) could NOT be read: it answered
402 to an automated read. Read it yourself before switching this on, in particular on commercial use, showing posts off X,
storing them and deleting removed posts. Until then this adapter stays off.

How it spends: only the allow-listed accounts in pipeline/watch/accounts.yaml (x.accounts), each with since_id, never search.
Budget guard: x_monthly_budget_usd (0 = off, the default) and x_daily_cap_usd on the desk's Sources page; every read is
counted in `usage` once per post per UTC day, the way X bills; a request never asks for more posts than the money left
buys, and at the cap it stops, logs it in `usage_events` and the desk shows it.
"""
from __future__ import annotations

import calendar
import json
from datetime import datetime, timezone

from .. import keys, watchlists
from ..db import transaction
from ..ingest import Item
from ..text import untrusted
from . import json_of

MICRO = 1_000_000


def _micros(usd) -> int:
    try:
        return max(0, round(float(usd) * MICRO))
    except (TypeError, ValueError):
        return 0


def spent(conn, now: datetime) -> dict:
    day, month = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m")
    q = lambda where, arg: conn.execute(f"SELECT COUNT(*), COALESCE(SUM(cost_usd), 0) FROM usage WHERE platform='x' AND {where}", (arg,)).fetchone()
    d, m = q("day=?", day), q("substr(day, 1, 7)=?", month)
    return {"day_reads": d[0], "day_usd": round(d[1], 6), "month_reads": m[0], "month_usd": round(m[1], 6)}


def caps(settings: dict, now: datetime) -> tuple:
    """(monthly, daily) in micro-dollars. A daily cap of 0 means the month's budget spread over its days."""
    month = _micros(settings.get("x_monthly_budget_usd", "0"))
    daily = _micros(settings.get("x_daily_cap_usd", "0")) or (month // calendar.monthrange(now.year, now.month)[1])
    return month, min(daily, month)


def reads_left(conn, settings: dict, price_usd: float, now: datetime) -> int:
    """How many more posts may be read now without passing either cap. 0 when the guard is off (no budget)."""
    month, daily = caps(settings, now)
    price = _micros(price_usd)
    if not month or not price:
        return 0
    s = spent(conn, now)
    left = min(month - round(s["month_usd"] * MICRO), daily - round(s["day_usd"] * MICRO))
    return max(0, left // price)


def record(conn, ids, price_usd: float, now: datetime) -> int:
    """Count reads; a post already counted today costs nothing again. Returns how many were new (billed)."""
    day, at = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m-%dT%H:%M:%SZ")
    with transaction(conn):
        before = conn.total_changes
        conn.executemany("INSERT OR IGNORE INTO usage VALUES (?,?,?,?,?)", [(day, "x", str(i), price_usd, at) for i in ids])
        return conn.total_changes - before


def note(conn, now: datetime, event: str) -> None:
    with transaction(conn):
        conn.execute("INSERT INTO usage_events VALUES (?,?,?)", (now.strftime("%Y-%m-%dT%H:%M:%SZ"), "x", event[:300]))


def fetch(source, fetcher, cfg, conn, now, state, brief=None, settings=None):
    settings = settings or {}
    token = keys.get(source.key_env or "X_BEARER_TOKEN")
    if not token:
        raise PermissionError("needs X_BEARER_TOKEN (Sources page)")
    if not caps(settings, now)[0]:
        raise PermissionError("x_monthly_budget_usd is 0: X reads are off")
    price = cfg.x_price_per_read_usd
    headers = {"Authorization": f"Bearer {token}"}
    items = []
    for handle in watchlists.load("accounts")["x"]["accounts"]:
        left = reads_left(conn, settings, price, now)
        if left < 5:                                         # the endpoint returns at least 5: asking would pass the cap
            note(conn, now, f"stopped at the cap: {spent(conn, now)}")
            break
        uid = _user_id(conn, fetcher, source, handle, headers, price, now, settings)
        if not uid:
            continue
        key = f"x-since:{handle}"
        row = conn.execute("SELECT etag FROM fetch_state WHERE source=?", (key,)).fetchone()
        params = {"max_results": str(min(100, left)), "tweet.fields": "created_at,public_metrics,entities", "exclude": "replies,retweets"}
        if row and row["etag"]:
            params["since_id"] = row["etag"]
        data = json_of(fetcher.api_get(f"{source.url}/users/{uid}/tweets", params=params, headers=headers))
        posts = [p for p in (data.get("data") if isinstance(data, dict) else None) or [] if isinstance(p, dict) and str(p.get("id", "")).isdigit()]
        posts = posts[:left]
        record(conn, [p["id"] for p in posts], price, now)
        for p in posts:
            links = [u.get("expanded_url") or u.get("url") for u in ((p.get("entities") or {}).get("urls") or []) if isinstance(u, dict)]
            m = p.get("public_metrics") or {}
            try:
                posted = datetime.strptime(str(p.get("created_at", ""))[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
            except ValueError:
                posted = now
            items.append(Item(title=untrusted(p.get("text"), 280), link=f"https://x.com/{handle}/status/{p['id']}", published=posted, summary=untrusted(p.get("text"), 280),
                              author=handle, post_id=p["id"], links=[l for l in links if isinstance(l, str)],
                              metrics={"likes": m.get("like_count", 0), "reposts": m.get("retweet_count", 0), "replies": m.get("reply_count", 0)}))
        if posts:
            newest = max(posts, key=lambda p: int(p["id"]))["id"]
            with transaction(conn):
                conn.execute("INSERT OR REPLACE INTO fetch_state (source, etag, last_ok_at) VALUES (?,?,?)", (key, newest, now.strftime("%Y-%m-%dT%H:%M:%SZ")))
    return items, None


def _user_id(conn, fetcher, source, handle, headers, price, now, settings):
    key = f"x-user:{handle}"
    row = conn.execute("SELECT etag FROM fetch_state WHERE source=?", (key,)).fetchone()
    if row and row["etag"]:
        return row["etag"]
    if reads_left(conn, settings, price, now) < 1:
        return None
    data = json_of(fetcher.api_get(f"{source.url}/users/by/username/{handle}", headers=headers))
    record(conn, [f"user:{handle}"], price, now)                # counted like a read: we don't know X's price for it, so assume the same
    uid = ((data or {}).get("data") or {}).get("id") if isinstance(data, dict) else None
    if uid and str(uid).isdigit():
        with transaction(conn):
            conn.execute("INSERT OR REPLACE INTO fetch_state (source, etag, last_ok_at) VALUES (?,?,?)", (key, str(uid), now.strftime("%Y-%m-%dT%H:%M:%SZ")))
        return str(uid)
    return None
