"""Finish an Instagram roundup from its saved upload, including after a restart."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta

from . import accounts, brand, platforms as pf, schedule, session, store

RECEIPT = re.compile(r"[1-9][0-9]{0,23}")
UNCONFIRMED = "Instagram publication unconfirmed. Check the Reel before retrying."


def _clear_for_retry(net, selected, post, since):
    """A retry requires both a ready container and an unambiguous recent feed."""
    data = net.gcall("GET", selected["id"] + "/media", "Instagram recent Reels", selected["token"],
                     {"fields": "id,timestamp,caption,media_type", "limit": 25, "since": int(since.timestamp())})
    if not isinstance(data.get("data"), list) or (data.get("paging") or {}).get("next"):
        return False
    caption = pf.with_link(post["text"], post["link"])[:2200].strip()
    for item in data["data"]:
        at = datetime.fromisoformat(item["timestamp"].replace("Z", "+00:00"))
        if at >= since and (not item.get("caption") or item["caption"].strip() == caption):
            return False
    return True


def finish(desk, post, features, net, now, stale_hours):
    """Only this function publishes a saved container. Never replay an uncertain write."""
    cfg = store.settings(desk)
    if cfg["auto_post"] != "1" or cfg["enabled_instagram"] != "1":
        return
    container = post["external_id"]
    where = " WHERE id=? AND platform='instagram' AND status='submitted' AND external_id=? AND features=?"
    args = (post["id"], container, post["features"])

    def hold(message):
        desk.execute("UPDATE social_posts SET status='restricted',error=?" + where, (message, *args))
        return "failed"

    def later(minutes):
        features["next_check"] = store.stamp(now + timedelta(minutes=minutes))
        desk.execute("UPDATE social_posts SET features=?" + where, (json.dumps(features), *args))

    if (post["kind"] != "roundup" or not RECEIPT.fullmatch(container or "")
            or container != features.get("ig_container") or features.get("ig_account") != brand.IDS["instagram"]
            or net.name != "instagram" or net.desk is not desk):
        return hold("Instagram upload does not match the Bought Media account.")
    scheduled = store.parse(post["scheduled_at"])
    if now < scheduled:
        return
    live = desk.execute("SELECT date FROM issues WHERE state='live' AND live_at<=? ORDER BY live_at DESC LIMIT 1",
                        (store.stamp(now),)).fetchone()
    if not live or live["date"] != post["issue"] or now - scheduled > timedelta(hours=stale_hours):
        return hold("Instagram upload is outside the current edition or posting window.")
    if not schedule.spaced(desk, post, now) or not net.configured():
        return
    if not session.instagram_ready(net, now, due=True):
        return
    retry = features.get("ig_retry") is True
    try:
        net.require_brand()
        selected = net.sel()
        if selected["id"] != features["ig_account"]:
            return hold("Instagram account changed after upload.")
        progress = net.gcall("GET", container, "Instagram upload status", selected["token"], {"fields": "status_code"})
        state = progress.get("status_code")
        if state == "IN_PROGRESS":
            features["checks"] = features.get("checks", 0) + 1
            if features["checks"] >= 5:
                return hold("Instagram is still processing the saved upload. Check it before retrying.")
            return later(1)
        if state != "FINISHED":
            return hold(UNCONFIRMED if state == "PUBLISHED" else "Instagram did not confirm a ready upload.")
        if retry and not _clear_for_retry(net, selected, post, scheduled):
            return hold(UNCONFIRMED)
    except (pf.PostError, KeyError, ValueError, AttributeError, TypeError):
        return later(5)  # only read operations have happened
    # Commit the claim before calling Meta. A timeout, crash or missing receipt
    # cannot put an uncertain publication back into the automatic send queue.
    current = accounts.get(desk, "instagram")
    if not current or current["status"] != "connected" or accounts.selected(current)["token"] != selected["token"]:
        return
    if not desk.execute("UPDATE social_posts SET status='sending',error=NULL" + where, args).rowcount:
        return
    claimed = " WHERE id=? AND status='sending' AND external_id=?"
    key = (post["id"], container)
    try:
        code, response, _ = net.http("POST", net.graph() + "/" + selected["id"] + "/media_publish",
                                     headers=pf.FORM, raw=pf.form({"creation_id": container, "access_token": selected["token"]}))
    except Exception:
        code, response = 0, {}
    payload = response if isinstance(response, dict) else {}
    error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
    rejected = code == 400 and error.get("code") == -1 and error.get("error_subcode") == 2207085 and not payload.get("id")
    if rejected and not retry:
        features.update(ig_retry=True, next_check=store.stamp(now + timedelta(minutes=5)))
        desk.execute("UPDATE social_posts SET status='submitted',features=?,error=?" + claimed,
                     (json.dumps(features), "Instagram 2207085. Checking the same upload in five minutes.", *key))
        return
    reel = str(payload.get("id") or "")
    if code != 200 or error or not RECEIPT.fullmatch(reel) or reel == container:
        reason = "Instagram 2207085. Meta declined the saved upload twice. Check the connection." if rejected else UNCONFIRMED
        desk.execute("UPDATE social_posts SET status='restricted',error=?" + claimed, (reason, *key))
        return "failed"
    # Retain the permanent receipt even if the permalink read fails.
    desk.execute("UPDATE social_posts SET status='posted',external_id=?,posted_at=?,error=NULL" + claimed,
                 (reel, store.stamp(now), *key))
    try:
        link = net.gcall("GET", reel, "Instagram Reel", selected["token"], {"fields": "permalink"}).get("permalink")
        if re.fullmatch(r"https://(?:www\.)?instagram\.com/(?:reel|p)/[\w-]+/?", link or ""):
            desk.execute("UPDATE social_posts SET url=? WHERE id=? AND external_id=?", (link, post["id"], reel))
    except (pf.PostError, KeyError, TypeError, AttributeError, ValueError):
        pass
    return "posted"
