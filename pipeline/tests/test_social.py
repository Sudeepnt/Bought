import json
import random
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from pipeline import desk as dk
from pipeline.social import compose, learn, platforms as pf, run, store

NOW = datetime(2026, 12, 5, 6, 30, tzinfo=timezone.utc)
SITE = "https://bought.media"


def stories(n=8):
    return [{"uid": f"u{i}", "cat": ["AI", "Business", "Technology"][i % 3], "kick": "KICK", "t": f"Story {i} gets {i + 2} new rules" if i % 2 else f"Story {i} headline here",
             "dek": "A short explanation of why this matters to readers today.", "len": "81.7", "video": f"https://r2.test/u{i}.mp4", "poster": f"https://r2.test/u{i}.jpg", "reel": ""} for i in range(n)]


@pytest.fixture
def desk():
    d = sqlite3.connect(":memory:")
    d.row_factory = sqlite3.Row
    store.migrate(d)
    d.executescript("CREATE TABLE issues (date TEXT PRIMARY KEY, state TEXT, live_at TEXT);")
    return d


class Fake:
    """A network that records what it was asked to post."""
    def __init__(self, name, ok=True, key=True, m=None):
        self.name, self.ok, self.key, self.m, self.sent = name, ok, key, m, []

    def configured(self):
        return self.key

    def post(self, post):
        if not self.ok:
            raise pf.PostError("nope")
        self.sent.append(post)
        return {"id": f"id{len(self.sent)}", "url": f"https://{self.name}.test/{len(self.sent)}"}

    def metrics(self, eid):
        return self.m(eid) if callable(self.m) else self.m


def test_text_fits_every_network_and_keeps_the_link_slot():
    s = stories(1)[0]
    s["t"] = "A very long headline " * 30
    s["dek"] = "and a very long dek " * 40
    for plat, limit in compose.LIMITS.items():
        for style in compose.STYLES:
            t = compose.build_text(style, plat, s, "story")
            assert t.endswith("{link}") and len(t.replace("{link}", "x" * 28)) <= limit


def test_plan_makes_one_issue_post_and_video_stories_and_is_repeatable(desk):
    issue = {"issue": "2026-12-05", "stories": stories(8) + [{"uid": "nov", "t": "No video", "cat": "AI"}]}
    n = compose.plan(desk, issue, SITE, NOW, NOW, rng=random.Random(1))
    assert n == 5 + 5 + 3 + 2 + 1
    again = compose.plan(desk, issue, SITE, NOW, NOW, rng=random.Random(2))
    assert again == 0
    x = [p for p in store.posts(desk) if p["platform"] == "x"]
    assert len(x) == 2 and {p["kind"] for p in x} == {"issue", "story"}
    assert all(p["link"].startswith(SITE + "/go/") for p in x)
    assert not any(p["story"] == "nov" for p in store.posts(desk))
    story = [p for p in x if p["kind"] == "story"][0]
    assert story["target"] == f"{SITE}/s/{story['story']}/"
    assert json.loads(story["features"])["platform"] == "x"


def test_nothing_is_sent_until_posting_is_switched_on(desk):
    compose.plan(desk, {"issue": "2026-12-05", "stories": stories()}, SITE, NOW, NOW, rng=random.Random(1))
    nets = {p: Fake(p) for p in store.PLATFORMS}
    assert run.post_due(desk, NOW + timedelta(hours=1), nets)["posted"] == 0
    store.save_settings(desk, {"auto_post": "1"})
    out = run.post_due(desk, NOW + timedelta(hours=1), nets)
    assert out["posted"] == run.PER_TICK
    sent = [m for n in nets.values() for m in n.sent]
    assert all("{link}" in m["text"] and m["link"].startswith(SITE) for m in sent)


def test_a_network_without_keys_waits_and_a_failure_is_recorded_then_retried(desk):
    compose.plan(desk, {"issue": "2026-12-05", "stories": stories()}, SITE, NOW, NOW, rng=random.Random(1))
    store.save_settings(desk, {"auto_post": "1"})
    nets = {p: Fake(p, key=False) for p in store.PLATFORMS}
    assert run.post_due(desk, NOW + timedelta(hours=1), nets) == {"posted": 0, "failed": 0, "skipped": 0}
    assert all(p["status"] == "planned" for p in store.posts(desk))
    nets["bluesky"] = Fake("bluesky", ok=False)
    run.post_due(desk, NOW + timedelta(hours=1), nets)
    failed = desk.execute("SELECT * FROM social_posts WHERE status='failed'").fetchall()
    assert failed and "nope" in failed[0]["error"]
    nets["bluesky"] = Fake("bluesky")
    assert run.post_one(desk, failed[0], NOW + timedelta(hours=1), nets) == "posted"


def test_a_post_that_missed_its_slot_by_half_a_day_is_dropped(desk):
    compose.plan(desk, {"issue": "2026-12-05", "stories": stories()}, SITE, NOW, NOW, rng=random.Random(1))
    store.save_settings(desk, {"auto_post": "1"})
    out = run.post_due(desk, NOW + timedelta(days=2), {p: Fake(p) for p in store.PLATFORMS})
    assert out["skipped"] > 0 and out["posted"] == 0


def test_numbers_are_read_on_schedule_and_the_learner_prefers_what_worked(desk):
    compose.plan(desk, {"issue": "2026-12-05", "stories": stories(8)}, SITE, NOW, NOW, rng=random.Random(3))
    store.save_settings(desk, {"auto_post": "1", "max_bluesky": "5"})
    bsky = Fake("bluesky")
    for i in range(6):
        run.post_due(desk, NOW + timedelta(hours=12, minutes=i), {"bluesky": bsky})
    posted = desk.execute("SELECT * FROM social_posts WHERE status='posted'").fetchall()
    assert len(posted) == 5
    assert run.refresh_metrics(desk, NOW + timedelta(hours=12, minutes=30), {"bluesky": Fake("bluesky", m={"views": None, "likes": 1, "shares": 0, "replies": 0})}) == 0   # too early
    cat = {p["external_id"]: json.loads(p["features"])["category"] for p in posted}
    run.refresh_metrics(desk, NOW + timedelta(hours=14), {"bluesky": Fake("bluesky", m=lambda eid: {"views": None, "likes": 40 if cat[eid] == "AI" else 1, "shares": 0, "replies": 0})})
    a = learn.analyse(desk, NOW + timedelta(hours=15))
    assert a["posts_scored"] == 5
    lifts = a["lifts"]["category"]
    assert "AI" in lifts and len(lifts) > 1
    assert lifts["AI"]["lift"] > max(v["lift"] for k, v in lifts.items() if k != "AI")
    assert "posts with numbers" in learn.words(a)


def test_learner_orders_stories_by_what_worked():
    lifts = {"category": {"AI": {"n": 9, "lift": 2.0}, "Business": {"n": 9, "lift": 0.5}}}
    ss = [{"uid": "b", "cat": "Business", "t": "b", "video": "v"}, {"uid": "a", "cat": "AI", "t": "a", "video": "v"}]
    assert compose.order_stories(ss, lifts, random.Random(1), 0.0)[0]["uid"] == "a"
    assert compose.pick_style({"style": {"kicker": {"n": 9, "lift": 3.0}}}, "x", random.Random(1), 0.0) == "kicker"


def test_short_link_counts_people_and_robots_apart_and_rejects_unknown_tokens(desk):
    compose.plan(desk, {"issue": "2026-12-05", "stories": stories(2)}, SITE, NOW, NOW, rng=random.Random(1))
    p = store.posts(desk)[0]
    assert store.count_click(desk, p["token"], True, NOW) == p["target"]
    store.count_click(desk, p["token"], False, NOW)
    store.count_click(desk, p["token"], True, NOW)
    assert store.clicks(desk, p["id"]) == (2, 1)
    assert store.count_click(desk, "nope", True, NOW) is None


def test_adapters_send_the_documented_requests():
    calls = []

    def req(method, url, headers=None, body=None, raw=None, timeout=0):
        calls.append((method, url, headers or {}, body))
        if "createSession" in url:
            return 200, {"accessJwt": "j", "did": "did:plc:1", "handle": "b.bsky.social"}, {}
        if "createRecord" in url:
            return 200, {"uri": "at://did:plc:1/app.bsky.feed.post/abc"}, {}
        if "api.x.com/2/tweets?" in url:
            return 200, {"data": [{"public_metrics": {"impression_count": 900, "like_count": 4, "retweet_count": 1, "quote_count": 1, "reply_count": 2}}]}, {}
        if "api.x.com" in url:
            return 201, {"data": {"id": "77"}}, {}
        if "linkedin.com/rest/posts" in url:
            return 201, {}, {"x-restli-id": "urn:li:share:9"}
        return 200, {"ok": True, "result": {"message_id": 5}}, {}
    post = {"text": "Hello\n\n{link}", "link": "https://bought.media/go/abc", "media": {"title": "T", "video": "https://r2.test/v.mp4"}, "now": "2026-12-05T06:30:00.000Z"}
    import os
    env = {"CONNECT_BLUESKY_HANDLE": "b.bsky.social", "CONNECT_BLUESKY_APP_PASSWORD": "pw", "BOUGHT_X_ACCESS_TOKEN": "t", "BOUGHT_LINKEDIN_ACCESS_TOKEN": "t",
           "BOUGHT_LINKEDIN_AUTHOR": "urn:li:person:abc", "CONNECT_TELEGRAM_BOT_TOKEN": "123:abc", "CONNECT_TELEGRAM_CHANNEL": "@bought"}
    old = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        b = pf.Bluesky(req)
        r = b.post(post)
        assert r["url"] == "https://bsky.app/profile/b.bsky.social/post/abc"
        rec = [c for c in calls if "createRecord" in c[1]][0][3]["record"]
        f = rec["facets"][0]
        assert rec["text"].encode()[f["index"]["byteStart"]:f["index"]["byteEnd"]] == b"https://bought.media/go/abc"
        x = pf.X(req)
        assert x.post(post)["id"] == "77" and x.metrics("77") == {"views": 900, "likes": 4, "shares": 2, "replies": 2}
        assert pf.LinkedIn(req).post(post)["id"] == "urn:li:share:9"
        t = pf.Telegram(req).post(post)
        assert t["url"] == "https://t.me/bought/5" and any("sendVideo" in c[1] for c in calls)
        assert pf.Discord(req).configured() is False
    finally:
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def test_plan_live_plans_only_recently_live_issues_with_a_site(desk, tmp_path):
    (tmp_path / "issues" / "2026-12-05").mkdir(parents=True)
    (tmp_path / "issues" / "2026-12-05" / "issue.json").write_text(json.dumps({"issue": "2026-12-05", "stories": stories(3)}))
    desk.execute("INSERT INTO issues VALUES ('2026-12-05','live',?)", (store.stamp(NOW),))
    assert run.plan_live(desk, NOW + timedelta(hours=1), "", tmp_path) == 0
    assert run.plan_live(desk, NOW + timedelta(hours=1), SITE, tmp_path) > 0
    assert run.plan_live(desk, NOW + timedelta(hours=2), SITE, tmp_path) == 0
