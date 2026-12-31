"""Public destination identifiers for Bought Media. Never infer ownership from a display name."""
from __future__ import annotations

import os
import re
from urllib.parse import unquote

from . import accounts


# Confirmed against the publishing accounts and the channel owner's Studio URL.
# These are fixed destinations, independent of the credentials provided at login.
IDS = {
    "x": "2129054915268104192",
    "youtube": "UCPiVQgkZoDUtwDV0ojK9Gvw",
    "facebook": "1585985107930078",
    "instagram": "17841459465370730",
    "threads": "42061582713441024",
    "pinterest": "boughtmediaglobal",
}
HANDLES = {"x": "boughtmediahq", "instagram": "boughtmediahq", "threads": "boughtmediahq",
           "youtube": "bought.media.global", "pinterest": "boughtmediaglobal", "bluesky": "boughtmedia.bsky.social"}
PINTEREST_ACCOUNT = "267119959057997893"
PINTEREST_BOARD = "267119890338202538"
PINTEREST_BOARD_URL = "https://www.pinterest.com/boughtmediaglobal/bought-daily"
DISCORD_SERVER = "1578457168485814505"
DISCORD_NEWS = "1578648630485721128"
BLUESKY_DID = "did:plc:pkjwitiodnv2kfw2m5n44g74"
# Public brand contact. The hint avoids a personal Google default, but we
# still verify the immutable channel ID before saving or using any grant.
YOUTUBE_LOGIN = "bought.media.global@gmail.com"
REDDIT_PROFILE = "Ok_Value_3254"


def reddit_video_url(receipt):
    if not re.fullmatch(r"t3_[a-z0-9]+", receipt):
        return ""
    return f"https://www.reddit.com/user/{REDDIT_PROFILE}/comments/{receipt[3:]}/"


def handle(value):
    return str(value or "").strip().removeprefix("@").casefold()


def tiktok_buffer_handle():
    """Only the handle separately verified against the authorized brand channel."""
    value = handle(os.environ.get("BOUGHT_BUFFER_TIKTOK_HANDLE"))
    return value if re.fullmatch(r"[a-z0-9_][a-z0-9_.]{0,22}[a-z0-9_]", value) else ""


def tiktok_video_id(url):
    name = tiktok_buffer_handle()
    if not name:
        return ""
    match = re.fullmatch(r"https://(?:www\.)?tiktok\.com/@" + re.escape(name) +
                         r"/video/([1-9][0-9]*)/?(?:\?[^\s#]*)?", str(url or ""))
    return match.group(1) if match else ""


def linkedin_organization():
    author = os.environ.get("BOUGHT_LINKEDIN_AUTHOR", "").strip()
    return author if re.fullmatch(r"urn:li:organization:[1-9][0-9]*", author) else ""


def linkedin_company(channel):
    """An explicit company identity, never a member profile or display-name lookup."""
    organization = linkedin_organization()
    if not organization or channel.get("type") != "page":
        return False
    number = organization.rsplit(":", 1)[1]
    if channel.get("serviceId") not in (number, organization):
        return False
    name = channel.get("displayName") or channel.get("name")
    if handle(name) != "bought media":
        return False
    page = re.fullmatch(r"https://(?:www\.)?linkedin\.com/company/([a-z0-9-]+)/?",
                        str(channel.get("externalLink") or ""))
    slug = os.environ.get("BOUGHT_LINKEDIN_PAGE_SLUG", "").strip()
    return bool(page and (page[1] == number or (page[1] == slug and not slug.isdigit())))


def linkedin_post_id(url):
    """Normalize LinkedIn permalink variants so one video cannot count twice."""
    link = unquote(str(url or "")).partition("?")[0].rstrip("/")
    host = r"https://(?:www\.)?linkedin\.com/"
    match = re.fullmatch(host + r"feed/update/urn:li:(?:activity|share|ugcPost):([1-9][0-9]*)", link)
    slug = os.environ.get("BOUGHT_LINKEDIN_PAGE_SLUG", "").strip()
    if not match and re.fullmatch(r"[a-z0-9-]+", slug):
        match = re.fullmatch(host + r"posts/" + re.escape(slug) + r"_[\w-]*activity-([1-9][0-9]*)(?:-[\w-]+)?", link)
    return match[1] if match else ""


def facebook_page_token(account):
    """Only a credential explicitly issued for the selected Bought Page. Never fall back to a user."""
    settings = account.get("settings") or {}
    page = IDS["facebook"]
    if account.get("external_id") != page or settings.get("choice") != page:
        return None
    chosen = [c for c in settings.get("choices", []) if c.get("id") == page]
    if len(chosen) == 1 and isinstance(chosen[0].get("token"), str):
        return chosen[0]["token"].strip() or None
    return None


def publishing_account(desk, platform):
    """Legacy Facebook rows store the user grant's lifetime alongside a separate long-lived Page grant."""
    a = accounts.get(desk, platform)
    if platform == "facebook" and a:
        token = facebook_page_token(a)
        if token and token != a.get("access_token"):
            # Only the parent login has that expiry. The Page is checked live before each upload.
            return {**a, "access_token": token, "expires_at": None, "refresh_token": None}
    return a


def matches(platform, account):
    """Check the account AND any selected sub-destination before accepting credentials or uploading."""
    if not account:
        return False
    key = str(account.get("external_id") or "")
    settings = account.get("settings") or {}
    if platform == "linkedin":
        return bool(key and key == linkedin_organization())
    if platform == "reddit":
        user = os.environ.get("BOUGHT_REDDIT_USERNAME", "").strip().casefold()
        return bool(user and key.casefold() == user and settings.get("subreddit", "").casefold() == "u_" + user)
    if platform == "tiktok":
        return bool(key and key == os.environ.get("BOUGHT_TIKTOK_OPEN_ID", "").strip())
    if platform not in IDS or (key.casefold() if platform == "pinterest" else key) != IDS[platform]:
        return False
    if platform in ("x", "instagram", "threads", "pinterest") and handle(account.get("name")) != HANDLES[platform]:
        return False
    if platform == "facebook":
        return bool(facebook_page_token(account))
    if platform in ("instagram", "pinterest"):
        target = PINTEREST_BOARD if platform == "pinterest" else IDS[platform]
        return settings.get("choice") == target and accounts.selected(account)["id"] == target
    return True


def reason(platform):
    return f"{platform} requires the verified Bought Media destination. Other accounts are blocked."
