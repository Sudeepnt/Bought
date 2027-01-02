"""One small adapter per network: configured(), check(), post(post), metrics(id). Plain HTTPS with the standard library; `http`, `fetch` and `sleep` can be swapped in tests.
Tests use fake requests. See PROJECT_NOTES.md for live publishing checks. Telegram is deferred and not registered.
Accounts come from the sign-in flow (oauth.py, stored by accounts.py) or, for a few networks, from the server's settings file. A network with no account is simply waiting."""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta

from . import accounts, brand, discord_video, media, store

TIMEOUT = 30


class PostError(Exception):
    pass


def env(*names: str) -> str:
    for n in names:
        v = (os.environ.get(n) or "").strip()
        if v:
            return v
    return ""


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


def msg(b: dict) -> str:
    err = b.get("error")
    err = err.get("message") if isinstance(err, dict) else err
    return str(err or b.get("message") or b.get("detail") or b.get("description") or b.get("title") or b.get("error_description") or b)[:200]


def _ok(status: int, body: dict, what: str) -> dict:
    if status >= 300:
        raise PostError(f"{what}: {status} {msg(body)}")
    return body


def with_link(text: str, link: str) -> str:
    return text.replace("{link}", link)


def header(h: dict, name: str) -> str:
    return next((v for k, v in (h or {}).items() if k.lower() == name.lower()), "")


def form(d: dict) -> bytes:
    return urllib.parse.urlencode({k: v for k, v in d.items() if v is not None}).encode()


FORM = {"Content-Type": "application/x-www-form-urlencoded"}


class Net:
    """What every network shares: where its account comes from and how a call is made."""
    name = ""
    login = None            # the sign-in key in oauth.LOGINS, or None for a token/password network
    manual = False          # True: Bought prepares the post, a person posts it
    token_env: tuple = ()

    def __init__(self, request=http, desk=None, now=None, fetch=media.fetch, sleep=time.sleep):
        self.http, self.desk, self.now, self.fetch, self.sleep = request, desk, now, fetch, sleep
        self._acct = None

    # ---- account
    def account(self) -> dict | None:
        """The account with a token that is still good (refreshed when it is about to end), or None."""
        if self._acct:
            return self._acct
        if self.desk is not None:
            from . import session
            a = session.fresh(self.desk, self.name, self.now, self.http)
            if a:
                self._acct = a
                return a
        a = self.env_account()
        self._acct = a
        return a

    def env_account(self) -> dict | None:
        return None

    def configured(self) -> bool:
        if self.desk is not None:
            a = accounts.get(self.desk, self.name)
            if a:
                return a["status"] != "reconnect"
        return self.env_account() is not None

    def token(self) -> str:
        a = self.account()
        if not a or not a.get("access_token"):
            raise PostError(f"{self.name} is not connected")
        return a["access_token"]

    def auth(self) -> dict:
        return {"Authorization": "Bearer " + self.token()}

    # ---- the interface
    def require_brand(self):
        """Used by both automatic delivery and the desk's Post now action."""
        if not brand.matches(self.name, self.account()):
            raise PostError(brand.reason(self.name))

    def check(self) -> str:
        raise NotImplementedError

    def post(self, post: dict) -> dict:
        raise NotImplementedError

    def metrics(self, external_id: str) -> dict | None:
        return None

    # ---- helpers
    def call(self, method, url, what, headers=None, body=None, raw=None, timeout=TIMEOUT) -> dict:
        s, b, _ = self.http(method, url, headers=headers, body=body, raw=raw, timeout=timeout)
        return _ok(s, b, what)

    def video(self, post: dict) -> tuple[str | None, bool]:
        """(url of the film this network wants, is it the vertical one)."""
        url = media.pick_video(self.name, post["media"])
        return url, bool(url) and (post['media'].get('portrait',False) or url == post["media"].get("reel") and url != post["media"].get("video"))

    def title(self, post: dict, n: int) -> str:
        t = re.sub(r"\s+", " ", (post["media"].get("title") or "Bought").strip())
        return t if len(t) <= n else t[:n - 1].rsplit(" ", 1)[0] + "…"


class Discord(Net):
    name = "discord"

    def hook(self) -> str:
        account=accounts.get(self.desk,self.name) if self.desk is not None else None
        return (account or {}).get('access_token') or env("CONNECT_DISCORD_WEBHOOK_URL")

    def configured(self) -> bool:
        return bool(re.match(r"https://(discord|discordapp)\.com/api/webhooks/", self.hook()))

    def check(self) -> str:
        s, b, _ = self.http("GET", self.hook())
        _ok(s, b, "Discord webhook")
        if b.get("guild_id") != brand.DISCORD_SERVER or b.get("channel_id") != brand.DISCORD_NEWS:
            raise PostError(brand.reason(self.name))
        return b.get("name") or "Discord webhook"

    def require_brand(self):
        self.check()

    def post(self, post: dict) -> dict:
        text = with_link(post["text"], post["link"])
        url = self.hook() + ("&" if "?" in self.hook() else "?") + "wait=true"
        vurl, _ = self.video(post)
        data = self.fetch(vurl, 100_000_000) if vurl else None
        if not data:
            raise PostError("Discord 1080p video could not be fetched or exceeds 100 MB")
        def upload(payload):
            body, ctype = media.multipart({"payload_json": json.dumps({"content": text})},
                                          {"files[0]": ("story.mp4", payload, "video/mp4")})
            return self.http("POST", url, headers={"Content-Type": ctype}, raw=body, timeout=180)

        roundup = post["media"].get("portrait") and post["media"].get("chapters")
        payload = discord_video.attachment(vurl, data) if roundup else data
        s, b, _ = upload(payload)
        # A timeout or an incomplete success response might already have created a post.
        if roundup and s == 413 and len(payload) > discord_video.SMALL_LIMIT:
            logging.getLogger("bought.social").warning("Discord rejected %d bytes (413), resizing original", len(payload))
            payload = discord_video.attachment(vurl, data, discord_video.SMALL_LIMIT)
            s, b, _ = upload(payload)
        _ok(s, b, "Discord 1080p video upload")
        attachments = b.get("attachments") or []
        attached = next((a for a in attachments if a.get("filename") == "story.mp4"), None)
        if not b.get("id") or not attached:
            raise PostError("Discord did not confirm the video attachment")
        if roundup:
            if (attached.get("size"), attached.get("width"), attached.get("height")) != (len(payload), 1080, 1920):
                raise PostError(f"Check Discord message {b['id']}: attachment details unconfirmed. Do not resend.")
            logging.getLogger("bought.social").info("Discord 1080x1920 confirmed, %d bytes", len(payload))
        return {"id": b["id"], "url": None}


class Bluesky(Net):
    name = "bluesky"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.handle, self.password, self._session = env("CONNECT_BLUESKY_HANDLE"), env("CONNECT_BLUESKY_APP_PASSWORD"), None
        saved=accounts.get(self.desk,self.name) if self.desk is not None else None
        if saved:
            self.handle=saved['settings'].get('handle','');self.password=saved.get('access_token') or ''

    def configured(self) -> bool:
        return bool(self.handle and self.password)

    def _login(self):
        if not self._session:
            self._session = self.call("POST", "https://bsky.social/xrpc/com.atproto.server.createSession", "Bluesky sign-in",
                                      body={"identifier": self.handle, "password": self.password})
        return self._session

    def check(self) -> str:
        if brand.handle(self.handle) != brand.HANDLES["bluesky"]:
            raise PostError(brand.reason(self.name))
        session = self._login()
        if session.get("did") != brand.BLUESKY_DID or brand.handle(session.get("handle")) != brand.HANDLES["bluesky"]:
            raise PostError(brand.reason(self.name))
        return "@" + session["handle"]

    def require_brand(self):
        self.check()

    def _video_blob(self, ses, auth, data: bytes):
        """Wait for the native video blob; never publish a film as a link card."""
        pds = next((s["serviceEndpoint"] for s in (ses.get("didDoc") or {}).get("service", []) if s.get("id", "").endswith("atproto_pds")), "https://bsky.social")
        host = urllib.parse.urlsplit(pds).hostname
        exp = int(time.time()) + 1800
        s, b, _ = self.http("GET", "https://bsky.social/xrpc/com.atproto.server.getServiceAuth?" + urllib.parse.urlencode(
            {"aud": f"did:web:{host}", "lxm": "com.atproto.repo.uploadBlob", "exp": exp}), headers=auth)
        if s >= 300:
            raise PostError(f"Bluesky video authorization: {s} {msg(b)}")
        token = b["token"]
        s, b, _ = self.http("POST", "https://video.bsky.app/xrpc/app.bsky.video.uploadVideo?" + urllib.parse.urlencode({"did": ses["did"], "name": "story.mp4"}),
                            headers={"Authorization": "Bearer " + token, "Content-Type": "video/mp4"}, raw=data, timeout=120)
        job = b.get("jobStatus") or b
        if s >= 300 and job.get("error") != "already_exists":
            raise PostError(f"Bluesky video upload: {s} {msg(job)}")
        job_id = job.get("jobId")
        for _ in range(150):
            if job.get("blob"):
                return job["blob"]
            if job.get("state") == "JOB_STATE_FAILED":
                raise PostError(f"Bluesky video processing failed: {msg(job)}")
            if not job_id:
                raise PostError("Bluesky video upload returned no job ID")
            self.sleep(2)
            s, b, _ = self.http("GET", "https://video.bsky.app/xrpc/app.bsky.video.getJobStatus?jobId=" + urllib.parse.quote(job_id))
            if s < 300:
                job = b.get("jobStatus") or b
        if job.get("blob"):
            return job["blob"]
        raise PostError("Bluesky video still processing after five minutes")

    def post(self, post: dict) -> dict:
        ses = self._login()
        auth = {"Authorization": "Bearer " + ses["accessJwt"]}
        text = with_link(post["text"], post["link"])
        start = text.encode().find(post["link"].encode())
        record = {"$type": "app.bsky.feed.post", "text": text, "createdAt": post["now"], "langs": ["en"],
                  "facets": [{"index": {"byteStart": start, "byteEnd": start + len(post["link"].encode())}, "features": [{"$type": "app.bsky.richtext.facet#link", "uri": post["link"]}]}]}
        vurl, vertical = self.video(post)
        data = self.fetch(vurl, 50_000_000) if vurl else None
        if vurl and not data:
            raise PostError("Bluesky video file unavailable")
        blob = self._video_blob(ses, auth, data) if data else None
        if blob:
            record["embed"] = {"$type": "app.bsky.embed.video", "video": blob, "aspectRatio": {"width": 720, "height": 1280} if vertical else {"width": 1280, "height": 720}}
        else:
            card = {"uri": post["link"], "title": self.title(post, 200), "description": "Bought: tech, AI and business, with a short video"}
            img = self.fetch(post["media"].get("poster"), 3_000_000)
            if img and len(img) < 950_000:
                s, b, _ = self.http("POST", "https://bsky.social/xrpc/com.atproto.repo.uploadBlob", headers={**auth, "Content-Type": "image/jpeg"}, raw=img)
                if s < 300:
                    card["thumb"] = b["blob"]
            record["embed"] = {"$type": "app.bsky.embed.external", "external": card}
        b = self.call("POST", "https://bsky.social/xrpc/com.atproto.repo.createRecord", "Bluesky post", headers=auth,
                      body={"repo": ses["did"], "collection": "app.bsky.feed.post", "record": record})
        return {"id": b["uri"], "url": f"https://bsky.app/profile/{ses['handle']}/post/{b['uri'].rsplit('/', 1)[-1]}"}

    def metrics(self, external_id: str):
        b = self.call("GET", "https://public.api.bsky.app/xrpc/app.bsky.feed.getPosts?uris=" + urllib.parse.quote(external_id, safe=""), "Bluesky numbers")
        p = (b.get("posts") or [None])[0]
        if not p:
            return None
        return {"views": None, "likes": p.get("likeCount", 0), "shares": p.get("repostCount", 0) + p.get("quoteCount", 0), "replies": p.get("replyCount", 0)}


class X(Net):
    name = "x"
    login = "x"

    def env_account(self):
        t = env("BOUGHT_X_ACCESS_TOKEN")
        return {"access_token": t, "settings": {}, "external_id": None, "name": "X (token from settings)"} if t else None

    def check(self) -> str:
        return "@" + self.call("GET", "https://api.x.com/2/users/me", "X account", headers=self.auth())["data"]["username"]

    def post(self, post: dict) -> dict:
        if float(post["media"].get("duration_s", 0)) > 140 and env("BOUGHT_X_LONG_VIDEO") != "1":
            raise PostError("X requires confirmed long-video access for videos over 140 seconds. No media uploaded.")
        vurl, _ = self.video(post)
        data = self.fetch(vurl, 200_000_000) if vurl else None
        if not data:
            raise PostError("X: no film file to upload")
        base = "https://api.x.com/2/media/upload"
        init = self.call("POST", base + "/initialize", "X video upload start", headers=self.auth(),
                         body={"media_category": "tweet_video", "media_type": "video/mp4", "total_bytes": len(data)})
        media_id = str((init.get("data") or {}).get("id") or "")
        if not media_id:
            raise PostError("X: video upload did not return an id")
        for index, start in enumerate(range(0, len(data), 4_000_000)):
            chunk = data[start:start + 4_000_000]
            self.call("POST", f"{base}/{media_id}/append", "X video segment", headers=self.auth(),
                      body={"segment_index": index, "media": base64.b64encode(chunk).decode("ascii")}, timeout=120)
        done = self.call("POST", f"{base}/{media_id}/finalize", "X video upload finish", headers=self.auth())
        state = ((done.get("data") or {}).get("processing_info") or {}).get("state")
        for _ in range(40):
            if not state or state == "succeeded":
                break
            if state == "failed":
                raise PostError("X rejected the uploaded video")
            self.sleep(3)
            check = self.call("GET", base + "?" + urllib.parse.urlencode({"media_id": media_id}), "X video processing", headers=self.auth())
            state = ((check.get("data") or {}).get("processing_info") or {}).get("state")
        else:
            raise PostError("X is still processing the video")
        b = self.call("POST", "https://api.x.com/2/tweets", "X post", headers=self.auth(),
                      body={"text": with_link(post["text"], post["link"]), "media": {"media_ids": [media_id]}})
        tid = b["data"]["id"]
        return {"id": tid, "url": f"https://x.com/i/status/{tid}"}

    def metrics(self, external_id: str):
        b = self.call("GET", f"https://api.x.com/2/tweets?ids={external_id}&tweet.fields=public_metrics", "X numbers", headers=self.auth())
        m = ((b.get("data") or [{}])[0]).get("public_metrics")
        if not m:
            return None
        return {"views": m.get("impression_count"), "likes": m.get("like_count", 0), "shares": m.get("retweet_count", 0) + m.get("quote_count", 0), "replies": m.get("reply_count", 0)}


class LinkedIn(Net):
    name = "linkedin"
    login = "linkedin"

    def env_account(self):
        t, a = env("BOUGHT_LINKEDIN_ACCESS_TOKEN"), brand.linkedin_organization()
        return {"access_token": t, "external_id": a, "settings": {}, "name": "Bought Media company Page"} if t and a else None

    def _h(self):
        return {**self.auth(), "Linkedin-Version": env("BOUGHT_LINKEDIN_API_VERSION") or "202611", "X-Restli-Protocol-Version": "2.0.0"}

    def check(self) -> str:
        self.require_brand()
        oid = brand.linkedin_organization().rsplit(":", 1)[1]
        result = self.call("GET", "https://api.linkedin.com/rest/organizations/" + oid, "LinkedIn Page", headers=self._h())
        if str(result.get("id")) != oid or brand.handle(result.get("localizedName")) != "bought media":
            raise PostError(brand.reason(self.name))
        return result["localizedName"]

    def post(self, post: dict) -> dict:
        self.require_brand()
        vurl, _ = self.video(post)
        data = self.fetch(vurl, 200_000_000) if vurl else None
        if not data:
            raise PostError("LinkedIn: no film file to upload")
        owner = self.account()["external_id"]
        base = "https://api.linkedin.com/rest/videos"
        value = self.call("POST", base + "?action=initializeUpload", "LinkedIn video upload start", headers=self._h(),
                          body={"initializeUploadRequest": {"owner": owner, "fileSizeBytes": len(data), "uploadCaptions": False, "uploadThumbnail": False}}).get("value") or {}
        video_id, instructions = value.get("video"), value.get("uploadInstructions") or []
        if not video_id or not instructions:
            raise PostError("LinkedIn: video upload instructions missing")
        parts = []
        for instruction in instructions:
            first, last, url = instruction["firstByte"], instruction["lastByte"], instruction["uploadUrl"]
            if not url.startswith("https://") or not (0 <= first <= last < len(data)):
                raise PostError("LinkedIn: invalid video upload instruction")
            status, response, headers = self.http("PUT", url, headers={"Content-Type": "application/octet-stream"},
                                                   raw=data[first:last + 1], timeout=120)
            _ok(status, response, "LinkedIn video segment")
            etag = header(headers, "etag")
            if not etag:
                raise PostError("LinkedIn: video segment receipt missing")
            parts.append(etag)
        self.call("POST", base + "?action=finalizeUpload", "LinkedIn video upload finish", headers=self._h(),
                  body={"finalizeUploadRequest": {"video": video_id, "uploadToken": value.get("uploadToken", ""), "uploadedPartIds": parts}})
        for _ in range(40):
            state = self.call("GET", base + "/" + urllib.parse.quote(video_id, safe=""), "LinkedIn video processing", headers=self._h()).get("status")
            if state == "AVAILABLE":
                break
            if state == "PROCESSING_FAILED":
                raise PostError("LinkedIn rejected the uploaded video")
            self.sleep(3)
        else:
            raise PostError("LinkedIn is still processing the video")
        body = {"author": owner, "commentary": with_link(post["text"], post["link"]), "visibility": "PUBLIC",
                "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
                "content": {"media": {"id": video_id, "title": self.title(post, 200)}}, "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False}
        s, b, h = self.http("POST", "https://api.linkedin.com/rest/posts", headers=self._h(), body=body)
        _ok(s, b, "LinkedIn post")
        urn = header(h, "x-restli-id")
        if not urn:
            raise PostError("LinkedIn did not return a post ID. Check the Page before retrying.")
        return {"id": urn, "url": f"https://www.linkedin.com/feed/update/{urn}/"}

    def metrics(self, external_id: str):
        b = self.call("GET", "https://api.linkedin.com/rest/socialActions/" + urllib.parse.quote(external_id, safe=""), "LinkedIn numbers", headers=self._h())
        return {"views": None, "likes": (b.get("likesSummary") or {}).get("totalLikes", 0), "shares": 0, "replies": (b.get("commentsSummary") or {}).get("aggregatedTotalComments", 0)}


class YouTube(Net):
    name = "youtube"
    login = "youtube"

    def check(self) -> str:
        items = self.call("GET", "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true", "YouTube channel", headers=self.auth()).get("items") or []
        if len(items) != 1 or items[0].get("id") != brand.IDS["youtube"]:
            raise PostError(brand.reason(self.name))
        return items[0]["snippet"]["title"]

    def require_brand(self):
        super().require_brand()
        self.check()

    def post(self, post: dict) -> dict:
        vurl, vertical = self.video(post)
        data = self.fetch(vurl, 200_000_000) if vurl else None
        if not data:
            raise PostError("YouTube: no film file to upload")
        short = vertical and float(post['media'].get('duration_s',0)) <= 180
        title = self.title(post, 90 if short else 100) + (" #Shorts" if short else "")
        desc = with_link(post["text"], post["link"])[:4900]
        meta = {"snippet": {"title": title, "description": desc, "categoryId": "25", "tags": ["news", "tech", "AI", "business", "Bought"]},
                "status": {"privacyStatus": (self.account()["settings"].get("privacy") or "public"), "selfDeclaredMadeForKids": False}}
        s, b, h = self.http("POST", "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                            headers={**self.auth(), "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(len(data))}, body=meta)
        _ok(s, b, "YouTube upload start")
        loc = header(h, "Location")
        if not loc:
            raise PostError("YouTube: no upload address came back")
        b = self.call("PUT", loc, "YouTube upload", headers={**self.auth(), "Content-Type": "video/mp4"}, raw=data, timeout=300)
        return {"id": b["id"], "url": (f"https://youtube.com/shorts/{b['id']}" if short else f"https://youtu.be/{b['id']}"), "pending": True}

    def poll(self, post_id):
        items = self.call("GET", "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode(
            {"part": "snippet,status", "id": post_id}), "YouTube delivery", headers=self.auth()).get("items") or []
        if not items:
            return {"status": "sending"}
        item = items[0]
        if item.get("id") != post_id or item.get("snippet", {}).get("channelId") != brand.IDS["youtube"]:
            raise PostError(brand.reason(self.name))
        status = item.get("status") or {}
        state = status.get("uploadStatus")
        if state in ("failed", "rejected", "deleted"):
            return {"status": "error", "detail": "YouTube reported the upload as " + state}
        if state != "processed":
            return {"status": "sending"}
        if status.get("privacyStatus") != "public":
            return {"status": "restricted", "detail": "YouTube video exists but is not public. Review its visibility in Studio."}
        return {"status": "sent"}

    def metrics(self, external_id: str):
        items = self.call("GET", f"https://www.googleapis.com/youtube/v3/videos?part=statistics&id={external_id}", "YouTube numbers", headers=self.auth()).get("items") or []
        if not items:
            return None
        st = items[0]["statistics"]
        return {"views": int(st.get("viewCount", 0)), "likes": int(st.get("likeCount", 0)), "shares": 0, "replies": int(st.get("commentCount", 0))}


class Pinterest(Net):
    name = "pinterest"
    login = "pinterest"

    def verify_board(self):
        """A cached board in Buffer or the desk might no longer be public."""
        self.require_brand()
        board = self.call("GET", "https://api.pinterest.com/v5/boards/" + brand.PINTEREST_BOARD,
                          "Pinterest board", headers=self.auth())
        owner = board.get("owner") or {}
        if (board.get("id") != brand.PINTEREST_BOARD or board.get("privacy") != "PUBLIC"
                or not isinstance(owner, dict) or brand.handle(owner.get("username")) != brand.HANDLES["pinterest"]):
            raise PostError("Pinterest did not confirm Bought Media's public Bought Daily board.")

    def check(self) -> str:
        self.require_brand()
        user = self.call("GET", "https://api.pinterest.com/v5/user_account", "Pinterest account", headers=self.auth())
        if str(user.get("id")) != brand.PINTEREST_ACCOUNT or brand.handle(user.get("username")) != brand.HANDLES["pinterest"]:
            raise PostError(brand.reason("pinterest"))
        self.verify_board()
        return "@" + user["username"]

    def post(self, post: dict) -> dict:
        daily = post.get("kind") == "roundup"
        if daily:
            if env("BOUGHT_PINTEREST_STANDARD_ACCESS") != "1":
                raise PostError("Pinterest Standard access is required for direct video Pins.")
            self.check()
        board = accounts.selected(self.account())["id"]
        poster = post["media"].get("poster")
        vurl, _ = self.video(post)
        if not board:
            raise PostError("Pinterest: pick a board on the desk first")
        if not poster:
            raise PostError("Pinterest: this video has no cover picture")
        base = "https://api.pinterest.com/v5"
        media_id = post["media"].get("pinterest_media_id")
        if not media_id:
            data = self.fetch(vurl, 200_000_000) if vurl else None
            if not data:
                raise PostError("Pinterest: no film file to upload")
            upload = self.call("POST", base + "/media", "Pinterest video upload start", headers=self.auth(), body={"media_type": "video"})
            media_id, url = upload.get("media_id"), upload.get("upload_url") or ""
            if not media_id or not url.startswith("https://"):
                raise PostError("Pinterest: video upload instructions missing")
            fields = upload.get("upload_parameters") or {}
            if not isinstance(fields, dict):
                raise PostError("Pinterest: invalid video upload parameters")
            raw, content_type = media.multipart(fields, {"file": ("bought.mp4", data, "video/mp4")})
            status, response, _ = self.http("POST", url, headers={"Content-Type": content_type}, raw=raw, timeout=300)
            _ok(status, response, "Pinterest video upload")
            if self.desk is not None and post.get("id"):
                saved = {**post["media"], "pinterest_media_id": media_id}
                self.desk.execute("UPDATE social_posts SET media=? WHERE id=?", (json.dumps(saved), post["id"]))
        for _ in range(40):
            state = self.call("GET", f"{base}/media/{media_id}", "Pinterest video processing", headers=self.auth()).get("status")
            if str(state).lower() == "succeeded":
                break
            if str(state).lower() == "failed":
                raise PostError("Pinterest rejected the uploaded video")
            self.sleep(3)
        else:
            raise PostError("Pinterest is still processing the video")
        body = {"board_id": board, "title": self.title(post, 100), "description": post["text"].replace("{link}", "").strip()[:500], "link": post["link"],
                "media_source": {"source_type": "video_id", "media_id": media_id, "cover_image_url": poster}}
        b = self.call("POST", "https://api.pinterest.com/v5/pins", "Pinterest pin", headers=self.auth(), body=body)
        if daily:
            # An upload and a successful create response do not confirm a public video Pin.
            pin = str(b.get("id") or "")
            if not re.fullmatch(r"[1-9][0-9]*", pin):
                raise PostError("Missing Pinterest receipt. Check the board before retrying.")
            return {"id": pin, "pending": True}
        return {"id": b["id"], "url": f"https://www.pinterest.com/pin/{b['id']}/"}

    def poll(self, post_id: str) -> dict:
        bad = {"status": "restricted", "detail": "Pinterest could not confirm a video Pin on Bought Daily."}
        if not re.fullmatch(r"[1-9][0-9]*", post_id):
            return bad
        self.verify_board()
        pin = self.call("GET", f"https://api.pinterest.com/v5/pins/{post_id}", "Pinterest video receipt", headers=self.auth())
        owner, content = pin.get("board_owner"), pin.get("media")
        if (pin.get("id") != post_id or pin.get("board_id") != brand.PINTEREST_BOARD
                or pin.get("is_owner") is not True or not isinstance(owner, dict)
                or brand.handle(owner.get("username")) != brand.HANDLES["pinterest"]):
            return bad
        if not content:
            return {"status": "pending"}
        if not isinstance(content, dict) or content.get("media_type") != "video":
            return bad
        return {"status": "sent", "externalLink": f"https://www.pinterest.com/pin/{post_id}/"}

    def metrics(self, external_id: str):
        day = time.strftime("%Y-%m-%d", time.gmtime(self.now.timestamp() if self.now else time.time()))
        b = self.call("GET", f"https://api.pinterest.com/v5/pins/{external_id}/analytics?start_date={time.strftime('%Y-%m-%d', time.gmtime((self.now.timestamp() if self.now else time.time()) - 7 * 86400))}"
                      f"&end_date={day}&metric_types=IMPRESSION,SAVE,PIN_CLICK", "Pinterest numbers", headers=self.auth())
        m = ((b.get("all") or {}).get("summary_metrics")) or {}
        return {"views": m.get("IMPRESSION"), "likes": m.get("SAVE", 0), "shares": 0, "replies": 0} if m else None


class Meta(Net):
    """Facebook Page and Instagram share Meta's Graph API."""
    GRAPH = None

    def graph(self) -> str:
        from .oauth import GRAPH
        return f"https://graph.facebook.com/{GRAPH}"

    def sel(self) -> dict:
        a = self.account()
        return accounts.selected(a)

    def gcall(self, method, path, what, token, params=None):
        if method == "GET":
            query = urllib.parse.urlencode(params or {})
            return self.call("GET", f"{self.graph()}/{path}?{query}", what, headers={"Authorization": "Bearer " + token})
        return self.call("POST", f"{self.graph()}/{path}", what, headers=FORM, raw=form({**(params or {}), "access_token": token}))


class Facebook(Meta):
    name = "facebook"
    login = "meta"

    def _verified_page(self):
        self.require_brand()
        page = self.sel()
        # A stored Page grant can be revoked independently of the login that created it.
        # Verify with a read only. Do not echo Meta's error body or retry a write.
        for attempt in range(2):
            try:
                code, result, _ = self.http("GET", f"{self.graph()}/me?fields=id",
                                            headers={"Authorization": "Bearer " + page["token"]})
            except PostError:
                code, result = 503, {}
            if code == 200 and isinstance(result, dict) and result.get("id") == brand.IDS["facebook"]:
                return page
            if code < 500 or attempt:
                break
        if code >= 500 or code == 429:
            raise PostError("Facebook Page check unavailable. No upload was attempted.")
        raise PostError("Facebook could not verify the Bought Media Page. Check the Page connection before retrying.")

    def check(self) -> str:
        return self._verified_page()["name"] or "Facebook Page"

    def post(self, post: dict) -> dict:
        s = self._verified_page()
        vurl, _ = self.video(post)
        text = with_link(post["text"], post["link"])
        if vurl:
            b = self.gcall("POST", f"{s['id']}/videos", "Facebook video", s["token"], {"file_url": vurl, "description": text})
            # A successful import request can still be processing, private or rejected.
            return {"id": b["id"], "url": f"https://www.facebook.com/{s['id']}/videos/{b['id']}", "pending": True}
        b = self.gcall("POST", f"{s['id']}/feed", "Facebook post", s["token"], {"message": post["text"].replace("{link}", "").strip(), "link": post["link"]})
        return {"id": b["id"], "url": f"https://www.facebook.com/{b['id']}"}

    def poll(self, post_id):
        """Check the original upload. Only accept a ready, public video on the expected Page."""
        self.require_brand()
        if not re.fullmatch(r"[0-9]{1,24}", post_id):
            return {"status": "restricted", "detail": "Invalid Facebook video receipt. Check the existing upload."}
        fields = "id,from,published,privacy,status,permalink_url"
        video = self.gcall("GET", post_id, "Facebook video status", self.sel()["token"], {"fields": fields})
        if not isinstance(video, dict) or any(video.get(k) is not None and not isinstance(video[k], dict)
                                              for k in ("from", "privacy", "status")):
            raise PostError("Facebook returned an incomplete video receipt.")
        owner = (video.get("from") or {}).get("id")
        if video.get("id") != post_id or (owner and owner != brand.IDS["facebook"]):
            return {"status": "restricted", "detail": "The Facebook receipt does not match the Bought Media Page."}
        status = video.get("status") or {}
        phase = status.get("publishing_phase") or {}
        if not isinstance(phase, dict):
            raise PostError("Facebook returned an incomplete publishing status.")
        state = status.get("video_status")
        visibility = phase.get("publish_status")
        if state in ("error", "expired", "upload_failed") or "error" in (phase.get("status"), visibility):
            return {"status": "error", "detail": "Facebook could not publish this video. Check the existing upload."}
        if visibility == "draft":
            return {"status": "restricted", "detail": "Facebook saved the video as a draft. Review it on the Bought Media Page."}
        if state != "ready" or not owner or video.get("published") is not True or visibility == "scheduled":
            return {"status": "sending"}
        if (video.get("privacy") or {}).get("value") != "EVERYONE":
            return {"status": "restricted", "detail": "Facebook has a video but did not confirm public visibility."}
        result = {"status": "sent"}
        if video.get("permalink_url") == f"/reel/{post_id}/":
            result["externalLink"] = f"https://www.facebook.com/reel/{post_id}/"
        return result

    def metrics(self, external_id: str):
        b = self.gcall("GET", external_id, "Facebook numbers", self.sel()["token"], {"fields": "views,likes.summary(true).limit(0),comments.summary(true).limit(0)"})
        return {"views": b.get("views"), "likes": (b.get("likes") or {}).get("summary", {}).get("total_count", 0), "shares": 0,
                "replies": (b.get("comments") or {}).get("summary", {}).get("total_count", 0)}


def _wait_for_video(platform, read_status, sleep):
    """Meta recommends checking a new video once a minute for up to five minutes."""
    for _ in range(5):
        sleep(60)
        state = read_status()
        if state == "FINISHED":
            return
        if state in ("ERROR", "EXPIRED"):
            raise PostError(f"{platform} could not process the film ({state})")
        if state == "PUBLISHED":
            raise PostError(f"{platform} already published the film. Check the profile before any retry.")
    raise PostError(f"{platform} is still processing the film. No publish request was sent.")


class InstagramGrantError(PostError):
    """Meta rejected the Instagram grant or returned a different professional account."""


def instagram_publish_access(request, graph, selected):
    """A non-expiring system-user credential can lose all permissions independently."""
    if selected.get("id") != brand.IDS["instagram"] or not selected.get("token"):
        raise InstagramGrantError(brand.reason("instagram"))
    # Meta requires both instagram_basic and instagram_content_publish for this read.
    url = f"{graph}/{selected['id']}/content_publishing_limit?fields=quota_usage"
    code, result, _ = request("GET", url, headers={"Authorization": "Bearer " + selected["token"]})
    result = result if isinstance(result, dict) else {}
    error = result.get("error") or {}
    if isinstance(error, dict) and (error.get("code") in (10, 190, 200) or
            (error.get("code") == 100 and (error.get("error_subcode") == 33 or
                                             "permission" in str(error.get("message", "")).lower()))):
        raise InstagramGrantError("Reconnect @boughtmediahq with profile and publishing permissions in Meta.")
    data = result.get("data")
    if (code != 200 or not isinstance(data, list) or not data or not isinstance(data[0], dict)
            or not isinstance(data[0].get("quota_usage"), int)):
        raise PostError("Instagram publishing check unavailable. No upload was attempted.")


class Instagram(Meta):
    name = "instagram"
    login = "meta"

    def graph(self):
        if self.account()["settings"].get("unified_login"):
            from .oauth import INSTAGRAM_GRAPH
            return INSTAGRAM_GRAPH
        return super().graph()

    def check(self) -> str:
        s = self.sel()
        if self.account()["settings"].get("unified_login"):
            instagram_publish_access(self.http, self.graph(), s)
        profile = self.gcall("GET", s["id"], "Instagram account", s["token"], {"fields": "id,username"})
        if profile.get("id") != s["id"] or brand.handle(profile.get("username")) != brand.HANDLES["instagram"]:
            raise InstagramGrantError("Instagram could not verify @boughtmediahq. Check the selected profile.")
        return "@" + profile["username"]

    def post(self, post: dict) -> dict:
        s = self.sel()
        if self.account()["settings"].get("ig_transport") == "zernio":
            raise PostError("Use the VPS Instagram queue. Direct publishing is disabled.")
        if post.get("kind") == "roundup" and self.account()["settings"].get("ig_transport") == "reels_url":
            from . import instagram_upload
            return instagram_upload.create(self, post)
        vurl, _ = self.video(post)
        if not vurl:
            raise PostError("Instagram: this story has no film")
        c = self.gcall("POST", f"{s['id']}/media", "Instagram upload", s["token"], {"media_type": "REELS", "video_url": vurl, "caption": with_link(post["text"], post["link"])[:2200], "share_to_feed": "true"})
        # Saving this receipt lets the next worker finish the same upload. Never
        # count a ready container as a published Reel or hold up other channels.
        if post.get("kind") == "roundup" and post.get("id") and self.desk is not None:
            if not isinstance(c, dict) or not re.fullmatch(r"[1-9][0-9]{0,23}", str(c.get("id") or "")):
                raise PostError("Instagram did not return an upload reference. No publish request was sent.")
            return {"id": str(c["id"]), "pending": True, "instagram_account": s["id"]}

        def read_status():
            result = self.gcall("GET", c["id"], "Instagram upload status", s["token"], {"fields": "status_code"})
            return result.get("status_code")

        _wait_for_video("Instagram", read_status, self.sleep)
        p = self.gcall("POST", f"{s['id']}/media_publish", "Instagram publish", s["token"], {"creation_id": c["id"]})
        # A failed link lookup must not turn a published video into a retry.
        try:
            link = self.gcall("GET", p["id"], "Instagram link", s["token"], {"fields": "permalink"}).get("permalink")
        except PostError:
            link = None
        return {"id": p["id"], "url": link}

    def metrics(self, external_id: str):
        b = self.gcall("GET", f"{external_id}/insights", "Instagram numbers", self.sel()["token"], {"metric": "views,likes,comments,shares"})
        v = {d["name"]: (d.get("values") or [{}])[0].get("value", 0) for d in b.get("data", [])}
        return {"views": v.get("views"), "likes": v.get("likes", 0), "shares": v.get("shares", 0), "replies": v.get("comments", 0)} if v else None


class Threads(Net):
    name = "threads"
    login = "threads"
    API = "https://graph.threads.com/v1.0"

    def check(self) -> str:
        self.require_brand()
        code, result, _ = self.http("GET", f"{self.API}/me?fields=id,username", headers=self.auth())
        if (code != 200 or not isinstance(result, dict) or result.get("id") != brand.IDS[self.name]
                or brand.handle(result.get("username")) != brand.HANDLES[self.name]):
            raise PostError("Threads could not verify @boughtmediahq. Check Meta publishing access.")
        return "@" + result["username"]

    def post(self, post: dict) -> dict:
        uid, tok = self.account()["external_id"], self.token()
        vurl, _ = self.video(post)
        text = with_link(post["text"], post["link"])[:500]
        params = {"media_type": "VIDEO", "video_url": vurl, "text": text} if vurl else {"media_type": "TEXT", "text": post["text"].replace("{link}", "").strip()[:500], "link_attachment": post["link"]}
        c = self.call("POST", f"{self.API}/{uid}/threads", "Threads upload", headers=FORM, raw=form({**params, "access_token": tok}))
        if vurl:
            def read_status():
                return self.call("GET", f"{self.API}/{c['id']}?fields=status", "Threads upload status", headers=self.auth()).get("status")

            _wait_for_video("Threads", read_status, self.sleep)
        p = self.call("POST", f"{self.API}/{uid}/threads_publish", "Threads publish", headers=FORM, raw=form({"creation_id": c["id"], "access_token": tok}))
        try:
            link = self.call("GET", f"{self.API}/{p['id']}?fields=permalink", "Threads link", headers=self.auth()).get("permalink")
        except PostError:
            link = None
        return {"id": p["id"], "url": link}

    def metrics(self, external_id: str):
        b = self.call("GET", f"{self.API}/{external_id}/insights?metric=views,likes,replies,reposts,quotes", "Threads numbers", headers=self.auth())
        v = {d["name"]: (d.get("values") or [{}])[0].get("value", 0) for d in b.get("data", [])}
        return {"views": v.get("views"), "likes": v.get("likes", 0), "shares": v.get("reposts", 0) + v.get("quotes", 0), "replies": v.get("replies", 0)} if v else None


class Reddit(Net):
    name = "reddit"
    login = "reddit"

    def configured(self) -> bool:
        from . import reddit_video
        return reddit_video.approved() and super().configured()

    def _h(self):
        from .oauth import REDDIT_UA
        return {**self.auth(), "User-Agent": REDDIT_UA}

    def check(self) -> str:
        return "u/" + self.call("GET", "https://oauth.reddit.com/api/v1/me", "Reddit account", headers=self._h())["name"]

    def post(self, post: dict) -> dict:
        if post.get("kind") == "roundup" or self.video(post)[0]:
            from . import reddit_video
            return reddit_video.submit(self, post)
        sub = (self.account()["settings"].get("subreddit") or "").strip().removeprefix("r/")
        if not sub:
            raise PostError("Reddit: set a subreddit on the desk first")
        b = self.call("POST", "https://oauth.reddit.com/api/submit", "Reddit post", headers={**self._h(), **FORM},
                      raw=form({"api_type": "json", "kind": "link", "sr": sub, "title": self.title(post, 300), "url": post["link"], "resubmit": "true"}))
        j = b.get("json") or {}
        if j.get("errors"):
            raise PostError("Reddit post: " + "; ".join(str(e[1]) if len(e) > 1 else str(e) for e in j["errors"])[:200])
        d = j.get("data") or {}
        return {"id": d.get("name") or f"t3_{d.get('id')}", "url": d.get("url")}

    def poll(self, post_id: str):
        from . import reddit_video
        return reddit_video.check_receipt(self, post_id)

    def metrics(self, external_id: str):
        b = self.call("GET", f"https://oauth.reddit.com/api/info?id={external_id}", "Reddit numbers", headers=self._h())
        kids = (b.get("data") or {}).get("children") or []
        if not kids:
            return None
        d = kids[0]["data"]
        return {"views": None, "likes": d.get("score", 0), "shares": 0, "replies": d.get("num_comments", 0)}


class TikTok(Net):
    name = "tiktok"
    login = "tiktok"
    API = "https://open.tiktokapis.com/v2"

    def check(self) -> str:
        d = self.call("GET", f"{self.API}/user/info/?fields=open_id,display_name,username", "TikTok account", headers=self.auth()).get("data", {}).get("user", {})
        return d.get("display_name") or d.get("username") or "TikTok account"

    def post(self, post: dict) -> dict:
        if post.get("kind") == "roundup":
            raise PostError("TikTok daily publishing needs an approved partner. No private test was sent.")
        vurl, _ = self.video(post)
        data = self.fetch(vurl, 200_000_000) if vurl else None
        if not data:
            raise PostError("TikTok: no film file to upload")
        title = (re.sub(r"\s+", " ", post["text"].replace("{link}", "").strip()))[:150]
        privacy = self.account()["settings"].get("privacy") or "SELF_ONLY"      # until TikTok audits the app, only private posts are accepted
        n = len(data)
        init = self.call("POST", f"{self.API}/post/publish/video/init/", "TikTok upload start", headers=self.auth(),
                         body={"post_info": {"title": title, "privacy_level": privacy, "disable_comment": False, "disable_duet": False, "disable_stitch": False},
                               "source_info": {"source": "FILE_UPLOAD", "video_size": n, "chunk_size": n, "total_chunk_count": 1}}).get("data") or {}
        if not init.get("upload_url"):
            raise PostError("TikTok: no upload address came back")
        s, b, _ = self.http("PUT", init["upload_url"], headers={"Content-Type": "video/mp4", "Content-Range": f"bytes 0-{n - 1}/{n}"}, raw=data, timeout=300)
        _ok(s, b, "TikTok upload")
        pid, post_id = init["publish_id"], None
        for _ in range(30):
            st = self.call("POST", f"{self.API}/post/publish/status/fetch/", "TikTok status", headers=self.auth(), body={"publish_id": pid}).get("data") or {}
            if st.get("status") == "PUBLISH_COMPLETE":
                ids = st.get("publicaly_available_post_id") or st.get("publicly_available_post_id") or []
                post_id = str(ids[0]) if ids else None
                break
            if st.get("status") == "FAILED":
                raise PostError("TikTok refused the film: " + str(st.get("fail_reason", ""))[:100])
            self.sleep(3)
        if not post_id or privacy != "PUBLIC_TO_EVERYONE":
            return {"id": pid, "url": None, "restricted": True}
        return {"id": post_id, "url": None}

    def metrics(self, external_id: str):
        if not external_id.isdigit():
            return None                                   # a private post has no public id yet
        b = self.call("POST", f"{self.API}/video/query/?fields=id,view_count,like_count,comment_count,share_count", "TikTok numbers", headers=self.auth(),
                      body={"filters": {"video_ids": [external_id]}})
        v = ((b.get("data") or {}).get("videos") or [None])[0]
        return {"views": v.get("view_count"), "likes": v.get("like_count", 0), "shares": v.get("share_count", 0), "replies": v.get("comment_count", 0)} if v else None


class Snapchat(Net):
    """Manual until Bought has an approved Snapchat Public Profile API app and owner-authorized account."""
    name = "snapchat"
    manual = True

    def configured(self) -> bool:
        return True

    def check(self) -> str:
        return "manual: posted from the Snapchat app"

    def post(self, post: dict) -> dict:
        raise PostError("Snapchat posts are made by hand")


class Telegram(Net):
    """Deferred (not registered). Kept so it can be switched on later."""
    name = "telegram"

    def configured(self) -> bool:
        return bool(env("CONNECT_TELEGRAM_BOT_TOKEN") and env("CONNECT_TELEGRAM_CHANNEL"))

    def post(self, post: dict) -> dict:
        token, chat = env("CONNECT_TELEGRAM_BOT_TOKEN"), env("CONNECT_TELEGRAM_CHANNEL")
        text, video = with_link(post["text"], post["link"]), post["media"].get("video")
        base = f"https://api.telegram.org/bot{token}/"
        s, b, _ = self.http("POST", base + ("sendVideo" if video else "sendMessage"), body={"chat_id": chat, **({"video": video, "caption": text} if video else {"text": text})})
        if s >= 300 and video:
            s, b, _ = self.http("POST", base + "sendMessage", body={"chat_id": chat, "text": text})
        _ok(s, b, "Telegram post")
        mid = b["result"]["message_id"]
        return {"id": str(mid), "url": f"https://t.me/{chat.lstrip('@')}/{mid}"}


class Buffer(Net):
    """Official Buffer API route for a channel whose direct API is unavailable.

    A submitted Buffer post is not counted as published until a later status
    check reports ``sent``. This keeps an accepted queue entry from being
    mistaken for a native video on the destination network.
    """
    via_buffer = True
    API = "https://api.buffer.com"
    DISCOVERABLE = ("x", "youtube", "pinterest")
    BOARD_FIELDS = "metadata { ... on PinterestMetadata { boards { serviceId url } } }"
    CHANNEL_FIELDS = "id name organizationId service serviceId isDisconnected isLocked isQueuePaused"
    COMPANY_FIELDS = CHANNEL_FIELDS + " type displayName externalLink"

    def __init__(self, platform, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = platform
        self.key = env("CONNECT_BUFFER_API_KEY")
        self.organization = env("CONNECT_BUFFER_ORGANIZATION_ID")
        self.channel = env(f"CONNECT_BUFFER_{platform.upper()}_CHANNEL_ID")
        self.automatic = self.channel == "auto"
        if self.automatic:
            self.channel = ""
            if self.desk is not None and self.organization and self.name in self.DISCOVERABLE:
                self.channel = store.buffer_channel(self.desk, self.organization, self.name)["channel_id"]

    def configured(self) -> bool:
        if self.name == "linkedin" and (self.automatic or not brand.linkedin_organization()):
            return False
        if self.name == "tiktok" and (self.automatic or not env("BOUGHT_BUFFER_TIKTOK_SERVICE_ID")
                                      or not brand.tiktok_buffer_handle()):
            return False
        return bool(self.key and self.organization and self.channel)

    def gql(self, query: str, variables: dict) -> dict:
        s, body, _ = self.http("POST", self.API, headers={"Authorization": "Bearer " + self.key},
                               body={"query": query, "variables": variables})
        _ok(s, body, "Buffer API")
        if body.get("errors"):
            raise PostError("Buffer API: " + str(body["errors"][0].get("message", "query failed"))[:180])
        return body.get("data") or {}

    def _verify_channel(self, channel):
        want = "twitter" if self.name == "x" else self.name
        if (channel.get("service") != want or not channel.get("id")
                or channel.get("organizationId") != self.organization):
            raise PostError(brand.reason(self.name))
        if any(channel.get(key) for key in ("isDisconnected", "isLocked", "isQueuePaused")):
            raise PostError(f"Buffer's {self.name} channel is disconnected, locked or paused.")
        if self.name == "linkedin":
            if not self.configured() or channel["id"] != self.channel or not brand.linkedin_company(channel):
                raise PostError(brand.reason(self.name))
        elif self.name == "pinterest":
            # Buffer can identify Pinterest by handle. Bind either representation
            # to the immutable board ID and its owner path, never the profile name.
            meta = channel.get("metadata")
            boards = meta.get("boards") if isinstance(meta, dict) else None
            if not isinstance(boards, list):
                raise PostError(brand.reason(self.name))
            matches = [b for b in boards if isinstance(b, dict) and b.get("serviceId") == brand.PINTEREST_BOARD]
            if (str(channel.get("serviceId")) not in (brand.PINTEREST_ACCOUNT, brand.HANDLES["pinterest"])
                    or env("CONNECT_BUFFER_PINTEREST_BOARD_ID") != brand.PINTEREST_BOARD
                    or len(matches) != 1 or str(matches[0].get("url")).rstrip("/") != brand.PINTEREST_BOARD_URL):
                raise PostError(brand.reason(self.name))
        elif self.name == "tiktok":
            # No auto-discovery. The workspace channel, native service ID and
            # public profile must all match the owner's approved account.
            profile = str(channel.get("externalLink") or "").rstrip("/")
            if (not self.configured() or channel.get("serviceId") != env("BOUGHT_BUFFER_TIKTOK_SERVICE_ID")
                    or profile != "https://www.tiktok.com/@" + brand.tiktok_buffer_handle()):
                raise PostError(brand.reason(self.name))
        elif self.name in ("x", "youtube"):
            if channel.get("serviceId") != brand.IDS[self.name]:
                raise PostError(brand.reason(self.name))
        elif self.name != "bluesky" or channel.get("serviceId") != brand.BLUESKY_DID:
            raise PostError(brand.reason(self.name))

    def _verify_public_board(self):
        Pinterest(self.http, self.desk, self.now).verify_board()

    def check(self) -> str:
        extra = {"pinterest": self.BOARD_FIELDS, "tiktok": "externalLink"}.get(self.name, "")
        fields = self.COMPANY_FIELDS if self.name == "linkedin" else self.CHANNEL_FIELDS + " " + extra
        data = self.gql("query($input: ChannelInput!) { channel(input: $input) { " + fields + " } }",
                        {"input": {"id": self.channel}})
        channel = data.get("channel") or {}
        if not self.channel or channel.get("id") != self.channel:
            raise PostError(brand.reason(self.name))
        self._verify_channel(channel)
        if self.name == "pinterest":
            self._verify_public_board()
        return channel.get("name") or f"{self.name} via Buffer"

    def require_brand(self):
        self.check()

    def _asset(self, url: str) -> str:
        if self.desk is not None and (saved := store.buffer_asset(self.desk, self.organization, url)):
            return saved
        s, body, _ = self.http("POST", "https://uploads.buffer.com/uploads/url",
            headers={"Authorization": "Bearer " + self.key, "Prefer": "wait=30"},
            body={"url": url, "metadata": {"filename": "bought-daily.mp4", "organizationId": self.organization}}, timeout=65)
        _ok(s, body, "Buffer video upload")
        asset_id = body.get("id")
        if not asset_id:
            raise PostError("Buffer video upload returned no asset ID")
        for pause in (2, 5, 15, 30, 45):
            if body.get("status") in ("ready", "failed"):
                break
            self.sleep(pause)
            data = self.gql("query($input: AssetsInput!) { assets(input: $input) { edges { node { id status type } } } }",
                            {"input": {"organizationId": self.organization, "ids": [asset_id]}})
            found = [e["node"] for e in (data.get("assets") or {}).get("edges", []) if e.get("node", {}).get("id") == asset_id]
            body = found[0] if found else {}
        if body.get("status") == "failed" or body.get("type") not in (None, "video"):
            raise PostError("Buffer could not process the video")
        if body.get("status") != "ready":
            raise PostError("Buffer is still processing the video. Check the asset before retrying.")
        if self.desk is not None:
            store.save_buffer_asset(self.desk, self.organization, url, asset_id, self.now)
        return asset_id

    def _existing(self, text: str) -> dict | None:
        # Recover a post if Bought lost the API response before saving its ID.
        data = self.gql("query($input: PostsInput!) { posts(first: 30, input: $input) { edges { node { id text status externalLink channelId assets { id type } } } } }",
                        {"input": {"organizationId": self.organization, "filter": {"channelIds": [self.channel]}, "sort": [{"field": "createdAt", "direction": "desc"}]}})
        return next((e["node"] for e in (data.get("posts") or {}).get("edges", [])
                     if e.get("node", {}).get("text") == text and e["node"].get("channelId") == self.channel
                     and e["node"].get("status") != "error" and self.has_video(e["node"])), None)

    @staticmethod
    def has_video(item):
        return any(a.get("type") == "video" for a in (item.get("assets") or []))

    def poll(self, post_id: str) -> dict:
        extra = "schedulingType" if self.name == "tiktok" else ""
        if self.name == "linkedin":
            extra = "schedulingType channel { " + self.COMPANY_FIELDS + " }"
        data = self.gql("query($input: PostInput!) { post(input: $input) { id status externalLink channelId "
                        "assets { id type } error { message } " + extra + " } }", {"input": {"id": post_id}})
        remote = data.get("post") or {}
        if remote.get("id") != post_id or remote.get("channelId") != self.channel:
            raise PostError("Buffer did not confirm this post on the selected channel.")
        if remote.get("status") == "sent" and not self.has_video(remote):
            return {"status": "restricted", "detail": "Buffer did not confirm a video attachment. Check the destination."}
        if self.name == "linkedin" and remote.get("status") == "sent":
            channel = remote.get("channel") or {}
            link = remote.get("externalLink")
            if (not isinstance(channel, dict) or channel.get("id") != self.channel
                    or channel.get("organizationId") != self.organization or channel.get("service") != "linkedin"
                    or not brand.linkedin_company(channel) or remote.get("schedulingType") != "automatic"
                    or (link and not brand.linkedin_post_id(link))):
                return {"status": "restricted", "detail": "LinkedIn did not confirm a video on Bought Media’s company Page."}
        if self.name == "tiktok" and remote.get("status") == "sent":
            link = remote.get("externalLink")
            if remote.get("schedulingType") != "automatic" or (link and not brand.tiktok_video_id(link)):
                return {"status": "restricted", "detail": "TikTok did not confirm automatic delivery to Bought's profile."}
        if remote.get("status") == "error":
            remote["detail"] = str((remote.get("error") or {}).get("message") or "Buffer rejected this post. Review the channel.")[:250]
        return remote

    def _linkedin_text(self, post, url, vertical):
        day, position = post.get("issue"), post.get("position")
        if (not self.configured() or post.get("kind") != "roundup" or not vertical
                or not 3 <= float(post["media"].get("duration_s") or 0) <= 1800
                or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(day)) or position not in ("1", "2", "3")
                or not re.fullmatch(rf"https://bought\.media/issues/{day}/[A-Za-z0-9_-]+\.mp4", url)
                or not re.fullmatch(r"https://bought\.media/go/[\w-]+", post["link"])
                or post.get("target") != f"https://bought.media/#brief-{day}-{position}"):
            raise PostError("LinkedIn requires a current Bought briefing with its own video and newspaper link.")
        return (f"{self.title(post, 200)} · {day} · {position}/3\n\n"
                f"Read the full newspaper at {post['link']}\n"
                "Follow Bought Media for three daily news briefings.")

    def post(self, post: dict) -> dict:
        url, vertical = self.video(post)
        if not url or not url.startswith("https://bought.media/"):
            raise PostError("Buffer requires a public Bought film URL")
        board = env("CONNECT_BUFFER_PINTEREST_BOARD_ID") if self.name == "pinterest" else ""
        if self.name == "pinterest" and not board:
            raise PostError("Buffer Pinterest board ID is missing")
        if self.name == "pinterest" and board != brand.PINTEREST_BOARD:
            raise PostError(brand.reason(self.name))
        text = with_link(post["text"], post["link"])
        if self.name == "linkedin":
            text = self._linkedin_text(post, url, vertical)
        if self.name == "tiktok":
            day, position = post.get("issue"), post.get("position")
            path = urllib.parse.urlsplit(url).path
            if (not self.configured() or post.get("kind") != "roundup" or not vertical
                    or not 3 <= float(post["media"].get("duration_s") or 0) <= 600
                    or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(day)) or position not in ("1", "2", "3")
                    or not re.fullmatch(rf"/issues/{day}/[A-Za-z0-9_-]+\.mp4", path)):
                raise PostError("TikTok needs a dated portrait roundup and an approved Bought Media partner connection.")
            # A truncated headline or a generic link-in-bio caption can match
            # both technology films. Keep retries unique by day and position.
            text = f"Bought Daily · {day} · {position}/3\n{self.title(post, 100)}\n\nRead at bought.media\n#BoughtMedia #news"
        self.require_brand()
        found = self._existing(text)
        if found:
            remote_asset = next((a.get("id") for a in found["assets"] if a.get("type") == "video"), None)
            expected = store.buffer_asset(self.desk, self.organization, url) if self.desk is not None else None
            if not expected or remote_asset != expected:
                return {"id": found["id"], "url": found.get("externalLink"), "restricted": True}
            return {"id": found["id"], "url": found.get("externalLink"), "pending": True,
                    "asset_id": remote_asset}
        asset_id = self._asset(url)
        metadata = {"twitter": {"isAiGenerated": True}} if self.name == "x" else {}
        if self.name == "tiktok":
            metadata = {"tiktok": {"isAiGenerated": True}}
        if self.name == "pinterest":
            metadata = {"pinterest": {"boardServiceId": board, "title": self.title(post, 100), "url": post["link"]}}
        if self.name == "youtube":
            duration = float(post["media"].get("duration_s") or 0)
            short = vertical and 0 < duration <= 180
            metadata = {"youtube": {"categoryId": "25", "title": self.title(post, 100),
                                    "type": "short" if short else "regularVideo", "privacy": "public",
                                    "isAiGenerated": True, "madeForKids": False}}
        data = self.gql("mutation($input: CreatePostInput!) { createPost(input: $input) { ... on PostActionSuccess { post { id status externalLink } } ... on MutationError { message } } }",
                        {"input": {"text": text, "channelId": self.channel, "schedulingType": "automatic", "mode": "shareNow",
                                   "assets": [{"video": {"id": asset_id}}], **({"metadata": metadata} if metadata else {})}})
        result = data.get("createPost") or {}
        if result.get("message"):
            raise PostError("Buffer rejected the video: " + str(result["message"])[:180])
        sent = result.get("post") or {}
        if not sent.get("id"):
            raise PostError("Buffer returned no post ID")
        return {"id": sent["id"], "url": sent.get("externalLink"), "pending": True, "asset_id": asset_id}


ALL = (Discord, Bluesky, X, YouTube, Pinterest, LinkedIn, Instagram, Threads, Facebook, Reddit, TikTok, Snapchat)


def discover_buffer_channels(nets, now, *, force=False):
    """Read only channels already authorized in Buffer. Never authorize, post or pick by display name."""
    pending = []
    for net in nets:
        if not (isinstance(net, Buffer) and net.automatic and net.name in Buffer.DISCOVERABLE
                and net.desk is not None and net.key and net.organization and not net.channel):
            continue
        cached = store.buffer_channel(net.desk, net.organization, net.name)
        if cached["channel_id"]:
            net.channel = cached["channel_id"]
        elif force or cached["next_check"] <= store.stamp(now):
            pending.append((net, cached["attempts"]))
    if not pending:
        return
    # One workspace per publisher. Back off even on failure to stay within the free request allowance.
    api = pending[0][0]
    pauses = (3, 15, 60, 240)
    for net, attempts in pending:
        delay = pauses[min(attempts, len(pauses)-1)]
        store.save_buffer_channel(net.desk, net.organization, net.name, "", attempts+1, now+timedelta(minutes=delay))
    extra = Buffer.BOARD_FIELDS if any(net.name == "pinterest" for net, _ in pending) else ""
    data = api.gql("query($input: ChannelsInput!) { channels(input:$input) { id organizationId service serviceId "
                   "isDisconnected isLocked isQueuePaused " + extra + " } }",
                   {"input": {"organizationId": api.organization}})
    for net, _ in pending:
        matches = []
        for channel in data.get("channels") or []:
            if not isinstance(channel, dict) or net.organization != api.organization:
                continue
            try:
                net._verify_channel(channel)
            except PostError:
                continue
            matches.append(channel["id"])
        if len(matches) == 1:
            store.save_buffer_channel(net.desk, net.organization, net.name, matches[0], 0, now)
            net.channel = store.buffer_channel(net.desk, net.organization, net.name)["channel_id"]


def check_account(net):
    """Use the same account and spending checks from the dashboard and CLI."""
    if isinstance(net, Buffer) and net.automatic and net.now:
        discover_buffer_channels([net], net.now, force=True)
    if isinstance(net, Instagram) and net.desk is not None:
        from . import instagram_relay
        if instagram_relay.enabled(net.desk):
            if not brand.matches("instagram", accounts.get(net.desk, "instagram")):
                raise PostError(brand.reason("instagram"))
            try:
                instagram_relay.verify_access(net.desk, net.now)
            except instagram_relay.RelayError as exc:
                raise PostError(str(exc)) from None
            return "@" + brand.HANDLES["instagram"] + " via Zernio"
    if not net.configured():
        raise PostError("This channel is not configured.")
    if isinstance(net, X) and (net.desk is None or store.settings(net.desk)["allow_paid_x"] != "1"):
        raise PostError("The paid X API is disabled. No request was made.")
    if net.login:
        saved = accounts.get(net.desk, net.name) if net.desk is not None else None
        if not brand.matches(net.name, saved or net.env_account()):
            raise PostError(brand.reason(net.name))
    return net.check()


def all_platforms(request=http, desk=None, now=None, fetch=media.fetch, sleep=time.sleep) -> dict:
    out = {c.name: c(request, desk, now, fetch, sleep) for c in ALL}
    for name in ("x", "pinterest", "youtube", "bluesky", "tiktok", "linkedin"):
        if env(f"CONNECT_BUFFER_{name.upper()}_CHANNEL_ID"):
            # An incomplete Buffer configuration must never fall back to another API.
            out[name] = Buffer(name, request, desk, now, fetch, sleep)
    return out
