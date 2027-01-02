"""VPS-only, Instagram-only Zernio transport for the released Bought videos."""
from __future__ import annotations

import http.client
import json
import os
import re
import stat
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

from .. import desk as dk
from .. import edition_contract
from . import accounts, brand, compose, instagram_delivery, instagram_upload, schedule, store

HOST = "api.zernio.com"
ID = re.compile(r"[a-f0-9]{24}")
KEY = re.compile(r"[A-Za-z0-9._~-]{30,512}")
DISABLED = frozenset(("engagement", "messages", "contacts", "analytics", "ads", "telephony",
                      "billing", "webhooks", "commerce", "calendar", "files", "creator_campaigns", "money"))
ENABLE = Path("/etc/bought/allow-instagram-setup")
STAGE = dk.ROOT / ".cache" / "instagram-setup"
CONFIG = Path("/etc/bought/instagram-zernio.json")
# Instagram Login is app-scoped. The VPS matched all eight native IDs and
# permalinks against Bought's direct Graph API account before pinning this ID.
PROFILE_USER = "30949560001299032"
ACCESS = {"instagram_business_basic", "instagram_business_content_publish"}


class RelayError(Exception):
    """Messages here must be safe to display. Never include response bodies or credentials."""


class RelayRefused(RelayError):
    """The existing job ended without a publish receipt."""


class RelayUnavailable(RelayError):
    """Only safe before dispatch. Never repeat the publishing request."""


def api(key, method, path, body=None, dedupe=None):
    """Fixed TLS destination, no redirects, retries, request logging or arbitrary URLs."""
    if not KEY.fullmatch(key) or not path.startswith("/") or path.startswith("//"):
        raise RelayError("Invalid publishing configuration.")
    headers = {"Authorization": "Bearer " + key, "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if dedupe:
        headers["Idempotency-Key"] = dedupe
    conn = http.client.HTTPSConnection(HOST, timeout=15)
    try:
        conn.request(method, "/v2" + path, json.dumps(body).encode() if body is not None else None, headers)
        response = conn.getresponse()
        if response.status in (408, 429) or 500 <= response.status < 600:
            raise RelayUnavailable(f"Zernio returned HTTP {response.status}.")
        if response.status not in (200, 201, 202):
            raise RelayError(f"Zernio returned HTTP {response.status}.")
        data = json.loads(response.read(1_048_577))
        if not isinstance(data, dict):
            raise RelayError("Zernio did not return an API object.")
        return data
    except (OSError, ValueError, http.client.HTTPException, RecursionError):
        raise RelayUnavailable("The Zernio API response could not be verified.") from None
    finally:
        conn.close()


def setup_open(now):
    """An operator on the VPS must open a short, single-use enrollment window."""
    try:
        gate, directory = ENABLE.lstat(), STAGE.lstat()
        return (stat.S_ISREG(gate.st_mode) and gate.st_uid == 0 and not gate.st_mode & 0o022
                and 0 <= now.timestamp() - gate.st_mtime < 1200 and STAGE.resolve() == STAGE
                and stat.S_ISDIR(directory.st_mode) and directory.st_uid == os.getuid()
                and not directory.st_mode & 0o077)
    except OSError:
        return False


def stage_key(now, key):
    """The credential can only go into a new private file, never overwrite the active key."""
    if not setup_open(now) or not KEY.fullmatch(key):
        raise RelayError("Use the new API key during the enrollment window.")
    try:
        fd = os.open(STAGE / "key", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(key)
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        raise RelayError("The temporary credential slot is not available.") from None


def profile(key):
    result = api(key, "GET", "/auth/verify")
    info, user = result.get("key") or {}, result.get("user") or {}
    profiles = info.get("profileIds")
    if (user.get("email") != brand.YOUTUBE_LOGIN or info.get("permission") != "read-write"
            or info.get("scope") != "profiles" or not isinstance(profiles, list) or len(profiles) != 1
            or not ID.fullmatch(profiles[0]) or not DISABLED.issubset(info.get("disabledResourceGroups") or [])):
        raise RelayError("Choose only the Bought profile with Accounts and Publishing enabled.")
    return profiles[0]


def login_url(now):
    if not setup_open(now):
        raise RelayError("The setup window has closed.")
    key = (STAGE / "key").read_text("ascii")
    pid = profile(key)
    answer = api(key, "POST", "/connections", {
        "platform": "instagram", "profileId": pid, "loginMethod": "instagram_login",
        "expectedUsername": brand.HANDLES["instagram"], "scopes": ["posting"]})
    url = answer.get("authUrl") or ""
    parsed = urlsplit(url)
    if (answer.get("platform") != "instagram" or answer.get("profileId") != pid
            or answer.get("status") != "awaiting_authorization" or parsed.scheme != "https"
            or parsed.netloc not in ("www.instagram.com", "instagram.com", "api.instagram.com",
                                    "zernio.com", "api.zernio.com")
            or not url.isascii() or not url.isprintable() or key in url):
        raise RelayError("Zernio did not return an Instagram authorization link.")
    return url


def enabled(desk):
    if desk is None:
        return False
    account = accounts.get(desk, "instagram")
    return bool(account and account["settings"].get("ig_transport") == "zernio")


def credentials():
    mode = CONFIG.lstat()
    if not stat.S_ISREG(mode.st_mode) or mode.st_uid != 0 or mode.st_mode & 0o027:
        raise RelayError("Check the private VPS credential file.")
    data = json.loads(CONFIG.read_bytes())
    key, pid, aid = data["key"], data["profile"], data["account"]
    if not KEY.fullmatch(key) or not ID.fullmatch(pid) or not ID.fullmatch(aid):
        raise RelayError("Check the pinned Instagram publishing account.")
    return key, pid, aid


def check(key, pid, aid):
    """One dedicated API profile, one identity and only the posting grant."""
    if profile(key) != pid:
        raise RelayError("The Zernio profile changed.")
    result = api(key, "GET", "/accounts?include=permissions")
    if len(result["data"]) != 1 or result["pagination"]["nextCursor"]:
        raise RelayError("The publishing key must reach exactly one Instagram account.")
    account = result["data"][0]
    if (account.get("platform") != "instagram" or account.get("id") != aid
            or account.get("profileId") != pid or account.get("platformUserId") != PROFILE_USER
            or brand.handle(account.get("username")) != brand.HANDLES["instagram"]
            or account.get("status") != "connected" or account.get("platformStatus") != "active"
            or account.get("isActive") is not True or account.get("isEnabled") is not True
            or account.get("needsReconnection") is not False or account.get("requestedScopeAreas") != ["posting"]
            or set(account.get("permissions") or []) != ACCESS):
        raise RelayError("Check @boughtmediahq and the Instagram publishing permissions.")
    health = api(key, "GET", f"/accounts/{aid}/health")
    if (health.get("id") != aid or health.get("profileId") != pid or health.get("platform") != "instagram"
            or brand.handle(health.get("username")) != brand.HANDLES["instagram"]
            or health.get("tokenValid") is not True or health.get("canPost") is not True
            or health.get("needsReconnect") is not False or health.get("publishingRestriction")
            or {k for k, v in health["scopeAreas"].items() if v == "granted"} != {"posting"}):
        raise RelayError("Zernio could not confirm Instagram publishing access.")


def verify_access(desk, now):
    """Always check the publishing grant live. Save only a timestamp and outcome for the desk."""
    ok = False
    try:
        grant = credentials()
        check(*grant)
        ok = True
        return grant
    except RelayError:
        raise
    except (OSError, LookupError, TypeError, ValueError, AttributeError):
        raise RelayError("Check the VPS Instagram credential and publishing profile.") from None
    finally:
        if now is not None:
            desk.execute("""UPDATE social_accounts SET settings=json_set(settings,'$.ig_relay_check',json(?))
                WHERE platform='instagram' AND external_id=? AND json_extract(settings,'$.ig_transport')='zernio'
                AND COALESCE(json_extract(settings,'$.ig_relay_check.at'),'')<=?""",
                (json.dumps({"at": store.stamp(now), "ok": ok}), brand.IDS["instagram"], store.stamp(now)))


def refresh(desk, now):
    """Check the independent Instagram Login grant between slots, without posting."""
    account = accounts.get(desk, "instagram")
    if (not brand.matches("instagram", account) or account["settings"].get("ig_transport") != "zernio"):
        return
    last = account["settings"].get("ig_relay_check") or {}
    if isinstance(last, dict) and last.get("at"):
        try:
            if now - store.parse(last["at"]) < timedelta(minutes=60 if last.get("ok") else 15):
                return
        except (TypeError, ValueError):
            pass
    try:
        verify_access(desk, now)
    except RelayError:
        pass  # The desk shows the failed read. The send tick always checks again.


def payload(post, features, aid):
    """Never accept an arbitrary URL, caption or non-public review from a queue row."""
    date, slot = post["issue"], features["position"]
    media = json.loads(post["media"])
    video = media["reel"]
    instagram_upload.released_master(date, slot, video)
    root = dk.public_dir().resolve()
    paper = json.loads((root / "issues" / date / "issue.json").read_bytes())
    edition_contract.require_count(paper["stories"])
    edition_contract.require_roundups(paper)
    film = paper["videos"][int(slot) - 1]
    path = root / film["playback"]
    caption = compose.instagram_caption(paper, film)
    if (post["story"] != film["video"] or post["target"] != f"https://bought.media/#brief-{date}-{slot}"
            or media["video"] != video or media["title"] != film["title"] or path.resolve() != path
            or not path.is_file() or path.stat().st_size == 0 or post["text"] != caption or len(caption) > 2200
            or features.get("has_video") != "1" or features.get("delivery_mode") != "scheduled"
            or features.get("manual_instagram_upload")):
        raise RelayError("The Instagram post does not match the released briefing.")
    return {"content": caption, "mediaItems": [{"type": "video", "url": video}],
            "platforms": [{"platform": "instagram", "accountId": aid, "platformOptions": {"shareToFeed": True}}],
            "publishNow": True, "externalId": f"bought-ig-{date}-{slot}"}


def _date(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _feed(key, aid):
    return api(key, "GET", f"/accounts/{aid}/posts?limit=25")


def preflight(desk, post, features, net, since, *, now=None):
    key, _, aid = verify_access(desk, now)
    body = payload(post, features, aid)
    if features.get("ig_previous_containers") is not None:
        net.require_brand()
        if (net.sel()["id"] != brand.IDS["instagram"] or not instagram_delivery._clear_for_replacement(
                desk, net, net.sel(), post, features["ig_previous_containers"], since)):
            raise RelayError("Check the previous Meta uploads before sending a replacement.")
    valid = api(key, "POST", "/posts/validations", body)
    if (valid["valid"] is not True or valid["issues"] or len(valid["destinations"]) != 1
            or valid["destinations"][0]["platform"] != "instagram"):
        raise RelayError("Instagram media or caption validation needs review.")
    prior = api(key, "GET", "/posts?externalId=" + body["externalId"])
    if prior["data"] != [] or prior["pagination"]["nextCursor"]:
        raise RelayError("A Zernio job for this briefing already exists. Check its receipt.")
    feed = _feed(key, aid)
    known = {row[0] for row in desk.execute("""SELECT external_id FROM social_posts WHERE issue=?
        AND platform='instagram' AND status='posted' AND posted_at IS NOT NULL AND id!=?""", (post["issue"], post["id"]))}
    if feed["pagination"]["nextCursor"] and not any(_date(m["createdTime"]) < since for m in feed["data"]):
        raise RelayError("Instagram history is incomplete for this edition.")
    for item in feed["data"]:
        if _date(item["createdTime"]) >= since and (item["platform"] != "instagram"
                or _caption(item.get("message") or "") == _caption(body["content"])
                or (item["mediaType"] != "image" and item["id"] not in known)):
            raise RelayError("Check the Instagram feed for an unrecorded video.")
    return key, aid, body


def _current(desk, post, now, stale_hours):
    cfg = store.settings(desk)
    live = desk.execute("SELECT date,live_at FROM issues WHERE state='live' AND live_at<=? ORDER BY live_at DESC LIMIT 1",
                        (store.stamp(now),)).fetchone()
    account = accounts.get(desk, "instagram")
    if (cfg["auto_post"] == "1" and cfg["enabled_instagram"] == "1" and live and post["issue"] == live["date"]
            and post["kind"] == "roundup" and post["platform"] == "instagram" and account
            and brand.matches("instagram", account) and store.parse(post["scheduled_at"]) <= now
            and now - store.parse(post["scheduled_at"]) <= timedelta(hours=stale_hours)
            and schedule.spaced(desk, post, now)):
        return store.parse(live["live_at"])


def dispatch(desk, post, features, net, now, stale_hours):
    """One claimed slot per film. No publish call is replayed, even after a process crash."""
    since = _current(desk, post, now, stale_hours)
    if (not since or net.desk is not desk or net.name != "instagram" or post["status"] != "planned" or post["external_id"]
            or post["posted_at"] or post["url"] or features.get("ig_container") or features.get("ig_reference")
            or features.get("ig_preflight_at", "") > store.stamp(now)
            or not (features.get("ig_transport") == "zernio" or enabled(desk))):
        return "waiting"
    where = """ WHERE id=? AND status='planned' AND platform='instagram' AND kind='roundup'
        AND posted_at IS NULL AND url IS NULL AND external_id IS NULL AND features=? AND issue=?
        AND scheduled_at=? AND text=? AND target=? AND story=? AND media=?"""
    args = tuple(post[k] for k in ("id", "features", "issue", "scheduled_at", "text", "target", "story", "media"))
    if not desk.execute("SELECT 1 FROM social_posts" + where, args).fetchone():
        return "waiting"
    try:
        key, aid, body = preflight(desk, post, features, net, since, now=now)
    except RelayUnavailable as exc:
        # Only reads and validation have run. A failed publishing request
        # follows the separate receipt path below and can never get here.
        retry = store.stamp(now + timedelta(minutes=5))
        desk.execute("UPDATE social_posts SET features=json_set(features,'$.ig_preflight_at',?), error=?" + where,
                     (retry, f"Instagram check unavailable. {exc} No video sent. Next check in five minutes.", *args))
        return "waiting"
    except Exception as exc:
        detail = str(exc) if isinstance(exc, RelayError) else "Check the connection, release and earlier uploads."
        changed = desk.execute("UPDATE social_posts SET status='restricted',error=?" + where,
                               ("Instagram preflight stopped before sending. " + detail, *args)).rowcount
        return "failed" if changed else "waiting"
    if (not _current(desk, post, now, stale_hours)
            or not (features.get("ig_transport") == "zernio" or enabled(desk))):
        return "waiting"
    features.pop("ig_preflight_at", None)
    reference = body["externalId"]
    dedupe = str(uuid5(NAMESPACE_URL, post["target"] + "/instagram"))
    features.update(provider="instagram", ig_transport="zernio", ig_account=brand.IDS["instagram"],
                    ig_reference=reference, ig_channel=aid, dispatched_at=store.stamp(now),
                    checks=0, next_check=store.stamp(now + timedelta(minutes=1)))
    # Commit a recoverable reference *before* starting the single write. Even
    # if we lose its response, GET /posts?externalId can still find the job.
    if not desk.execute("UPDATE social_posts SET status='submitted',external_id=?,features=?,error=NULL" + where,
                        (reference, json.dumps(features), *args)).rowcount:
        return "waiting"
    try:
        response = api(key, "POST", "/posts", body, dedupe)
        if ID.fullmatch(response.get("id") or "") and response.get("externalId") == reference:
            desk.execute("""UPDATE social_posts SET features=json_set(features,'$.ig_job',?)
                WHERE id=? AND status='submitted' AND external_id=?""", (response["id"], post["id"], reference))
    except Exception as exc:
        problem = str(exc) if isinstance(exc, RelayError) else "No verified response."
        desk.execute("UPDATE social_posts SET error=? WHERE id=? AND status='submitted' AND external_id=?",
                     ("Checking the existing Instagram job. " + problem, post["id"], reference))
    return "waiting"


def _caption(text):
    return " ".join(text.split())


def receipt(post, features, now):
    """Use the provider's job AND a fresh read of Instagram with the connected account."""
    key, pid, aid = credentials()
    ref = f"bought-ig-{post['issue']}-{features['position']}"
    if (post["kind"] != "roundup" or features["ig_account"] != brand.IDS["instagram"]
            or features["ig_reference"] != ref or post["external_id"] != ref
            or features["ig_channel"] != aid or features.get("manual_instagram_upload")):
        raise RelayError("Unexpected Instagram account or posting reference.")
    job_id = features.get("ig_job")
    if job_id and ID.fullmatch(job_id):
        job = api(key, "GET", f"/posts/{job_id}")
    else:
        result = api(key, "GET", "/posts?externalId=" + ref)
        if not result["data"]:
            return None
        if len(result["data"]) != 1 or result["pagination"]["nextCursor"]:
            raise RelayError("Multiple Instagram jobs found for this briefing.")
        job = result["data"][0]
    # Zernio stores the profile on each destination. The top-level profile
    # can be null for published jobs, unlike drafts without a destination.
    if (not ID.fullmatch(job["id"]) or (job_id and job_id != job["id"]) or job["externalId"] != ref
            or job["profileId"] not in (None, pid) or len(job["platforms"]) != 1
            or _caption(job["content"]) != _caption(post["text"])
            or len(job["mediaItems"]) != 1 or job["mediaItems"][0]["type"] != "video"
            or job["mediaItems"][0]["url"] != json.loads(post["media"])["reel"]):
        raise RelayError("The publishing job does not match this Instagram briefing.")
    features["ig_job"] = job["id"]
    target = job["platforms"][0]
    if target["platform"] != "instagram" or target["accountId"] != aid or target["profileId"] != pid:
        raise RelayError("The publishing job belongs to a different destination.")
    if target["status"] in ("failed", "cancelled"):
        error = target.get("platformError")
        error = error if isinstance(error, dict) else {}
        codes = [f"{k} {error[k]}" for k in ("code", "subcode")
                 if type(error.get(k)) is int and abs(error[k]) < 10**10]
        reason = " (" + ", ".join(codes) + ")" if codes else ""
        raise RelayRefused(f"Instagram publication {target['status']}{reason}. Check the feed before resending.")
    if (target["status"] != "published" or target.get("publicPostUnconfirmed") or target.get("removedFromPlatformAt")):
        return None
    link, mid = target.get("platformPostUrl"), target.get("platformPostId")
    if not instagram_delivery.RECEIPT.fullmatch(mid or ""):
        return None
    results = _feed(key, aid)
    matches = [m for m in results["data"] if m["id"] == mid and m["platform"] == "instagram"
               and m["mediaType"] == "video" and _caption(m.get("message") or "") == _caption(post["text"])]
    if len(matches) != 1:
        return None
    live = matches[0]
    url = live["permalink"]
    at = _date(live["createdTime"])
    if (not instagram_delivery.PERMALINK.fullmatch(url) or "/reel/" not in url
            or (link and (not instagram_delivery.PERMALINK.fullmatch(link)
                          or link.rstrip("/").split("/")[-1] != url.rstrip("/").split("/")[-1]))
            or not store.parse(features["dispatched_at"]) <= at <= now):
        return None
    return mid, url, store.stamp(at)


def reconcile(desk, post, features, now):
    """All recovery checks are read-only. Count native public media only once."""
    where = " WHERE id=? AND status='submitted' AND platform='instagram' AND external_id=? AND features=?"
    args = (post["id"], post["external_id"], post["features"])
    checks = features.get("checks", 0)
    # A provider-side transient failure can take 30 min + 2 h + 6 h
    # on the existing container. Keep reading that one job through this window.
    delays = (1, 1, 2, 3, 5, 10, 15, 30, 60) + (60,) * 8
    refused = False
    try:
        found = receipt(post, features, now)
        problem = "Waiting for the Reel on the Instagram profile."
    except Exception as exc:
        found = None
        refused = isinstance(exc, RelayRefused)
        problem = str(exc) if isinstance(exc, RelayError) else "Instagram receipt check unavailable."
    if found:
        mid, url, stamp = found
        features["ig_verified"] = True
        features.pop("next_check", None)
        if desk.execute("""UPDATE social_posts SET status='posted',external_id=?,url=?,posted_at=?,features=?,error=NULL"""
                        + where + """ AND NOT EXISTS (SELECT 1 FROM social_posts
                            WHERE platform='instagram' AND status='posted' AND (external_id=? OR url=?))""",
                        (mid, url, stamp, json.dumps(features), *args, mid, url)).rowcount:
            return "posted"
        problem = "This Instagram receipt is already recorded."
    if found or checks >= len(delays) or refused:
        desk.execute("UPDATE social_posts SET status='restricted',features=?,error=?" + where,
                     (json.dumps(features), "Instagram delivery unconfirmed. " + problem, *args))
        return "failed"
    features.update(checks=checks+1, next_check=store.stamp(now + timedelta(minutes=delays[checks])))
    desk.execute("UPDATE social_posts SET features=?,error=?" + where, (json.dumps(features), problem, *args))
    return "waiting"
