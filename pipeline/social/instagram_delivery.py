"""Finish an Instagram roundup from its saved upload, including after a restart."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta

from . import accounts, brand, platforms as pf, schedule, session, store

RECEIPT = re.compile(r"[1-9][0-9]{0,23}")
PERMALINK = re.compile(r"https://(?:www\.)?instagram\.com/(?:reel|p)/[\w-]+/?")
UNCONFIRMED = "Instagram publication unconfirmed. Check the Reel before retrying."


def _note_rejection(error, retry, token):
    """Keep Meta's short-lived support reference in the worker journal only."""
    # Don't log the response, provider text, headers, credentials or media URL.
    trace = error.get("fbtrace_id")
    if (not isinstance(token, str) or not isinstance(trace, str) or not re.fullmatch(r"[A-Za-z0-9_-]{10,32}", trace)
            or trace in token or token in trace):
        trace = "unavailable"
    transient = error.get("is_transient")
    logging.getLogger("bought.social").warning(
        "Instagram media_publish 2207085 attempt=%d transient=%s fbtrace_id=%s",
        2 if retry else 1, transient if type(transient) is bool else "unknown", trace)


def _clear_for_retry(net, selected, post, since, *, known_videos=None):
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
        if (known_videos is not None and at >= since and item.get("media_type") != "IMAGE"
                and item.get("id") not in known_videos):
            return False
    return True


def _clear_for_replacement(desk, net, selected, post, previous, since):
    """An operator-approved replacement must still be clear on the actual send tick."""
    if not isinstance(previous, list) or not 1 <= len(previous) <= 6:
        return False
    for old in previous:
        if not isinstance(old, str) or not RECEIPT.fullmatch(old) or old == post["external_id"]:
            return False
        state = net.gcall("GET", old, "Instagram prior upload", selected["token"], {"fields": "status_code"})
        if state.get("id") != old or state.get("status_code") not in {"FINISHED", "ERROR", "EXPIRED"}:
            return False
    known = {row[0] for row in desk.execute("""
        SELECT external_id FROM social_posts WHERE platform='instagram' AND issue=? AND kind='roundup'
            AND id!=? AND status='posted' AND posted_at IS NOT NULL AND external_id IS NOT NULL
    """, (post["issue"], post["id"]))}
    return _clear_for_retry(net, selected, post, since, known_videos=known)


def recover_receipt(desk, net, now, stale_hours):
    """Check one uncertain write on an idle tick. This path never publishes."""
    cfg = store.settings(desk)
    if (cfg["auto_post"] != "1" or cfg["enabled_instagram"] != "1"
            or net.desk is not desk or net.name != "instagram" or not net.configured()):
        return 0
    recent = desk.execute("""
        SELECT * FROM social_posts
        WHERE platform='instagram' AND kind='roundup' AND status IN ('restricted','sending')
          AND external_id IS NOT NULL AND posted_at IS NULL AND scheduled_at BETWEEN ? AND ?
          AND issue=(SELECT date FROM issues WHERE state='live' AND live_at<=? ORDER BY live_at DESC LIMIT 1)
        ORDER BY scheduled_at LIMIT 3
    """, (store.stamp(now - timedelta(hours=stale_hours)), store.stamp(now), store.stamp(now))).fetchall()
    for p in recent:
        f = json.loads(p["features"])
        container = p["external_id"]
        checks = f.get("ig_receipt_checks", 0)
        if (checks not in (0, 1) or f.get("provider") != "instagram"
                or f.get("ig_account") != brand.IDS["instagram"] or not f.get("dispatched_at")
                or not RECEIPT.fullmatch(container) or container != f.get("ig_container")):
            continue
        start = max(store.parse(p["scheduled_at"]), store.parse(f["dispatched_at"]))
        last = store.parse(f.get("ig_receipt_at") or f.get("next_check") or f["dispatched_at"])
        if now < max(start, last) + timedelta(minutes=60 if checks else 15):
            continue
        net.require_brand()
        selected = net.sel()
        if selected["id"] != f["ig_account"]:
            return 0
        # Persist the read limit across restarts, even when Meta is unavailable.
        f.update(ig_receipt_checks=checks + 1, ig_receipt_at=store.stamp(now))
        updated = json.dumps(f)
        where = " WHERE id=? AND platform='instagram' AND status=? AND external_id=? AND features=?"
        key = (p["id"], p["status"], container)
        if not desk.execute("UPDATE social_posts SET features=?" + where, (updated, *key, p["features"])).rowcount:
            return 0
        state = net.gcall("GET", container, "Instagram upload status", selected["token"], {"fields": "status_code"})
        if state.get("status_code") != "PUBLISHED" or state.get("id", container) != container:
            return 0
        result = net.gcall("GET", selected["id"] + "/media", "Instagram published Reels", selected["token"],
                           {"fields": "id,timestamp,caption,username,media_type,media_product_type,permalink",
                            "limit": 25, "since": int(start.timestamp())})
        if not isinstance(result.get("data"), list) or (result.get("paging") or {}).get("next"):
            return 0
        caption = pf.with_link(p["text"], p["link"])[:2200].strip()
        found = [item for item in result["data"] if (item.get("caption") or "").strip() == caption]
        if not caption or len(found) != 1:
            return 0
        item = found[0]
        at = datetime.fromisoformat(item["timestamp"].replace("Z", "+00:00"))
        reel, link = item["id"], item["permalink"]
        if (not start <= at <= now or not RECEIPT.fullmatch(reel) or reel == container
                or brand.handle(item["username"]) != brand.HANDLES["instagram"]
                or item["media_type"] != "VIDEO" or item["media_product_type"] != "REELS"
                or not PERMALINK.fullmatch(link)):
            return 0
        # Never credit a Reel that already belongs to another post.
        return desk.execute("""UPDATE social_posts SET status='posted',external_id=?,url=?,posted_at=?,error=NULL"""
                            + where + """ AND text=? AND NOT EXISTS
                            (SELECT 1 FROM social_posts WHERE platform='instagram' AND external_id=? AND status='posted')""",
                            (reel, link, store.stamp(at), *key, updated, p["text"], reel)).rowcount
    return 0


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
    if (accounts.get(desk, "instagram") or {}).get("settings", {}).get("ig_transport") == "zernio":
        return hold("Instagram now uses Zernio. Check the earlier direct upload before any replacement.")
    scheduled = store.parse(post["scheduled_at"])
    if now < scheduled:
        return
    live = desk.execute("SELECT date,live_at FROM issues WHERE state='live' AND live_at<=? ORDER BY live_at DESC LIMIT 1",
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
        if state != "FINISHED" or progress.get("id", container) != container:
            return hold(UNCONFIRMED if state == "PUBLISHED" else "Instagram did not confirm a ready upload.")
        if "ig_previous_containers" in features:
            if not _clear_for_replacement(desk, net, selected, post, features["ig_previous_containers"],
                                          store.parse(live["live_at"])):
                return hold(UNCONFIRMED)
        elif retry and not _clear_for_retry(net, selected, post, scheduled):
            return hold(UNCONFIRMED)
    except (pf.PostError, KeyError, ValueError, AttributeError, TypeError):
        return later(5)  # only read operations have happened
    # Commit the claim before calling Meta. A timeout, crash or missing receipt
    # cannot put an uncertain publication back into the automatic send queue.
    current = accounts.get(desk, "instagram")
    if not current or current["status"] != "connected" or accounts.selected(current)["token"] != selected["token"]:
        return
    if not desk.execute("UPDATE social_posts SET status='sending',error=NULL" + where + """
            AND NOT EXISTS (SELECT 1 FROM social_accounts WHERE platform='instagram'
                            AND json_extract(settings,'$.ig_transport')='zernio')""", args).rowcount:
        return
    claimed = " WHERE id=? AND status='sending' AND external_id=?"
    key = (post["id"], container)
    try:
        endpoint = net.graph() + "/" + selected["id"] + "/media_publish"
        if features.get("ig_transport") == "reels_url":
            code, response, _ = net.http("POST", endpoint, headers={"Authorization": "Bearer " + selected["token"]},
                                         body={"creation_id": container})
        else:
            code, response, _ = net.http("POST", endpoint, headers=pf.FORM,
                                         raw=pf.form({"creation_id": container, "access_token": selected["token"]}))
    except Exception:
        code, response = 0, {}
    payload = response if isinstance(response, dict) else {}
    error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
    rejected = code == 400 and error.get("code") == -1 and error.get("error_subcode") == 2207085 and not payload.get("id")
    # Older responses omitted is_transient. A present flag must explicitly
    # permit retry. Held uploads still get the two read-only receipt checks.
    if rejected and not retry and error.get("is_transient", True) is True:
        features.update(ig_retry=True, next_check=store.stamp(now + timedelta(minutes=5)))
        desk.execute("UPDATE social_posts SET status='submitted',features=?,error=?" + claimed,
                     (json.dumps(features), "Instagram 2207085. Checking the same upload in five minutes.", *key))
        _note_rejection(error, retry, selected["token"])
        return
    reel = str(payload.get("id") or "")
    if code != 200 or error or not RECEIPT.fullmatch(reel) or reel == container:
        reason = "Instagram 2207085. Meta declined publication. Check for a Reel before resending." if rejected else UNCONFIRMED
        desk.execute("UPDATE social_posts SET status='restricted',error=?" + claimed, (reason, *key))
        if rejected:
            _note_rejection(error, retry, selected["token"])
        return "failed"
    # Retain the permanent receipt even if the permalink read fails.
    desk.execute("UPDATE social_posts SET status='posted',external_id=?,posted_at=?,error=NULL" + claimed,
                 (reel, store.stamp(now), *key))
    try:
        link = net.gcall("GET", reel, "Instagram Reel", selected["token"], {"fields": "permalink"}).get("permalink")
        if PERMALINK.fullmatch(link or ""):
            desk.execute("UPDATE social_posts SET url=? WHERE id=? AND external_id=?", (link, post["id"], reel))
    except (pf.PostError, KeyError, TypeError, AttributeError, ValueError):
        pass
    return "posted"
