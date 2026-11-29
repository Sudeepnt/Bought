"""Source types that are an API rather than a feed. Each returns (items, etag) like a feed would, and never raises for a
single bad record: a malformed or oversized payload is dropped. See each module's header for what its platform's terms say."""
from __future__ import annotations

MAX_PAYLOAD = 4 * 1024 * 1024        # an answer larger than this is dropped whole


def fetch(source, fetcher, cfg, conn, now, state, brief=None, settings=None):
    from . import github, hn, reddit, x
    mod = {"hn_api": hn, "github_rising": github, "x": x, "reddit": reddit}[source.type]
    return mod.fetch(source, fetcher, cfg, conn, now, state, brief=brief, settings=settings or {})


def json_of(status_data):
    """(status, bytes, headers) -> parsed JSON or None for anything that isn't a sane 200 answer."""
    import json
    status, data, _ = status_data
    if status != 200 or not data or len(data) > MAX_PAYLOAD:
        return None
    try:
        return json.loads(data)
    except ValueError:
        return None
