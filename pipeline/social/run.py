"""The social loop. Called by the server's clock every tick (cheap when nothing is due) and by `python -m pipeline social ...`."""
from __future__ import annotations

import json
import logging
import fcntl
from datetime import datetime, timedelta

from . import accounts, brand, compose, instagram_delivery, instagram_relay, learn, platforms as pf, reddit_video, schedule, session, store

log = logging.getLogger("bought.social")
STALE_HOURS = 12                      # a post that missed its slot by this long is dropped, not posted late
METRIC_AGES_H = (1, 6, 24, 72, 168)   # when each post's numbers are read
PER_TICK = 3
RECHECK_MINUTES = (1, 2, 5, 10, 30, 60)


def plan_issue(desk, issue: dict, site: str, live_at: datetime, now: datetime) -> int:
    return compose.plan(desk, issue, site, live_at, now, lifts=learn.read().get("lifts"))


def plan_live(desk, now: datetime, site: str, public_dir) -> int:
    """Only the most recent public release is eligible. Never rebase its clock on a restart."""
    if not site:
        return 0
    store.migrate(desk)
    current = desk.execute("""SELECT date, live_at FROM issues WHERE state='live' AND live_at BETWEEN ? AND ?
                              ORDER BY live_at DESC LIMIT 1""",
                           (store.stamp(now - timedelta(hours=36)), store.stamp(now))).fetchone()
    if not current:
        return 0
    date = current["date"]
    try:
        issue = json.loads((public_dir / "issues" / date / "issue.json").read_text())
    except (OSError, ValueError):
        return 0
    if issue.get("issue") != date or issue.get("review_only") or issue.get("private_review"):
        return 0
    if not issue.get("videos") and (date >= compose.FIRST_DAILY_ROUNDUPS or
            desk.execute("SELECT 1 FROM social_posts WHERE issue=? LIMIT 1", (date,)).fetchone()):
        return 0
    return plan_issue(desk, issue, site, store.parse(current["live_at"]), now)


def post_one(desk, post, now: datetime, nets: dict) -> str:
    """Return posted, failed, waiting (blocked or pending delivery), or manual."""
    net = nets.get(post["platform"])
    if net is not None and net.manual:
        return "manual"
    if not net:
        return "waiting"
    features = json.loads(post["features"])
    relay = (post["platform"] == "instagram" and post["kind"] == "roundup" and isinstance(net, pf.Instagram)
             and (features.get("ig_transport") == "zernio" or instagram_relay.enabled(desk)))
    # The direct Graph login supplies insights and historical upload checks.
    # A normal Zernio send verifies its own pinned Instagram Login instead.
    if not relay and not net.configured():
        return "waiting"
    if store.settings(desk).get('enabled_'+post['platform'])!='1':
        return 'waiting'
    if post['platform']=='x' and isinstance(net,pf.X) and store.settings(desk)['allow_paid_x']!='1':
        return 'waiting'
    if post["kind"] == "roundup":
        stale = store.parse(post["scheduled_at"]) < now - timedelta(hours=STALE_HOURS)
        if desk.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='issues'").fetchone():
            live = desk.execute("SELECT date FROM issues WHERE state='live' AND live_at<=? ORDER BY live_at DESC LIMIT 1",
                                (store.stamp(now),)).fetchone()
            stale = stale or not live or live["date"] != post["issue"]
        if stale:
            desk.execute("UPDATE social_posts SET status='skipped',error='Outside the current public edition or posting window.' WHERE id=? AND status IN ('planned','failed')", (post["id"],))
            return "waiting"
        if isinstance(net, pf.Pinterest) and pf.env("BOUGHT_PINTEREST_STANDARD_ACCESS") != "1":
            return "waiting"
        if isinstance(net, pf.Reddit) and not reddit_video.approved():
            return "waiting"
        if isinstance(net, pf.Threads) and not session.meta_ready(net, now, due=True):
            return "waiting"
    if relay:
        return instagram_relay.dispatch(desk, post, features, net, now, STALE_HOURS)
    if post["kind"] == "roundup":
        features["dispatched_at"] = store.stamp(now)
    claimed = desk.execute("UPDATE social_posts SET status='sending',error=NULL,features=? WHERE id=? AND status IN ('planned','failed')",
                           (json.dumps(features), post['id'])).rowcount
    if not claimed:
        return 'waiting'
    item = {"id": post["id"], "kind": post["kind"], "text": post["text"], "link": post["link"], "media": json.loads(post["media"]), "now": store.stamp(now).replace("Z", ".000Z")}
    try:
        if isinstance(net, (pf.Reddit, pf.Instagram)) or (isinstance(net, pf.Buffer) and net.name in ("tiktok", "linkedin")):
            item.update(issue=post["issue"], position=json.loads(post["features"]).get("position"), target=post["target"])
        if isinstance(net, pf.Net):
            if net.name != post["platform"]:
                raise pf.PostError("The queued network does not match the publishing account.")
            # The Buffer adapter also guards standalone calls before using a shared workspace.
            if not isinstance(net, pf.Buffer):
                net.require_brand()
        if post["kind"] == "roundup" and not pf.media.pick_video(post["platform"], item["media"]):
            raise pf.PostError("No native video is attached to this roundup.")
        res = net.post(item)
        if not res.get("id"):
            raise pf.PostError("No provider ID returned. Check delivery before retrying.")
    except reddit_video.UnconfirmedSubmission as e:
        desk.execute("UPDATE social_posts SET status='restricted', error=? WHERE id=?", (str(e), post["id"]))
        return "waiting"
    except (pf.PostError, KeyError, ValueError) as e:
        desk.execute("UPDATE social_posts SET status='failed', error=? WHERE id=?", (str(e)[:300], post["id"]))
        log.warning("social post %s failed: %s", post["id"], str(e)[:200])
        return "failed"
    if res.get("pending") or res.get("restricted"):
        state = "restricted" if res.get("restricted") else "submitted"
        reason = "The provider has not confirmed a public video. Do not resend." if state == "restricted" else None
        features["provider"] = "buffer" if getattr(net, "via_buffer", False) else post["platform"]
        for k in ("checks", "next_check", "asset_id", "channel_id"):
            features.pop(k, None)
        if features["provider"] == "buffer":
            features.update(channel_id=net.channel, asset_id=res.get("asset_id"))
            if net.name == "linkedin":
                features["organization"] = brand.linkedin_organization()
        if features["provider"] == "instagram" and res.get("instagram_account"):
            features.update(ig_account=res["instagram_account"], ig_container=res["id"],
                            ig_transport=res.get("ig_transport", "video_url"),
                            next_check=store.stamp(now + timedelta(minutes=1)))
        desk.execute("UPDATE social_posts SET status=?, external_id=?, url=?, features=?, error=? WHERE id=?",
                     (state, res["id"], res.get("url"), json.dumps(features), reason, post["id"]))
        return "waiting"
    desk.execute("UPDATE social_posts SET status='posted', posted_at=?, external_id=?, url=?, error=NULL WHERE id=?", (store.stamp(now), res.get("id"), res.get("url"), post["id"]))
    return "posted"


def reconcile_submitted(desk, now: datetime, nets: dict, limit: int = 12) -> dict:
    """Check the original provider's receipt. Never upload a second copy while waiting."""
    result = {"posted": 0, "failed": 0}
    checked = 0
    for p in desk.execute("SELECT * FROM social_posts WHERE status='submitted' AND external_id IS NOT NULL ORDER BY scheduled_at").fetchall():
        if checked >= limit:
            break
        net = nets.get(p["platform"])
        features = json.loads(p["features"])
        provider = features.get("provider", "buffer")
        if features.get("next_check", "") > store.stamp(now):
            continue
        if provider == p["platform"] == "instagram" and isinstance(net, pf.Instagram):
            checked += 1
            try:
                if features.get("ig_transport") == "zernio":
                    outcome = instagram_relay.reconcile(desk, p, features, now)
                else:
                    outcome = instagram_delivery.finish(desk, p, features, net, now, STALE_HOURS)
                if outcome in result:
                    result[outcome] += 1
            except Exception as exc:
                # Do not log an exception payload or retry a possibly successful write.
                log.warning("Instagram delivery %s paused (%s)", p["id"], type(exc).__name__)
            continue
        if not net or not hasattr(net, "poll") or not net.configured():
            continue
        if provider != ("buffer" if getattr(net, "via_buffer", False) else p["platform"]):
            continue
        if provider == "buffer" and p["platform"] == "linkedin" and (
                not features.get("asset_id") or features.get("channel_id") != net.channel
                or features.get("organization") != brand.linkedin_organization()):
            desk.execute("UPDATE social_posts SET status='restricted',error=? WHERE id=? AND status='submitted'",
                         ("The LinkedIn company or video could not be matched to the original receipt.", p["id"]))
            continue
        if provider == "buffer" and features.get("channel_id", net.channel) != net.channel:
            continue
        if isinstance(net, pf.YouTube) and not brand.matches("youtube", accounts.get(desk, "youtube")):
            continue
        # Limit the cost of delayed or unavailable providers. Keep the original receipt.
        n = features.get("checks", 0)
        if n >= len(RECHECK_MINUTES):
            desk.execute("UPDATE social_posts SET status='restricted',error='Delivery unconfirmed. Check the existing post before retrying.' WHERE id=? AND status='submitted'", (p["id"],))
            continue
        features.update(checks=n + 1, next_check=store.stamp(now + timedelta(minutes=RECHECK_MINUTES[n])))
        desk.execute("UPDATE social_posts SET features=? WHERE id=? AND status='submitted'", (json.dumps(features), p["id"]))
        checked += 1
        try:
            remote = net.poll(p["external_id"])
        except (pf.PostError, KeyError, ValueError) as e:
            log.warning("Delivery check %s failed: %s", p["id"], str(e)[:160])
            continue
        if provider == "buffer" and remote.get("status") == "sent":
            if features.get("asset_id") and not any(a.get("type") == "video" and a.get("id") == features["asset_id"] for a in remote.get("assets", [])):
                remote = {"status": "restricted", "detail": "The published video does not match the submitted film. Check the existing post."}
            elif not remote.get("externalLink"):
                continue
        if remote.get("status") == "sent":
            desk.execute("UPDATE social_posts SET status='posted', posted_at=?, url=COALESCE(?,url), error=NULL WHERE id=? AND status='submitted'",
                         (store.stamp(now), remote.get("externalLink"), p["id"]))
            result["posted"] += 1
        elif remote.get("status") in ("restricted", "needs_approval", "draft"):
            desk.execute("UPDATE social_posts SET status='restricted', error=? WHERE id=? AND status='submitted'",
                         (remote.get("detail") or "Provider review required. Check the existing post before any retry.", p["id"]))
        elif remote.get("status") == "error":
            desk.execute("UPDATE social_posts SET status='failed', error=? WHERE id=? AND status='submitted'",
                         (remote.get("detail") or "The network could not publish the video. Check the channel.", p["id"]))
            result["failed"] += 1
    return result


def post_due(desk, now: datetime, nets: dict | None = None, limit: int = PER_TICK) -> dict:
    """Post what is due, only when the desk's switch is on. Networks without keys keep their posts planned."""
    store.migrate(desk)
    out = {"posted": 0, "failed": 0, "skipped": 0}
    cfg = store.settings(desk)
    if cfg["auto_post"] != "1":
        return out
    nets = nets or pf.all_platforms(desk=desk, now=now)
    stale = store.stamp(now - timedelta(hours=STALE_HOURS))
    retryable = "(status='failed' AND ((platform='pinterest' AND error='Pinterest is still processing the video') OR (platform='bluesky' AND error LIKE 'Bluesky video%')))"
    out["skipped"] = desk.execute(f"UPDATE social_posts SET status='skipped', error='Missed its time by more than 12 hours.' WHERE (status='planned' OR {retryable}) AND scheduled_at<? AND platform!='snapchat'", (stale,)).rowcount
    due = desk.execute(f"SELECT * FROM social_posts WHERE (status='planned' OR {retryable}) AND scheduled_at BETWEEN ? AND ? AND platform!='snapchat' ORDER BY scheduled_at,id LIMIT 40", (stale, store.stamp(now))).fetchall()
    waiting = {p["platform"] for p in due if p["kind"] == "roundup"
               and cfg.get("enabled_"+p["platform"]) == "1" and schedule.spaced(desk, p, now)}
    for name, adapter in (("facebook", pf.Facebook), ("threads", pf.Threads)):
        net = nets.get(name)
        if isinstance(net, adapter) and net.desk is not None and cfg["enabled_"+name] == "1":
            if not session.meta_ready(net, now, due=name in waiting):
                nets = {k: n for k, n in nets.items() if k != name}
    confirmed = reconcile_submitted(desk, now, nets)
    out["posted"] += confirmed["posted"]
    out["failed"] += confirmed["failed"]
    ig = nets.get("instagram")
    if isinstance(ig, pf.Instagram) and ig.desk is not None and cfg["enabled_instagram"] == "1":
        if instagram_relay.enabled(desk):
            if "instagram" not in waiting:
                instagram_relay.refresh(desk, now)
        elif not session.instagram_ready(ig, now, due="instagram" in waiting):
            nets = {name: net for name, net in nets.items() if name != "instagram"}
    try:
        pf.discover_buffer_channels([nets.get(name) for name in sorted(waiting)], now)
    except (pf.PostError, KeyError, TypeError, ValueError, AttributeError) as exc:
        # A provider outage must never stop the other five channels.
        log.warning("Could not check Buffer connections (%s)", type(exc).__name__)
    attempted = 0
    for p in due:
        if attempted >= limit:
            break
        if p["kind"] == "roundup" and not schedule.spaced(desk, p, now):
            continue
        r = post_one(desk, p, now, nets)
        if r in out:
            out[r] += 1
            attempted += 1
        elif r == "waiting" and desk.execute("SELECT status FROM social_posts WHERE id=?", (p["id"],)).fetchone()[0] in ("submitted", "restricted"):
            attempted += 1
    if not attempted and isinstance(nets.get("instagram"), pf.Instagram):
        try:
            out["posted"] += instagram_delivery.recover_receipt(desk, nets["instagram"], now, STALE_HOURS)
        except Exception as exc:
            log.warning("Could not check a delayed Instagram receipt (%s)", type(exc).__name__)
    return out


def refresh_metrics(desk, now: datetime, nets: dict | None = None, limit: int = 20, force: bool = False) -> int:
    """Read the numbers of posted posts at 1 h, 6 h, 24 h, 3 d and 7 d (force: every posted post now, on the desk's button). Returns how many snapshots were taken."""
    store.migrate(desk)
    nets = nets or pf.all_platforms(desk=desk, now=now)
    taken = 0
    paid_x = store.settings(desk).get("allow_paid_x") == "1"
    for p in desk.execute("SELECT * FROM social_posts WHERE status='posted' AND external_id IS NOT NULL AND posted_at IS NOT NULL ORDER BY posted_at DESC LIMIT 300").fetchall():
        if taken >= limit:
            break
        net = nets.get(p["platform"])
        if not net or not net.configured():
            continue
        if isinstance(net, pf.X) and not paid_x:
            continue
        if isinstance(net, pf.Net) and net.login:
            saved = accounts.get(desk, net.name) or net.env_account()
            if not brand.matches(net.name, saved):
                continue
            if isinstance(net, (pf.Facebook, pf.Threads)) and saved["settings"].get("meta_access", {}).get("ok") is False:
                continue
        if json.loads(p["features"]).get("provider") == "buffer" or getattr(net, "via_buffer", False):
            continue  # This key has no analytics grant. Never send a Buffer ID to a different API.
        n = desk.execute("SELECT COUNT(*) c FROM social_metrics WHERE post_id=?", (p["id"],)).fetchone()["c"]
        if not force and (n >= len(METRIC_AGES_H) or now < store.parse(p["posted_at"]) + timedelta(hours=METRIC_AGES_H[n])):
            continue
        try:
            m = net.metrics(p["external_id"])
        except (pf.PostError, KeyError, ValueError) as e:
            log.warning("social numbers %s: %s", p["id"], str(e)[:160])
            continue
        if m is None:                                    # a network that gives no numbers: a row of zeros keeps the schedule moving; clicks still count
            m = {"views": None, "likes": 0, "shares": 0, "replies": 0}
        desk.execute("INSERT OR REPLACE INTO social_metrics (post_id, at, views, likes, shares, replies, raw) VALUES (?,?,?,?,?,?,?)",
                     (p["id"], store.stamp(now), m.get("views"), m.get("likes"), m.get("shares"), m.get("replies"), json.dumps(m)))
        taken += 1
    return taken


def tick(desk, now: datetime, site: str, public_dir, nets: dict | None = None) -> dict:
    """What the server's clock calls: plan, post, read numbers, learn. Each step on its own, so one failing never stops the rest."""
    out = {}
    for name, fn in (("planned", lambda: plan_live(desk, now, site, public_dir)), ("refreshed", lambda: session.sweep(desk, now)), ("posts", lambda: post_due(desk, now, nets)),
                     ("numbers", lambda: refresh_metrics(desk, now, nets))):
        try:
            out[name] = fn()
        except Exception:
            log.exception("social %s failed", name)
    if out.get("numbers"):
        try:
            learn.write(desk, now)
        except Exception:
            log.exception("social learn failed")
    return out

def main():
    from datetime import timezone
    from .. import desk as dk
    now=datetime.now(timezone.utc)
    dk.data_dir().mkdir(parents=True,exist_ok=True)
    with (dk.data_dir()/'.social-worker.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return 0
        desk=dk.connect();cfg=dk.get_settings(desk)
        result=tick(desk,now,cfg['site_url'],dk.public_dir())
        try:
            if pf.Discord(desk=desk, now=now).configured():
                from . import discord_video
                discord_video.warm_next(desk, now, cfg['site_url'], dk.public_dir())
        except Exception:
            log.exception("Discord 1080p preparation failed. The upload will prepare its own copy.")
        try:
            from . import instagram_upload
            instagram_upload.warm_next(desk, now)
        except Exception as exc:
            log.warning("Instagram video preparation paused (%s). The due tick will check again.", type(exc).__name__)
        path=dk.out_dir()/'social-worker.json';path.parent.mkdir(parents=True,exist_ok=True)
        report=dict(checked_at=store.stamp(now),result=result,posting_enabled=store.settings(desk)['auto_post']=='1')
        temp=path.with_suffix('.tmp');temp.write_text(json.dumps(report,indent=2));temp.replace(path)
        print(json.dumps(report),flush=True)
        return 0 if all(k in result for k in ('planned','refreshed','posts','numbers')) else 2


if __name__=='__main__':raise SystemExit(main())
