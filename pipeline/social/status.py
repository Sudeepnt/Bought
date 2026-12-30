"""What the desk shows for each network: connected as whom, what is missing, what to do next."""
from __future__ import annotations

from datetime import datetime, timedelta

from . import accounts, oauth, store
from .platforms import env

LABELS = {"discord": "Discord", "bluesky": "Bluesky", "x": "X", "youtube": "YouTube", "pinterest": "Pinterest", "linkedin": "LinkedIn", "instagram": "Instagram",
          "threads": "Threads", "facebook": "Facebook Page", "reddit": "Reddit", "tiktok": "TikTok", "snapchat": "Snapchat"}
KEYS = {"discord": ("CONNECT_DISCORD_WEBHOOK_URL",), "bluesky": ("CONNECT_BLUESKY_HANDLE", "CONNECT_BLUESKY_APP_PASSWORD")}
NOTES = {
    "discord": "A webhook for the news channel. Uploads the 1080p playback file; Discord upload limits may require a server upgrade.",
    "bluesky": "Handle plus an app password. Posts the film natively when Bluesky's video service accepts it, otherwise a link card with the picture.",
    "x": "Uploads the video natively with the dated briefing link. Paid posting is blocked until the owner sets a budget; videos over 140 seconds may require an eligible X subscription.",
    "snapchat": "Bought currently prepares a manual Spotlight post. Snapchat has a partner Public Profile API, but Bought has no approved app or connected profile for it yet.",
}
PRIVACY = {"youtube": ("public", "unlisted", "private"), "tiktok": ("SELF_ONLY", "PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR")}
DAYS_WARNING = 10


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
    if not login:
        ok = nets[platform].configured()
        saved=accounts.get(desk,platform)
        out.update(state="connected" if ok else "keys_missing", needs=[] if ok else list(KEYS[platform]), can_check=ok,name=saved['name'] if saved else None)
        return out
    a = accounts.get(desk, platform)
    if a:
        out.update(name=a["name"], expires=a["expires_at"], choices=[{"id": c["id"], "name": c["name"]} for c in a["settings"].get("choices", [])], choice=a["settings"].get("choice", ""),
                   fields=a["settings"], can_connect=oauth.app_ready(login))
        out["state"] = "reconnect" if a["status"] == "reconnect" else "connected"
        if a["status"] == "reconnect":
            out["detail"] = a.get("error") or "The sign-in ended."
        elif a["expires_at"] and not oauth.can_refresh(login) and store.parse(a["expires_at"]) - now < timedelta(days=DAYS_WARNING):
            out["state"] = "expiring"
            out["detail"] = f"This sign-in ends {a['expires_at'][:10]} and cannot be renewed automatically: connect again before then."
        elif a.get("error"):
            out["detail"] = "Last problem: " + a["error"]
        if out["via_buffer"]:
            out["state"] = "connected"
            out["detail"] = "Publishing through Buffer's official API. Test a film and check its delivery before treating this channel as live."
        return out
    if nets[platform].configured():                      # a token pasted into the server's settings file
        out.update(state="connected", name=(nets[platform].env_account() or {}).get("name"))
        if out["via_buffer"]:
            out["detail"] = "Publishing through Buffer's official API. Test a film and check its delivery before treating this channel as live."
        return out
    if oauth.app_ready(login):
        out.update(state="not_connected", can_connect=True)
    else:
        out.update(state="app_missing", needs=list(oauth.APPS[login]))
    out["can_check"] = False
    return out


def rows(desk, now: datetime, site: str, nets: dict) -> list[dict]:
    return [row(desk, p, now, site, nets) for p in store.PLATFORMS]
