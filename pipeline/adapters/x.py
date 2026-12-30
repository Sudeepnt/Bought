"""X (Twitter): posts from an allow-list of accounts, read as signals. Off until the owner adds a key and a budget on Sources.

Terms, read 2026-11-27: docs.x.com/x-api/getting-started/pricing says pay-per-usage with no subscription: "$0.005 per
resource" for a post read, at most 3 million post reads a month, and "All resources are deduplicated within a 24-hour UTC
day window" (called a soft guarantee). The rate-limit page lists GET /2/users/:id/tweets at 10,000 per 15 minutes per app
with an app-only bearer token. The owner accepts X's developer agreement when they make the key. X's guidelines ask for removed
posts to go within 24 hours, so an X post is kept for one day only (signals.py) and its text is never shown on the site.

How it spends: only the allow-listed accounts in pipeline/watch/accounts.yaml (x.accounts), each with since_id, never search.
The first read of an account takes at most its 10 newest posts of the last day.
Budget guard: x_monthly_budget_usd (0 = off, the default) and x_daily_cap_usd in the desk's settings table; every read is
counted in `usage` once per post per UTC day, the way X bills; a request never asks for more posts than the money left
buys, and at the cap it stops, logs it in `usage_events` and the desk shows it.
"""
from __future__ import annotations

import calendar
from datetime import datetime, timedelta, timezone

from .. import keys, watchlists
from ..db import transaction
from ..ingest import Item
from ..text import untrusted
from . import json_of

MICRO = 1_000_000
REFUSED = {401: "X refused the key (401)", 402: "the X account has no credit left (402)", 403: "X does not allow this key to read posts (403)", 429: "X asked us to slow down (429)"}


def accounts() -> list:
    return watchlists.load("accounts")["x"]["accounts"]


def _ask(fetcher, url, headers, params=None):
    """The answer as a dict. A refused key, no credit or a rate limit raises, so the desk can say so; one bad account does not."""
    got = fetcher.api_get(url, params=params, headers=headers)
    if got[0] in REFUSED:
        raise PermissionError(REFUSED[got[0]])
    data = json_of(got)
    return data if isinstance(data, dict) else {}


def check(conn, fetcher, cfg, url: str, token: str, now: datetime) -> None:
    """Before a key is saved: look one of our accounts up with it (counted, and its id is kept). Raises with what is wrong."""
    handle = accounts()[0]
    if not _look_up(conn, fetcher, url, handle, {"Authorization": f"Bearer {token}"}, cfg.x_price_per_user_usd, now):
        raise PermissionError(f"X did not answer for @{handle}. Try again")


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
        raise PermissionError("needs X_BEARER_TOKEN (bought.env)")
    if not caps(settings, now)[0]:
        raise PermissionError("x_monthly_budget_usd is 0: X reads are off")
    price = cfg.x_price_per_read_usd
    headers = {"Authorization": f"Bearer {token}"}
    items = []
    try:
        for handle in accounts():
            left = reads_left(conn, settings, price, now)
            if left < 5:                                         # the endpoint returns at least 5: asking would pass the cap
                note(conn, now, f"stopped at the cap: {spent(conn, now)}")
                break
            uid = _user_id(conn, fetcher, source, handle, headers, cfg.x_price_per_user_usd, now, settings)
            left = reads_left(conn, settings, price, now)            # the lookup may have used some
            if not uid or left < 5:
                continue
            key = f"x-since:{handle}"
            row = conn.execute("SELECT etag FROM fetch_state WHERE source=?", (key,)).fetchone()
            params = {"max_results": str(min(100, left)), "tweet.fields": "created_at,public_metrics,entities", "exclude": "replies,retweets"}
            if row and row["etag"]:
                params["since_id"] = row["etag"]
            else:
                params["max_results"] = str(min(10, left))
                params["start_time"] = (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
            data = _ask(fetcher, f"{source.url}/users/{uid}/tweets", headers, params)
            posts = [p for p in data.get("data") or [] if isinstance(p, dict) and str(p.get("id", "")).isdigit()]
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
    except PermissionError as ex:                                # X refused part-way: keep what was already read and paid for
        if not items:
            raise
        note(conn, now, f"stopped early: {ex}")
    return items, None


def _user_id(conn, fetcher, source, handle, headers, price, now, settings):
    key = f"x-user:{handle}"
    row = conn.execute("SELECT etag FROM fetch_state WHERE source=?", (key,)).fetchone()
    if row and row["etag"]:
        return row["etag"]
    if reads_left(conn, settings, price, now) < 1:
        return None
    return _look_up(conn, fetcher, source.url, handle, headers, price, now)


def _look_up(conn, fetcher, url, handle, headers, price, now):
    key = f"x-user:{handle}"
    data = _ask(fetcher, f"{url}/users/by/username/{handle}", headers)
    record(conn, [f"user:{handle}"], price, now)
    uid = (data.get("data") or {}).get("id")
    if uid and str(uid).isdigit():
        with transaction(conn):
            conn.execute("INSERT OR REPLACE INTO fetch_state (source, etag, last_ok_at) VALUES (?,?,?)", (key, str(uid), now.strftime("%Y-%m-%dT%H:%M:%SZ")))
        return str(uid)
    return None
