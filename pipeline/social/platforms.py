"""One small adapter per network: configured(), post(...), metrics(...). Plain HTTPS with the standard library; `http` can be swapped in tests.
Keys come from the environment (/etc/bought/bought.env on the server) under the names the key checklist uses. No key: configured() is False
and nothing is ever sent. Written from each network's documentation: the first live post on a network is its real test."""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 30


class PostError(Exception):
    pass


def env(*names: str) -> str:
    for n in names:
        v = (os.environ.get(n) or "").strip()
        if v:
            return v
    return ""


def fetch_bytes(url: str, limit: int = 3_000_000) -> bytes | None:
    """A picture as bytes (https only, capped), or None."""
    if not url.startswith("https://"):
        return None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "BoughtSocial/1.0"}), timeout=TIMEOUT) as r:
            return r.read(limit + 1)[:limit]
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


def http(method: str, url: str, headers: dict | None = None, body=None, raw: bytes | None = None, timeout: int = TIMEOUT):
    """(status, json or {}, headers). A 4xx/5xx comes back as a status, not an exception."""
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    h = {"User-Agent": "BoughtSocial/1.0", **(headers or {})}
    if body is not None:
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            payload, status, hdrs = r.read(), r.status, dict(r.headers)
    except urllib.error.HTTPError as e:
        payload, status, hdrs = e.read(), e.code, dict(e.headers)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise PostError(f"could not reach {urllib.parse.urlsplit(url).hostname}: {type(e).__name__}") from None
    try:
        return status, json.loads(payload or b"{}"), hdrs
    except ValueError:
        return status, {"raw": payload[:200].decode("utf-8", "replace")}, hdrs


def _ok(status: int, body: dict, what: str):
    if status >= 300:
        msg = body.get("message") or body.get("detail") or body.get("title") or body.get("description") or body.get("error") or str(body)[:160]
        raise PostError(f"{what}: {status} {str(msg)[:200]}")
    return body


def with_link(text: str, link: str) -> str:
    return text.replace("{link}", link)


class Bluesky:
    name = "bluesky"

    def __init__(self, request=http):
        self.http, self.handle, self.password = request, env("CONNECT_BLUESKY_HANDLE"), env("CONNECT_BLUESKY_APP_PASSWORD")
        self._session = None

    def configured(self) -> bool:
        return bool(self.handle and self.password)

    def _login(self):
        if not self._session:
            s, b, _ = self.http("POST", "https://bsky.social/xrpc/com.atproto.server.createSession", body={"identifier": self.handle, "password": self.password})
            self._session = _ok(s, b, "Bluesky sign-in")
        return self._session

    def post(self, post: dict) -> dict:
        ses = self._login()
        auth = {"Authorization": "Bearer " + ses["accessJwt"]}
        text = with_link(post["text"], post["link"])
        start = text.encode().find(post["link"].encode())
        record = {"$type": "app.bsky.feed.post", "text": text, "createdAt": post["now"], "langs": ["en"],
                  "facets": [{"index": {"byteStart": start, "byteEnd": start + len(post["link"].encode())}, "features": [{"$type": "app.bsky.richtext.facet#link", "uri": post["link"]}]}]}
        card = {"uri": post["link"], "title": (post["media"].get("title") or "Bought")[:200], "description": "Bought: tech, AI and business, with a short video"}
        data = post.get("poster_bytes")                    # the runner fetched the story picture; a card thumbnail must be under 1 MB
        if data and len(data) < 950_000:
            st, bl, _ = self.http("POST", "https://bsky.social/xrpc/com.atproto.repo.uploadBlob", headers={**auth, "Content-Type": "image/jpeg"}, raw=data)
            if st < 300:
                card["thumb"] = bl["blob"]
        record["embed"] = {"$type": "app.bsky.embed.external", "external": card}
        s, b, _ = self.http("POST", "https://bsky.social/xrpc/com.atproto.repo.createRecord", headers=auth,
                            body={"repo": ses["did"], "collection": "app.bsky.feed.post", "record": record})
        b = _ok(s, b, "Bluesky post")
        rkey = b["uri"].rsplit("/", 1)[-1]
        return {"id": b["uri"], "url": f"https://bsky.app/profile/{ses['handle']}/post/{rkey}"}

    def metrics(self, external_id: str) -> dict | None:
        s, b, _ = self.http("GET", "https://public.api.bsky.app/xrpc/app.bsky.feed.getPosts?uris=" + urllib.parse.quote(external_id, safe=""))
        _ok(s, b, "Bluesky numbers")
        p = (b.get("posts") or [None])[0]
        if not p:
            return None
        return {"views": None, "likes": p.get("likeCount", 0), "shares": p.get("repostCount", 0) + p.get("quoteCount", 0), "replies": p.get("replyCount", 0)}


class Telegram:
    name = "telegram"

    def __init__(self, request=http):
        self.http, self.token, self.chat = request, env("CONNECT_TELEGRAM_BOT_TOKEN"), env("CONNECT_TELEGRAM_CHANNEL")

    def configured(self) -> bool:
        return bool(self.token and self.chat)

    def post(self, post: dict) -> dict:
        text = with_link(post["text"], post["link"])
        video = post["media"].get("video")
        base = f"https://api.telegram.org/bot{self.token}/"
        if video:
            s, b, _ = self.http("POST", base + "sendVideo", body={"chat_id": self.chat, "video": video, "caption": text, "supports_streaming": True})
            if s >= 300:                                              # the video would not load: the link alone still unfurls with its picture
                s, b, _ = self.http("POST", base + "sendMessage", body={"chat_id": self.chat, "text": text})
        else:
            s, b, _ = self.http("POST", base + "sendMessage", body={"chat_id": self.chat, "text": text})
        if s >= 300:
            raise PostError(f"Telegram post: {s} {str(b.get('description', ''))[:200]}")
        mid = b["result"]["message_id"]
        name = self.chat.lstrip("@")
        return {"id": str(mid), "url": f"https://t.me/{name}/{mid}" if not name.lstrip("-").isdigit() else None}

    def metrics(self, external_id: str):
        return None                                                   # the bot API cannot read a channel post's views; clicks on our link still count


class Discord:
    name = "discord"

    def __init__(self, request=http):
        self.http, self.hook = request, env("CONNECT_DISCORD_WEBHOOK_URL")

    def configured(self) -> bool:
        return self.hook.startswith("https://discord.com/api/webhooks/") or self.hook.startswith("https://discordapp.com/api/webhooks/")

    def post(self, post: dict) -> dict:
        s, b, _ = self.http("POST", self.hook + ("&" if "?" in self.hook else "?") + "wait=true", body={"content": with_link(post["text"], post["link"])})
        b = _ok(s, b, "Discord post")
        return {"id": b.get("id", ""), "url": None}

    def metrics(self, external_id: str):
        return None


class X:
    name = "x"

    def __init__(self, request=http):
        self.http, self.token = request, env("BOUGHT_X_ACCESS_TOKEN", "CONNECT_X_ACCESS_TOKEN")

    def configured(self) -> bool:
        return bool(self.token)

    def _h(self):
        return {"Authorization": "Bearer " + self.token}

    def post(self, post: dict) -> dict:
        s, b, _ = self.http("POST", "https://api.x.com/2/tweets", headers=self._h(), body={"text": with_link(post["text"], post["link"])})
        b = _ok(s, b, "X post")
        tid = b["data"]["id"]
        return {"id": tid, "url": f"https://x.com/i/status/{tid}"}

    def metrics(self, external_id: str):
        s, b, _ = self.http("GET", f"https://api.x.com/2/tweets?ids={external_id}&tweet.fields=public_metrics", headers=self._h())
        _ok(s, b, "X numbers")
        m = ((b.get("data") or [{}])[0]).get("public_metrics")
        if not m:
            return None
        return {"views": m.get("impression_count"), "likes": m.get("like_count", 0), "shares": m.get("retweet_count", 0) + m.get("quote_count", 0), "replies": m.get("reply_count", 0)}


class LinkedIn:
    name = "linkedin"

    def __init__(self, request=http):
        self.http = request
        self.token, self.author = env("BOUGHT_LINKEDIN_ACCESS_TOKEN", "CONNECT_LINKEDIN_ACCESS_TOKEN"), env("BOUGHT_LINKEDIN_AUTHOR", "CONNECT_LINKEDIN_AUTHOR")
        self.version = env("PX_LINKEDIN_API_VERSION") or "202511"

    def configured(self) -> bool:
        return bool(self.token and re.fullmatch(r"urn:li:(person|organization):[\w-]+", self.author))

    def _h(self):
        return {"Authorization": "Bearer " + self.token, "Linkedin-Version": self.version, "X-Restli-Protocol-Version": "2.0.0"}

    def post(self, post: dict) -> dict:
        body = {"author": self.author, "commentary": post["text"].replace("{link}", "").strip(), "visibility": "PUBLIC",
                "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
                "content": {"article": {"source": post["link"], "title": (post["media"].get("title") or "Bought")[:200]}},
                "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False}
        s, b, h = self.http("POST", "https://api.linkedin.com/rest/posts", headers=self._h(), body=body)
        _ok(s, b, "LinkedIn post")
        urn = {k.lower(): v for k, v in h.items()}.get("x-restli-id", "")
        return {"id": urn, "url": f"https://www.linkedin.com/feed/update/{urn}/" if urn else None}

    def metrics(self, external_id: str):
        s, b, _ = self.http("GET", "https://api.linkedin.com/rest/socialActions/" + urllib.parse.quote(external_id, safe=""), headers=self._h())
        _ok(s, b, "LinkedIn numbers")
        return {"views": None, "likes": (b.get("likesSummary") or {}).get("totalLikes", 0), "shares": 0,
                "replies": (b.get("commentsSummary") or {}).get("aggregatedTotalComments", 0)}


def all_platforms(request=http) -> dict:
    return {p.name: p for p in (Bluesky(request), Telegram(request), Discord(request), X(request), LinkedIn(request))}
