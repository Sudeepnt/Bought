"""What the desk shows for each network: connected as whom, what is missing, what to do next."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from . import accounts, brand, instagram_delivery, media, oauth, reddit_video, store
from .platforms import PostError, env

LABELS = {"discord": "Discord", "bluesky": "Bluesky", "x": "X", "youtube": "YouTube", "pinterest": "Pinterest", "linkedin": "LinkedIn", "instagram": "Instagram",
          "threads": "Threads", "facebook": "Facebook Page", "reddit": "Reddit", "tiktok": "TikTok", "snapchat": "Snapchat"}
KEYS = {"discord": ("CONNECT_DISCORD_WEBHOOK_URL",), "bluesky": ("CONNECT_BLUESKY_HANDLE", "CONNECT_BLUESKY_APP_PASSWORD")}
NOTES = {
    "discord": "A webhook for the news channel. Uploads the 1080p playback file; Discord upload limits may require a server upgrade.",
    "bluesky": "The Bought Media handle and app password are required. Daily videos must upload natively.",
    "x": "Uploads the video natively with the dated briefing link. Paid posting is blocked until the owner sets a budget; videos over 140 seconds may require an eligible X subscription.",
    "snapchat": "Bought currently prepares a manual Spotlight post. Snapchat has a partner Public Profile API, but Bought has no approved app or connected profile for it yet.",
}
PRIVACY = {"youtube": ("public", "unlisted", "private"), "tiktok": ("SELF_ONLY", "PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR")}
DAYS_WARNING = 10
DAILY_CHANNELS = ("discord", "bluesky", "facebook", "instagram", "threads", "pinterest", "x",
                  "youtube", "linkedin", "tiktok", "reddit")


def instagram_alert(desk, now):
    """Show current and recent problems on Home even when the scheduled service exited cleanly."""
    if not desk.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='social_posts'").fetchone():
        return None
    rows = desk.execute("""SELECT p.issue, p.status, p.error, p.features FROM social_posts p
        JOIN issues i ON i.date=p.issue AND i.state='live'
        WHERE p.platform='instagram' AND p.kind='roundup' AND i.live_at<=?
          AND p.scheduled_at BETWEEN ? AND ? AND p.posted_at IS NULL
          AND (p.status IN ('restricted','failed','skipped')
            OR (p.status IN ('sending','submitted','planned') AND p.scheduled_at<=?))
        ORDER BY p.scheduled_at DESC""",
        (store.stamp(now), store.stamp(now - timedelta(hours=48)), store.stamp(now),
         store.stamp(now - timedelta(minutes=15)))).fetchall()
    unresolved, declined = [], 0
    for row in rows:
        flags = json.loads(row["features"])
        if flags.get("delivery_mode") == "manual":
            continue
        if (row["status"] == "submitted" and flags.get("ig_transport") != "zernio"
                and flags.get("next_check", "") > store.stamp(now)):
            continue
        unresolved.append(row)
        reason = str(row["error"] or "")
        declined += int(reason.startswith("Instagram 2207085.") or "subcode 2207085" in reason)
    if not unresolved:
        return None
    count = len(unresolved)
    note = f" Meta declined publication for {declined} (2207085)." if declined else ""
    return (f"Instagram has {count} unconfirmed {'Reel' if count == 1 else 'Reels'} due in the past 48 hours."
            f"{note} Latest affected issue {unresolved[0]['issue']}.")


def delivery_summary(posts, connections, cfg, latest=None):
    """Count distinct videos and receipts for one public edition, with no network calls."""
    latest = latest or max((p["issue"] for p in posts), default="")
    daily = [p for p in posts if p["issue"] == latest and p["kind"] == "roundup"]
    by_name = {c["platform"]: c for c in connections}
    result = {"issue": latest, "queued": len(daily), "delivered": [], "remaining": [], "total": 0}
    result.update(channels=0, scheduled=0, held=0, awaiting=0)
    for platform in DAILY_CHANNELS:
        c = by_name.get(platform, {})
        items = [p for p in daily if p["platform"] == platform]
        videos, receipts, native_ids, assets = set(), set(), set(), set()
        manual_reels = set()
        for p in items:
            if p["status"] != "posted" or not p["external_id"]:
                continue
            flags = json.loads(p["features"])
            if platform == "reddit" and (flags.get("provider") != "reddit" or not p["url"]
                    or p["url"] != brand.reddit_video_url(p["external_id"])):
                continue
            if flags.get("delivery_mode") == "manual" or flags.get("has_video") != "1":
                continue
            if platform == "instagram" and (flags.get("ig_container") == p["external_id"]
                    or flags.get("ig_account", brand.IDS["instagram"]) != brand.IDS["instagram"]):
                continue  # An upload reference or another account is never a Reel receipt.
            if platform == "instagram" and flags.get("ig_transport") == "zernio" and (
                    flags.get("ig_verified") is not True or not flags.get("ig_job")
                    or not instagram_delivery.RECEIPT.fullmatch(p["external_id"])
                    or not instagram_delivery.PERMALINK.fullmatch(p["url"] or "")
                    or "/reel/" not in p["url"] or not p["posted_at"]):
                continue
            if platform == "instagram" and flags.get("manual_instagram_upload"):
                manual_reels.add(p["external_id"])
                continue
            if platform == "youtube" and flags.get("provider") not in ("youtube", "buffer"):
                continue  # Older uploads did not confirm public visibility.
            video = media.pick_video(platform, json.loads(p["media"]))
            if not video or video in videos or p["external_id"] in receipts:
                continue
            if platform == "tiktok":
                native_id = brand.tiktok_video_id(p["url"])
                if (flags.get("provider") != "buffer" or not flags.get("asset_id") or not flags.get("channel_id")
                        or not native_id or native_id in native_ids):
                    continue
                native_ids.add(native_id)
            if platform == "linkedin" and flags.get("provider") == "buffer":
                native_id = brand.linkedin_post_id(p["url"])
                if (not flags.get("channel_id") or not flags.get("asset_id") or flags["asset_id"] in assets
                        or not flags.get("organization") or flags["organization"] != brand.linkedin_organization()
                        or not native_id or native_id in native_ids):
                    continue
                assets.add(flags["asset_id"])
                native_ids.add(native_id)
            videos.add(video)
            receipts.add(p["external_id"])
        count = len(videos)
        result["total"] += count
        result["channels"] += int(count > 0)
        result["held"] += sum(p["status"] in ("restricted", "failed") for p in items)
        result["awaiting"] += sum(p["status"] in ("sending", "submitted") for p in items)
        if (cfg.get("auto_post") == "1" and cfg.get("enabled_" + platform) == "1"
                and c.get("state") in ("connected", "configured", "expiring")
                and (platform != "x" or c.get("via_buffer") or cfg.get("allow_paid_x") == "1")
                and (platform not in ("linkedin", "tiktok") or c.get("via_buffer"))):
            result["scheduled"] += sum(p["status"] == "planned"
                                      and json.loads(p["features"]).get("delivery_mode") != "manual" for p in items)
        states = {p["status"] for p in items}
        if count == 3:
            why = "Delivered through Buffer" if any(json.loads(p["features"]).get("provider") == "buffer" for p in items) else "Delivered"
            if c.get("state") == "reconnect":
                why += ". Reconnect before the next release."
            elif c.get("meta_hold"):
                why += ". New videos are waiting for Meta access."
        elif platform == "instagram" and any(p["status"] == "restricted" and
                (str(dict(p).get("error") or "").startswith("Instagram 2207085.")
                 or "subcode 2207085" in str(dict(p).get("error") or "")) for p in items):
            why = "Meta processed the upload but declined publication (2207085). Check the Reel before resending."
        elif platform == "instagram" and "restricted" in states and c.get("via_zernio"):
            why = "Instagram delivery held. Check the reason in Posts before resending."
        elif "restricted" in states:
            why = "Check visibility or approval on the existing upload."
        elif "failed" in states:
            why = "Check the upload error in Posts."
        elif platform == "instagram" and any(p["status"] == "submitted" and
                json.loads(p["features"]).get("ig_previous_containers") for p in items):
            why = "Recovery queued. Instagram publication is still unconfirmed."
        elif states.intersection(("sending", "submitted")):
            why = "Awaiting delivery confirmation."
        elif cfg.get("enabled_" + platform) != "1":
            why = "Publishing paused."
        elif c.get("awaiting_buffer"):
            why = c["detail"]
        elif platform == "x" and cfg.get("allow_paid_x") != "1" and not c.get("via_buffer"):
            why = "Paid API off. Connect the Bought X channel in Buffer."
        elif ((platform in ("linkedin", "tiktok") and not c.get("via_buffer"))
              or c.get("state") in ("blocked", "reconnect")):
            why = c.get("detail") or "Check publishing access."
        elif c.get("state") not in ("connected", "configured", "expiring"):
            why = "Connect the Bought Media channel."
        elif cfg.get("auto_post") != "1":
            why = "Automatic posting paused."
        elif "skipped" in states:
            why = "A delivery slot was missed or skipped."
        else:
            why = "Scheduled" if items else "No videos queued yet."
        if manual_reels:
            note = f"{count} via API, {len(manual_reels)} posted manually."
            why = note if count + len(manual_reels) == 3 else note + " " + why
        result["delivered" if count == 3 else "remaining"].append((platform, count, why))
    return result


def row(desk, platform: str, now: datetime, site: str, nets: dict) -> dict:
    login = oauth.NETWORK_LOGIN.get(platform)
    out = {"platform": platform, "label": LABELS[platform], "login": login, "state": "not_connected", "name": None, "detail": NOTES.get(platform, ""), "needs": [], "expires": None,
           "choices": [], "choice": "", "fields": {}, "callback": None, "can_connect": False, "can_check": True,
           "via_buffer": bool(getattr(nets[platform], "via_buffer", False) and nets[platform].configured())}
    if login:
        l = oauth.LOGINS[login]
        out["callback"] = oauth.callback_uri(site, login) if site else None
        out["detail"] = l.note
    if platform == "snapchat":
        out.update(state="manual", can_check=False)
        return out
    if getattr(nets[platform], "via_buffer", False) and not out["via_buffer"]:
        net = nets[platform]
        if net.automatic and net.key and net.organization and platform in net.DISCOVERABLE:
            out.update(state="not_connected", callback=None, awaiting_buffer=True,
                       detail="Waiting for the Bought Media channel in Buffer. Test checks again now.")
            return out
        out.update(state="blocked", callback=None, can_check=False,
                   detail="Complete the Buffer workspace settings. Direct posting is disabled for this route.")
        return out
    if out["via_buffer"]:
        if platform == "linkedin":
            out.update(state="configured", callback=None, name="Bought Media company Page",
                       detail="Buffer checks the company Page ID before every upload. Personal profiles are blocked.")
            return out
        name = brand.tiktok_buffer_handle() if platform == "tiktok" else brand.HANDLES[platform]
        out.update(state="configured", callback=None, name="@" + name,
                   detail="Buffer checks the Bought Media destination before upload. Test checks the live channel.")
        return out
    if not login:
        ok = nets[platform].configured()
        if ok and platform == "bluesky" and brand.handle(nets[platform].handle) != brand.HANDLES["bluesky"]:
            out.update(state="blocked", detail=brand.reason(platform), can_check=False)
            return out
        saved=accounts.get(desk,platform)
        out.update(state="connected" if ok else "keys_missing", needs=[] if ok else list(KEYS[platform]), can_check=ok,name=saved['name'] if saved else None)
        return out
    a = brand.publishing_account(desk, platform)
    if platform == "reddit" and not reddit_video.approved():
        out.update(state="blocked", callback=None, can_check=False,
                   detail="Reddit needs approved native video publishing for Bought’s own profile. Link posts are disabled for daily videos.")
        return out
    if platform == "reddit":
        out["detail"] = "Uploads only to Bought Media’s profile and waits for the native video to finish processing."
        try:
            reddit_video.media_client()
        except PostError as e:
            out.update(state="blocked", can_check=False, detail=str(e))
            return out
    if platform == "tiktok" and not a and not oauth.app_ready(login):
        # Direct app keys only unlock the private test uploader. The daily
        # publisher needs a verified partner route before it can send.
        out.update(state="blocked", callback=None, can_check=False,
                   detail="Connect Bought Media’s TikTok profile through an approved publishing partner. Direct app keys only enable private tests.")
        return out
    if (platform == "linkedin" and not a and not nets[platform].configured()) or (a and not brand.matches(platform, a)):
        out.update(state="blocked", callback=None, can_check=False,
                   detail=oauth.LOGINS[login].note if platform == "linkedin" else brand.reason(platform))
        return out
    if a:
        settings = a["settings"]
        if platform == "instagram" and settings.get("ig_transport") == "zernio":
            check = settings.get("ig_relay_check") or {}
            state = "configured"
            try:
                if now - store.parse(check["at"]) < timedelta(minutes=75) and check.get("ok") is True:
                    state = "connected"
            except (KeyError, TypeError, ValueError):
                pass
            detail = "The VPS checks @boughtmediahq through Zernio before each upload."
            if isinstance(check, dict) and check.get("ok") is False:
                state = "blocked"
                detail = "Zernio could not verify publishing access for @boughtmediahq. Check the Instagram connection."
            elif a["status"] == "reconnect":
                detail += " Reconnect the direct Meta login for insights."
            out.update(state=state, name=a["name"], via_zernio=True, callback=None, detail=detail)
            return out
        choices = [{"id": c["id"], "name": c.get("name") or c["id"]} for c in settings.get("choices", []) if c.get("id") and c["id"] == settings.get("choice")]
        out.update(name=a["name"], expires=a["expires_at"], choices=choices, choice=settings.get("choice", ""),
                   fields={k: settings[k] for k in ("privacy", "subreddit") if k in settings}, can_connect=oauth.app_ready(login))
        out["state"] = "reconnect" if a["status"] == "reconnect" else "connected"
        if platform == "x" and store.settings(desk)["allow_paid_x"] != "1":
            out.update(can_check=False, detail=NOTES["x"])
        if a["status"] == "reconnect":
            out["detail"] = a.get("error") or "The sign-in ended."
        elif platform in ("facebook", "threads") and settings.get("meta_access", {}).get("ok") is False:
            out.update(state="blocked", meta_hold=True, detail=(
                "Meta could not verify publishing access. Check the developer account, then select Test. "
                "Bought keeps unsent videos queued and checks again while they are current."))
        elif platform == "instagram" and settings.get("system_user_id"):
            out["detail"] = a.get("error") or "Bought’s Instagram system user. Access is checked before every upload."
            if a["expires_at"] and store.parse(a["expires_at"]) - now <= timedelta(days=2):
                out.update(state="expiring", detail="Instagram renewal is due. Check the system user if this notice persists.")
        elif platform == "pinterest" and env("BOUGHT_PINTEREST_STANDARD_ACCESS") != "1":
            out.update(state="blocked", detail="Direct video Pins need Standard access. The public board can still be checked.")
        elif a["expires_at"] and not oauth.can_refresh(login) and store.parse(a["expires_at"]) - now < timedelta(days=DAYS_WARNING):
            out["state"] = "expiring"
            out["detail"] = f"This sign-in ends {a['expires_at'][:10]} and cannot be renewed automatically: connect again before then."
        elif a.get("error"):
            out["detail"] = "Last problem: " + a["error"]
        return out
    if nets[platform].configured():                      # a token pasted into the server's settings file
        account = nets[platform].env_account()
        if brand.matches(platform, account):
            out.update(state="connected", name=account.get("name"))
        else:
            out.update(state="blocked", detail=brand.reason(platform), can_check=False)
        return out
    if oauth.app_ready(login):
        out.update(state="not_connected", can_connect=True)
    else:
        out.update(state="app_missing", needs=list(oauth.APPS[login]))
    out["can_check"] = False
    return out


def rows(desk, now: datetime, site: str, nets: dict) -> list[dict]:
    return [row(desk, p, now, site, nets) for p in store.PLATFORMS]
