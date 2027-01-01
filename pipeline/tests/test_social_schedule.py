"""Server clock and restart checks. No publisher ever leaves the test process."""
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace

import pytest

from pipeline import desk as dk, server, social_pages
from pipeline.social import accounts, brand, compose, learn, platforms, run, schedule, session, status, store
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


def _grant(desk, name, token="fixture"):
    key = brand.IDS[name]
    facebook = name == "facebook"
    settings = {"choice": key, "choices": [{"id": key, "name": "Bought Media", "token": token}]} if facebook else {}
    accounts.save(desk, NOW, name, name="Bought Media" if facebook else "@boughtmediahq",
                  external_id=key, access_token="parent" if facebook else token, settings=settings)


@pytest.mark.parametrize("name", ["facebook", "threads"])
def test_meta_checkpoint_holds_only_unattempted_slots_then_resumes_once(desk, name):
    day = release(desk)["issue"]
    run.plan_live(desk, NOW, SITE, dk.public_dir())
    _grant(desk, name)
    first = NOW + timedelta(minutes=15, microseconds=123)
    reads, uploads, other = [], [], []
    denied = True

    def api(method, url, **kw):
        assert "fixture" not in url
        if "/me?" in url:
            assert method == "GET" and kw["headers"]["Authorization"] == "Bearer fixture"
            reads.append(url)
            if denied:
                return 400, {"error": {"code": 190, "message": "do not print provider details"}}, {}
            return 200, {"id": brand.IDS[name], "username": "BoughtMediaHQ"}, {}
        assert not denied
        if method == "POST":
            if url.endswith("/threads_publish"):
                return 200, {"id": "456"}, {}
            uploads.append(url)
            return 200, {"id": "123"}, {}
        if "permalink" in url and name == "threads":
            return 200, {"permalink": "https://www.threads.com/@boughtmediahq/post/456"}, {}
        if name == "facebook":
            return 200, {"id": "123", "from": {"id": brand.IDS[name]}, "published": True,
                         "status": {"video_status": "ready"}, "privacy": {"value": "EVERYONE"}}, {}
        return 200, {"status": "FINISHED"}, {}

    def tick(at):
        nets = {name: platforms.all_platforms(api, desk, at, sleep=lambda _: None)[name],
                "discord": Channel("discord", other)}
        assert run.post_due(desk, at, nets)["failed"] == 0
        return status.row(desk, name, at, SITE, nets)

    def timeline():
        return [r["status"] for r in store.posts(desk) if r["platform"] == name]

    blocked = tick(first)
    assert blocked["state"] == "blocked" and blocked["can_check"] and blocked["meta_hold"]
    summary = status.delivery_summary(store.posts(desk), [blocked], store.settings(desk), day)
    assert (name, 0, blocked["detail"]) in summary["remaining"]
    html = social_pages.page([], [blocked], store.settings(desk), learn.analyse(desk, first), {})
    assert "/admin/social/check" not in html and "do not print" not in html and "fixture" not in html      # no Connections on the page; the check itself is below
    assert timeline() == ["planned"] * 3 and len(other) == 1 and not uploads
    denied = False
    tick(first + timedelta(minutes=14))
    assert len(reads) == 1 and not uploads
    assert tick(first + timedelta(minutes=15))["state"] == "connected"
    tick(first + timedelta(minutes=16))
    tick(first + timedelta(minutes=17))
    assert len(uploads) == len(other) == timeline().count("posted") == 1
    assert timeline().count("planned") == 2


@pytest.mark.parametrize("name", ["facebook", "threads"])
def test_meta_read_throttle_and_desk_recheck_before_any_videos(desk, name, monkeypatch):
    _grant(desk, name)
    calls = []
    def get(method, url, **kwargs):
        assert method == "GET" and "/me?" in url
        calls.append(url)
        if len(calls) == 1:
            return 400, {"error": {"code": 200, "message": "sensitive details"}}, {}
        return 200, {"id": brand.IDS[name], "username": "boughtmediahq"}, {}

    nets = platforms.all_platforms(get, desk, NOW)
    run.post_due(desk, NOW, nets)
    run.post_due(desk, NOW + timedelta(minutes=58), nets)
    assert len(calls) == 1
    assert "sensitive" not in str(accounts.get(desk, name))
    assert status.row(desk, name, NOW, SITE, nets)["state"] == "blocked"
    monkeypatch.setattr(platforms, "all_platforms", lambda **kwargs: nets)
    server._social_post_impl(SimpleNamespace(_redirect=str), "/admin/social/check", {"platform": name},
                             desk, NOW + timedelta(minutes=59))
    assert len(calls) == 2 and status.row(desk, name, NOW, SITE, nets)["state"] == "connected"
    run.post_due(desk, NOW + timedelta(minutes=61), nets)
    assert len(calls) == 2
    run.post_due(desk, NOW + timedelta(minutes=119), nets)
    assert len(calls) == 3 and not store.posts(desk)


@pytest.mark.parametrize("name", ["facebook", "threads"])
def test_meta_hold_does_not_replace_concurrent_new_grant(desk, name):
    _grant(desk, name)
    def reconnect(method, url, **kwargs):
        _grant(desk, name, token="restored")
        return 400, {}, {}
    net = platforms.all_platforms(reconnect, desk, NOW)[name]
    assert not session.meta_ready(net, NOW)
    changed = accounts.get(desk, name)
    assert "meta_access" not in changed["settings"] and accounts.selected(changed)["token"] == "restored"


def test_meta_hold_preserves_pending_receipt_and_failed_upload_after_restart(desk, tmp_path):
    release(desk)
    run.plan_live(desk, NOW, SITE, dk.public_dir())
    _grant(desk, "facebook")
    _grant(desk, "threads")
    at = NOW + timedelta(minutes=15)
    desk.execute("""UPDATE social_posts SET status='submitted', external_id='123',
                 features=json_set(features, '$.provider', 'facebook', '$.checks', 2)
                 WHERE platform='facebook' AND scheduled_at=?""", (store.stamp(at),))
    desk.execute("""UPDATE social_posts SET status='failed',error='Check before retrying'
                 WHERE platform='threads' AND scheduled_at=?""", (store.stamp(at),))
    def held(method, url, **kw):
        assert method == "GET" and "/me?" in url
        return 400, {"error": {"message": "access blocked"}}, {}
    def ready(method, url, **kw):
        assert method == "GET"
        if "/me?" in url:
            name = "threads" if "graph.threads." in url else "facebook"
            return 200, {"id": brand.IDS[name], "username": "boughtmediahq"}, {}
        assert "/123?" in url
        return 200, {"id": "123", "from": {"id": brand.IDS["facebook"]}, "published": True,
                     "status": {"video_status": "ready"}, "privacy": {"value": "EVERYONE"}}, {}
    def tick(db, when, read):
        variants = platforms.all_platforms(read, db, when)
        return run.post_due(db, when, {k: variants[k] for k in ("facebook", "threads")})
    assert tick(desk, at, held)["posted"] == 0
    with dk.connect(tmp_path / "desk.db") as again:
        assert tick(again, at + timedelta(minutes=1), held)["posted"] == 0
        receipt = again.execute("SELECT status, features FROM social_posts WHERE external_id='123'").fetchone()
        assert receipt["status"] == "submitted" and json.loads(receipt["features"])["checks"] == 2
        assert tick(again, at + timedelta(hours=1), ready)["posted"] == 1
        assert again.execute("SELECT count(*) FROM social_posts WHERE status='failed' AND platform='threads'").fetchone()[0] == 1
        assert tick(again, at + timedelta(hours=2), ready)["posted"] == 0


def test_meta_access_restored_after_window_skips_old_video(desk):
    release(desk)
    run.plan_live(desk, NOW, SITE, dk.public_dir())
    _grant(desk, "threads")
    names = []
    def gate(method, url, **kwargs):
        assert method == "GET" and "/me?" in url
        return (200, {"id": brand.IDS["threads"], "username": "boughtmediahq"}, {}) if names else (400, {}, {})
    at = NOW + timedelta(minutes=15)
    net = platforms.Threads(gate, desk, at)
    run.post_due(desk, at, {"threads": net})
    later = at + timedelta(hours=13)
    names.append("restored")
    net = platforms.Threads(gate, desk, later)
    def send(item):
        names.append(item["id"])
        return {"id": "100"}
    net.post = send
    run.post_due(desk, later, {"threads": net})
    latest = sorted((p["scheduled_at"],p["status"]) for p in store.posts(desk) if p["platform"] == "threads")
    assert [s for _,s in latest] == ["skipped", "posted", "planned"]
    assert len(names) == 2


@pytest.mark.parametrize("wrong", [{"id": "stranger", "username": "boughtmediahq"},
                                   {"id": brand.IDS["threads"], "username": "notbought"}, None])
def test_threads_checks_exact_live_identity_before_sending(desk, wrong):
    release(desk)
    run.plan_live(desk, NOW, SITE, dk.public_dir())
    _grant(desk, "threads")
    def stranger(method, url, **kwargs):
        assert method == "GET" and "/me?" in url
        return 200, wrong, {}
    at = NOW + timedelta(minutes=15)
    net = platforms.Threads(stranger, desk, at)
    post = next(p for p in store.posts(desk) if p["platform"] == "threads")
    assert run.post_one(desk, post, at, {"threads": net}) == "waiting"
    assert all(p["status"] == "planned" for p in store.posts(desk))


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


def test_admin_shows_utc_and_adjusts_for_chatham_dst(desk):
    for at, expected in ((NOW, ("19:25", "03:25", "11:25")), (NOW + timedelta(days=161), ("20:25", "04:25", "12:25"))):
        release_at = schedule.next_release(desk, at)
        html = social_pages._schedule(store.settings(desk), release_at)
        assert all(f'name="video_{n}" value="{v}"' in html for n, v in enumerate(expected, 1))
        assert 'type="checkbox"' not in html and "UTC" in html and "IST" not in html


def test_timer_form_never_changes_existing_queue_channel_or_spend_flags(desk):
    release(desk)
    run.plan_live(desk, NOW, SITE, dk.public_dir())
    store.save_settings(desk, {"enabled_tiktok": "0"})
    original = store.settings(desk)
    times = [p["scheduled_at"] for p in store.posts(desk)]
    def save(**overrides):
        form = dict(release_at="19:10", video_1="22:10", video_2="04:25", video_3="18:33")
        return server._social_post_impl(SimpleNamespace(_redirect=str), "/admin/social/settings",
                                        {**form, **overrides}, desk, NOW)
    assert "saved" in save()
    expected = {**original, "slots": "180,555,1403"}
    assert store.settings(desk) == expected
    assert run.plan_live(desk, NOW + timedelta(hours=2), SITE, dk.public_dir()) == 0
    assert times == [p["scheduled_at"] for p in store.posts(desk)]
    for change in ({"video_2": "22:10"}, {"video_2": "24:00"}, {"video_3": ""}, {"release_at": "20:10"}):
        with pytest.raises(ValueError):
            save(**change)
    assert store.settings(desk) == expected
