"""Server clock and restart checks. No publisher ever leaves the test process."""
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace

import pytest

from pipeline import desk as dk, server, social_pages
from pipeline.social import accounts, brand, compose, platforms, run, schedule, status, store
from pipeline.tests.test_social_roundups import paper

NOW = datetime(2026, 12, 30, 19, 10, 7, tzinfo=timezone.utc)
SITE = "https://bought.media"
ONLINE = set(status.DAILY_CHANNELS) - {"reddit", "tiktok"}


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_PUBLIC", str(tmp_path / "public"))
    monkeypatch.setenv("BOUGHT_OUT", str(tmp_path / "out"))
    d = dk.connect(tmp_path / "desk.db")
    dk.save_settings(d, {"publish_time": "08:55", "publish_zone": "NZ-CHAT", "site_url": SITE})
    store.save_settings(d, {"auto_post": "1"})
    yield d
    d.close()


class Channel:
    manual = False

    def __init__(self, name, calls):
        self.name, self.calls = name, calls

    def configured(self):
        return self.name in ONLINE

    def post(self, item):
        assert item["kind"] == "roundup"
        source = item["media"]["video"]
        assert source.endswith("-1080p.mp4")
        self.calls.append((self.name, source, item["id"]))
        return {"id": str(item["id"])}


def release(d, at=NOW):
    issue = paper()
    path = dk.public_dir() / "issues" / issue["issue"]
    path.mkdir(parents=True, exist_ok=True)
    (path / "issue.json").write_text(json.dumps(issue))
    d.execute("INSERT INTO issues(date,state,live_at) VALUES (?, 'live', ?)", (issue["issue"], store.stamp(at)))
    return issue


def test_three_slots_nine_destinations_repeat_and_restart(desk, tmp_path):
    day = release(desk)["issue"]
    assert run.plan_live(desk, NOW, SITE, dk.public_dir()) == 36
    calls = []
    for pos, minute in enumerate((15, 495, 975), 1):
        due = NOW + timedelta(minutes=minute)
        with dk.connect(tmp_path / "desk.db") as other:
            assert run.plan_live(other, due, SITE, dk.public_dir()) == 0
            nets = {n: Channel(n, calls) for n in status.DAILY_CHANNELS}
            assert run.post_due(other, due - timedelta(seconds=1), nets)["posted"] == 0
            for delta in (0, 1, 2, 3):
                run.post_due(other, due + timedelta(minutes=delta), nets)
            assert len(calls) == 9 * pos
            batch = calls[-9:]
            assert {c[0] for c in batch} == ONLINE and len({c[1] for c in batch}) == 1
            assert all(c[1].endswith(f"shot-{pos-1}-1080p.mp4") for c in batch)
        other.close()
    assert len(set((n, src) for n, src, _ in calls)) == len({i for _, _, i in calls}) == 27
    assert sum(r["status"] == "posted" for r in store.posts(desk, day)) == 27


def test_recovery_keeps_overdue_films_apart_without_retiming_or_reposting(desk, tmp_path):
    release(desk)
    late = NOW + timedelta(hours=9)
    run.plan_live(desk, late, SITE, dk.public_dir())
    calls = []
    nets = {n: Channel(n, calls) for n in ("facebook", "discord")}
    before = {r["id"]: r["scheduled_at"] for r in store.posts(desk)}
    assert run.post_due(desk, late, nets, limit=40)["posted"] == 2
    fresh = dk.connect(tmp_path / "desk.db")
    assert not run.post_due(fresh, late + timedelta(minutes=59), nets)["posted"]
    assert run.post_due(fresh, late + timedelta(hours=1), nets)["posted"] == 2
    assert run.post_due(fresh, NOW + timedelta(minutes=975), nets)["posted"] == 2
    assert len(calls) == 6 and before == {r["id"]: r["scheduled_at"] for r in store.posts(fresh)}
    fresh.close()


def test_pending_receipt_also_enforces_spacing(desk):
    release(desk)
    run.plan_live(desk, NOW, SITE, dk.public_dir())
    late = NOW + timedelta(hours=9)
    net = Channel("youtube", [])
    net.post = lambda item: {"id": str(item["id"]), "pending": True}
    run.post_due(desk, late, {"youtube": net})
    run.post_due(desk, late + timedelta(minutes=1), {"youtube": net})
    assert sorted(r["status"] for r in store.posts(desk) if r["platform"] == "youtube") == ["planned", "planned", "submitted"]


def test_instagram_without_a_grant_stays_queued_while_other_channels_go_out(desk):
    release(desk)
    run.plan_live(desk, NOW, SITE, dk.public_dir())
    key = brand.IDS["instagram"]
    accounts.save(desk, NOW, "instagram", external_id=key, name="@boughtmediahq", access_token="fixture",
                  settings={"choice": key, "choices": [{"id": key}], "unified_login": True})
    at = NOW + timedelta(minutes=15)
    def denied(method, url, **kwargs):
        assert method == "GET" and "/content_publishing_limit" in url
        return 400, {"error": {"code": 190}}, {}
    nets = {"instagram": platforms.Instagram(denied, desk, at), "discord": Channel("discord", [])}
    assert run.post_due(desk, at, nets) == {"posted": 1, "failed": 0, "skipped": 0}
    assert all(p["status"] == "planned" for p in store.posts(desk) if p["platform"] == "instagram")
    assert accounts.get(desk, "instagram")["status"] == "reconnect"
    nets["instagram"] = Channel("instagram", [])
    assert run.post_due(desk, at + timedelta(minutes=2), nets)["posted"] == 1
    assert run.post_due(desk, at + timedelta(minutes=3), nets)["posted"] == 0


def test_publication_clock_and_private_and_old_issues(desk):
    issue = release(desk, NOW + timedelta(minutes=5))
    assert run.plan_live(desk, NOW, SITE, dk.public_dir()) == 0
    path = dk.public_dir() / "issues" / issue["issue"] / "issue.json"
    later = NOW + timedelta(hours=1)
    for patch in ({"issue": "2026-12-27"}, {"review_only": True}, {"private_review": True}):
        path.write_text(json.dumps({**issue, **patch}))
        assert run.plan_live(desk, later, SITE, dk.public_dir()) == 0
    path.write_text(json.dumps(issue))
    assert run.plan_live(desk, later, SITE, dk.public_dir()) == 36
    desk.execute("INSERT INTO issues(date,state,live_at) VALUES ('2026-12-27', 'live', ?)", (store.stamp(later),))
    calls = []
    run.post_due(desk, later, {"facebook": Channel("facebook", calls)})
    assert not calls


def test_reject_duplicate_or_offsite_late_assets_before_first_insert(desk):
    p = paper()
    for source in (p["videos"][0]["playback"] + "?new", "https://other.invalid/video.mp4",
                   "/issues/2026-12-25/yesterday.mp4", "/issues/2026-12-26/cover.jpg"):
        p["videos"][2]["playback"] = source
        with pytest.raises(ValueError):
            compose.plan(desk, p, SITE, NOW, NOW)
        assert not store.posts(desk)
    with pytest.raises(ValueError):
        compose.plan(desk, {"issue": "2027-01-01", "stories": p["stories"]}, SITE, NOW, NOW)


def test_rebuilt_assets_cannot_create_a_fourth_send(desk):
    item = release(desk)
    assert run.plan_live(desk, NOW, SITE, dk.public_dir()) == 36
    before = [(p["id"], p["story"], p["scheduled_at"]) for p in store.posts(desk)]
    desk.execute("UPDATE social_posts SET status='posted' WHERE platform='discord'")
    for film in item["videos"]:
        film["video"] = film["video"].replace(".mp4", "-rebuilt.mp4")
        film["playback"] = film["playback"].replace(".mp4", "-rebuilt.mp4")
    assert compose.plan(desk, item, SITE, NOW, NOW + timedelta(hours=1)) == 0
    assert [(p["id"], p["story"], p["scheduled_at"]) for p in store.posts(desk)] == before


@pytest.mark.parametrize("value", ["", "1,2", "15,15,30", "60,50,70", "-3,8,15", "a,2,3", "5,,130", "1,2,1440", "1,2,3,4"])
def test_bad_slots_keep_settings_intact(desk, value):
    before = store.settings(desk)
    with pytest.raises(ValueError):
        store.save_settings(desk, {"auto_post": "0", "slots": value})
    assert store.settings(desk) == before


def test_admin_shows_ist_and_adjusts_for_chatham_dst(desk):
    for at, expected in ((NOW, ("00:55", "08:55", "16:55")), (NOW + timedelta(days=161), ("01:55", "09:55", "17:55"))):
        release_at = schedule.next_release(desk, at)
        html = social_pages._schedule(store.settings(desk), release_at)
        assert all(f'name="video_{n}" value="{v}"' in html for n, v in enumerate(expected, 1))
        assert 'type="checkbox"' not in html and "IST" in html


def test_timer_form_never_changes_existing_queue_channel_or_spend_flags(desk):
    release(desk)
    run.plan_live(desk, NOW, SITE, dk.public_dir())
    store.save_settings(desk, {"enabled_tiktok": "0"})
    original = store.settings(desk)
    times = [p["scheduled_at"] for p in store.posts(desk)]
    def save(**overrides):
        form = dict(release_ist="00:40", video_1="03:40", video_2="09:55", video_3="00:03")
        return server._social_post_impl(SimpleNamespace(_redirect=str), "/admin/social/settings",
                                        {**form, **overrides}, desk, NOW)
    assert "saved" in save()
    expected = {**original, "slots": "180,555,1403"}
    assert store.settings(desk) == expected
    assert run.plan_live(desk, NOW + timedelta(hours=2), SITE, dk.public_dir()) == 0
    assert times == [p["scheduled_at"] for p in store.posts(desk)]
    for change in ({"video_2": "03:40"}, {"video_2": "24:00"}, {"video_3": ""}, {"release_ist": "01:40"}):
        with pytest.raises(ValueError):
            save(**change)
    assert store.settings(desk) == expected
