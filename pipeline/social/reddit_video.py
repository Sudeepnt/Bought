"""Optional commercial Reddit publishing. No Reddit request happens on import."""
from __future__ import annotations

import os
import re

from . import brand
from .platforms import PostError


class UnconfirmedSubmission(PostError):
    """Reddit may have accepted a video even if its websocket closed."""


def approved():
    # A publishing grant is separate from permission to collect news sources.
    return (os.environ.get("BOUGHT_REDDIT_PROFILE_VIDEO_APPROVED") == "1"
            and os.environ.get("BOUGHT_REDDIT_USERNAME", "").casefold() == brand.REDDIT_PROFILE.casefold())


def media_client():
    try:
        import praw
        from praw.models import PostMedia
    except ImportError:
        raise PostError("Install the approved Reddit video client on the server.") from None
    return praw.Reddit, PostMedia


def submit(net, post):
    """Submit one native film to the approved profile, with its real poster."""
    if not approved() or post.get("kind") != "roundup":
        raise PostError("Reddit needs approved native video publishing. No link was sent.")
    from .oauth import REDDIT_UA, creds

    net.require_brand()
    account = net.account()
    client_id, secret = creds("reddit")
    if not client_id or not secret or not account.get("refresh_token"):
        raise PostError("Connect the approved Reddit app for ongoing publishing.")
    issue, position = post.get("issue", ""), post.get("position")
    film, _ = net.video(post)
    cover = post["media"].get("poster")
    if (not re.fullmatch(r"\d{4}-\d{2}-\d{2}", issue) or position not in ("1", "2", "3")
            or not re.fullmatch(rf"https://bought\.media/issues/{issue}/[A-Za-z0-9_-]+\.mp4", film or "")
            or not re.fullmatch(rf"https://bought\.media/issues/{issue}/[A-Za-z0-9_-]+\.jpg", cover or "")
            or post.get("target") != f"https://bought.media/#brief-{issue}-{position}"
            or not re.fullmatch(r"https://bought\.media/go/[\w-]+", post["link"])):
        raise PostError("Reddit requires the matching dated MP4, cover and newspaper link.")
    title = f"Bought Daily · {issue} · {position}/3 · {net.title(post, 220)}"
    client, asset = media_client()
    sending = False
    try:
        with client(client_id=client_id, client_secret=secret, user_agent=REDDIT_UA,
                    refresh_token=account["refresh_token"], check_for_updates=False, timeout=120) as api:
            member = api.user.me()
            if str(member.name).casefold() != brand.REDDIT_PROFILE.casefold() or getattr(member, "is_suspended", False):
                raise PostError(brand.reason("reddit"))
            video = net.fetch(film, 200_000_000)
            poster = net.fetch(cover, 10_000_000)
            if not video or video[4:8] != b"ftyp" or not poster or not poster.startswith(b"\xff\xd8\xff"):
                raise PostError("Could not load the MP4 and JPEG for Reddit.")
            payload = {"media": asset(video, "bought.mp4"), "thumbnail": asset(poster, "bought.jpg")}
            profile = api.subreddit("u_" + brand.REDDIT_PROFILE)
            sending = True
            result = profile.submit(title, video=payload, selftext=f"Read the newspaper at {post['link']}",
                                    resubmit=False, timeout=90)
            receipt = str(getattr(result, "id", "") or "")
    except PostError:
        raise
    except Exception:
        # Do not log third-party exception strings, access tokens or upload URLs.
        if not sending:
            raise PostError("Reddit could not verify the publishing account or load the film.") from None
        receipt = ""
    if not re.fullmatch("[0-9a-z]+", receipt):
        raise UnconfirmedSubmission("No Reddit receipt. Check Bought’s profile before any retry.")
    return {"id": "t3_" + receipt, "pending": True}


def check_receipt(net, post_id):
    bad = {"status": "restricted", "detail": "Reddit did not confirm a playable video on Bought’s profile."}
    if not approved() or not re.fullmatch(r"t3_[a-z0-9]+", post_id):
        return bad
    net.require_brand()
    response = net.call("GET", f"https://oauth.reddit.com/api/info?id={post_id}&raw_json=1",
                        "Reddit video receipt", headers=net._h())
    data = response.get("data") if isinstance(response, dict) else None
    if not isinstance(data, dict):
        return {"status": "pending"}
    items = data.get("children") or []
    if not items:
        return {"status": "pending"}
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
        return bad
    item = items[0].get("data")
    if not isinstance(item, dict):
        return bad
    handle = brand.REDDIT_PROFILE
    if (item.get("name") != post_id or str(item.get("author")).casefold() != handle.casefold()
            or str(item.get("subreddit")).casefold() != "u_" + handle.casefold()
            or item.get("subreddit_type") not in ("user", "public")
            or item.get("removed_by_category") or item.get("banned_by")
            or item.get("is_video") is not True):
        return bad
    media = item.get("secure_media") or item.get("media") or {}
    video = media.get("reddit_video") if isinstance(media, dict) else None
    if not isinstance(video, dict):
        return {"status": "pending"}
    if video.get("transcoding_status") == "failed":
        return bad
    if video.get("transcoding_status") != "completed" or not video.get("fallback_url"):
        return {"status": "pending"}
    if video.get("is_gif") or video.get("has_audio") is False or not str(video["fallback_url"]).startswith("https://v.redd.it/"):
        return bad
    return {"status": "sent", "externalLink": brand.reddit_video_url(post_id)}
