"""The day's posts from the live issue. Only the issue's own words (title and dek as published, section, video length) and a short link to
us: no rewritten claims, no full article text. Several styles are tried on purpose so the numbers can say which one works."""
from __future__ import annotations

import random
import re
from datetime import datetime, timedelta
from urllib.parse import urljoin, urlsplit

from . import store

FIRST_DAILY_ROUNDUPS = "2026-12-27"

LIMITS = {"bluesky": 300, "x": 280, "linkedin": 3000, "discord": 1900, "youtube": 4000, "pinterest": 480, "instagram": 2000, "threads": 480, "facebook": 3000,
          "reddit": 300, "tiktok": 140, "snapchat": 250}
NO_LINK = ("instagram", "tiktok", "snapchat")        # links in these captions are not clickable: say where to find the story instead
TAGS = {"AI": "#AI", "Business": "#business", "Technology": "#tech", "Founders": "#startups", "Launches": "#launch", "Geopolitics": "#world"}
NEEDS_FILM = ("youtube", "instagram", "tiktok", "snapchat", "pinterest")     # no "today's issue" text post here: these need a film or a picture
HASHTAG_NETS = ("instagram", "tiktok", "youtube", "threads", "snapchat")
LINK_LEN = 28                    # a short link as the network counts it
STYLES = ("headline_dek", "headline", "kicker", "video_cta")


def clip(text: str, room: int) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    if len(text) <= room:
        return text
    return text[:max(room - 1, 0)].rsplit(" ", 1)[0].rstrip(",;:- ") + "…"


def build_text(style: str, platform: str, s: dict, kind: str, n_stories: int = 0) -> str:
    """The post text with {link} where the short link goes; always within the network's limit."""
    room = LIMITS[platform] - LINK_LEN - 6 - (22 if platform in HASHTAG_NETS else 0)
    title, dek, kick = (s.get("t") or "").strip(), (s.get("dek") or "").strip(), (s.get("kick") or "").strip()
    if kind == "issue":
        head = f"Today's Bought: {n_stories} stories in tech, AI and business, each with a short video."
        return f"{clip(head, room)}\n\n{tail(platform, {})}"
    if style == "headline":
        body = clip(title, room)
    elif style == "kicker" and kick:
        body = clip(f"{kick.upper()}: {title}", room)
    elif style == "video_cta" and s.get("len"):
        secs = round(float(s["len"]))
        body = clip(title, room - 22) + f"\n\n▶ {secs}-second video"
    else:
        body = clip(title, room)
        left = room - len(body) - 2
        if dek and left > 40:
            body += "\n\n" + clip(dek, left)
    return f"{body}\n\n{tail(platform, s)}"


def tail(platform: str, s: dict) -> str:
    """The end of every post: the link (or, where links are dead, where to find us) and a few hashtags where they help."""
    if platform == "instagram":
        end = "Read the full newspaper at bought.media"
    elif platform in NO_LINK:
        end = "Full story: bought.media (link in bio)"
    else:
        end = "{link}"
    tags = " ".join(dict.fromkeys(["#BoughtMedia", TAGS.get(s.get("cat") or "", "#news")])) if platform in HASHTAG_NETS else ""
    return end + (("\n" + tags) if tags else "")


def features(platform: str, kind: str, style: str, s: dict, hour: int, weekday: int, position: int) -> dict:
    title = s.get("t") or ""
    return {"platform": platform, "kind": kind, "style": style, "category": s.get("cat") or "", "hour": f"{hour:02d}", "weekday": str(weekday),
            "has_video": "1" if s.get("video") else "0", "has_number": "1" if re.search(r"\d", title) else "0",
            "len_bucket": "short" if len(title) < 60 else "mid" if len(title) < 90 else "long", "position": "top" if position < 2 else "rest"}


def _lift(lifts: dict, feat: str, value: str, platform: str) -> float:
    return ((lifts or {}).get(feat) or {}).get(str(value), {}).get("lift", 1.0)


def pick_style(lifts: dict, platform: str, rng: random.Random, explore: float) -> str:
    if rng.random() < explore or not lifts:
        return rng.choice(STYLES)
    return max(STYLES, key=lambda st: (_lift(lifts, "style", st, platform), rng.random()))


def order_stories(stories: list, lifts: dict, rng: random.Random, explore: float) -> list:
    """The stories with a video, the likeliest hits first (the first slot is the freshest). Page order until there are numbers; sometimes shuffled to explore."""
    vids = [s for s in stories if s.get("video")]
    if not lifts or rng.random() < explore:
        return vids if not lifts else rng.sample(vids, len(vids))
    def pred(s):
        f = features("", "story", "", s, 0, 0, 0)
        return _lift(lifts, "category", f["category"], "") * _lift(lifts, "has_number", f["has_number"], "") * _lift(lifts, "len_bucket", f["len_bucket"], "")
    return sorted(vids, key=lambda s: -pred(s))


def plan(desk, issue: dict, site: str, live_at: datetime, now: datetime, lifts: dict | None = None, rng: random.Random | None = None) -> int:
    """Plan the issue's posts on every enabled network. Safe to run again: what is planned already stays as it was. Returns how many are new."""
    rng = rng or random.Random()
    if issue.get("review_only") or issue.get("private_review"):
        raise ValueError("Private reviews cannot become social posts")
    if not issue.get("videos") and issue["issue"] >= FIRST_DAILY_ROUNDUPS:
        raise ValueError("Three published roundup videos are required")
    cfg = store.settings(desk, legacy_stories=not issue.get('videos'))
    if issue.get('videos'):
        return plan_roundups(desk, issue, site, live_at, now, cfg)
    explore = float(cfg["explore"])
    slots = sorted(int(x) for x in cfg["slots"].split(",") if x.strip().isdigit())
    date = issue["issue"]
    stories = issue.get("stories") or []
    new = 0
    for platform in store.PLATFORMS:
        if cfg[f"enabled_{platform}"] != "1":
            continue
        cap = min(int(cfg[f"max_{platform}"]), len(slots))
        picks = ([] if platform in NEEDS_FILM else [("issue", {"uid": ""})]) + [("story", s) for s in order_stories(stories, lifts or {}, rng, explore)]
        for i, (kind, s) in enumerate(picks[:cap]):
            when = live_at + timedelta(minutes=slots[i])
            style = "plain" if kind == "issue" else pick_style(lifts or {}, platform, rng, explore)
            text = build_text(style, platform, s, kind, len(stories))
            target = f"{site.rstrip('/')}/" if kind == "issue" else f"{site.rstrip('/')}/s/{s['uid']}/"
            media = {"title": "Today's Bought"} if kind == "issue" else {"video": s.get("video"), "poster": s.get("poster"), "reel": s.get("reel"), "title": s.get("t")}
            feats = features(platform, kind, style, s, when.hour, when.weekday(), i)
            if store.add_post(desk, now, site, date, platform, kind, s.get("uid", ""), text, target, media, feats, when):
                new += 1
    return new


def instagram_caption(issue, video):
    """Identify each day's Reel even when the section and story count repeat."""
    day = datetime.strptime(issue["issue"], "%Y-%m-%d").strftime("%d %B %Y").lstrip("0")
    title = clip(video["title"], 180)
    parts = [f'{title} · {day} · {len(video["chapters"])} stories']
    # Only include complete headlines from this film's own published chapters.
    by_id = {s["uid"]: s for s in issue["stories"]}
    for chapter in video["chapters"][:2]:
        headline = (by_id[chapter["id"]].get("t") or "").strip()
        if (0 < len(headline) <= 200 and not re.search(r"[@#{}\r\n]|https?://|www\.", headline, re.I)
                and headline not in parts):
            parts.append(headline)
    return "\n\n".join(parts + [tail("instagram", {})])


def plan_roundups(desk, issue, site, live_at, now, cfg):
    """Exactly the three published films per enabled network, never per-story films."""
    from ..edition_contract import require_count, require_roundups
    require_count(issue['stories']); require_roundups(issue)
    if issue.get('review_only') or issue.get('private_review'):
        raise ValueError('Private reviews cannot become social posts')
    slots = store.video_slots(cfg['slots'], stored=True)
    # Check the entire set before queuing the first upload, even across worker restarts.
    sources = [urljoin(site.rstrip('/')+'/', v.get('playback') or v['video']) for v in issue['videos']]
    if any(urlsplit(url).netloc != urlsplit(site).netloc or not url.startswith('https://') for url in sources):
        raise ValueError('Social video must come from Bought storage')
    dated_film = rf"/issues/{re.escape(issue['issue'])}/[A-Za-z0-9_.-]+\.mp4"
    if any(not re.fullmatch(dated_film, urlsplit(url).path) for url in sources):
        raise ValueError('Each briefing must be a film from this edition')
    if len({urlsplit(url).path for url in sources}) != 3 or len({v['video'] for v in issue['videos']}) != 3:
        raise ValueError('Each posting slot needs its own distinct video')
    # Earlier planners queued text announcements for grouped papers with no
    # per-story movies. Supersede those unsent drafts, preserving posted history.
    desk.execute("UPDATE social_posts SET status='skipped',error='Replaced by three issue-level videos.' WHERE issue=? AND kind IN ('issue','story') AND status IN ('planned','failed')", (issue['issue'],))
    new = 0
    for platform in store.PLATFORMS:
        if cfg[f'enabled_{platform}'] != '1':continue
        cap = min(3, int(cfg[f'max_{platform}']))
        for index, video in enumerate(issue['videos'][:cap]):
            url = sources[index]
            if platform == "instagram":
                text = instagram_caption(issue, video)
            else:
                headline=f"Here's what happened in the last 24 hours: {video['title']}. {len(video['chapters'])} stories."
                text=clip(headline,LIMITS[platform]-LINK_LEN-50)+'\n\n'+tail(platform,{})
            media=dict(video=url,reel=url,poster=urljoin(site.rstrip('/')+'/',video.get('poster') or ''),
                       title=video['title'],duration_s=video['duration_s'],portrait=True,chapters=video['chapters'])
            target=f"{site.rstrip('/')}/#brief-{issue['issue']}-{index+1}"
            when=live_at+timedelta(minutes=slots[index])
            if store.add_post(desk,now,site,issue['issue'],platform,'roundup',video['video'],text,target,media,
                              dict(style='roundup',has_video='1',position=str(index+1),delivery_mode='manual' if platform=='snapchat' else 'scheduled'),when):new+=1
    return new
