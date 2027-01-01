"""Offline regression checks for Bought-only publishing and native video receipts."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from pipeline.social import accounts, brand, oauth, platforms as pf, run, session, status, store


NOW = datetime(2026, 12, 30, 10, 0, tzinfo=timezone.utc)
SITE = "https://bought.media"
DAY = "2026-12-30"


@pytest.fixture
def desk(monkeypatch):
    for p in status.DAILY_CHANNELS:
        monkeypatch.delenv("CONNECT_BUFFER_" + p.upper() + "_CHANNEL_ID", raising=False)
    monkeypatch.delenv("BOUGHT_X_LONG_VIDEO", raising=False)
    monkeypatch.delenv("BOUGHT_PINTEREST_STANDARD_ACCESS", raising=False)
    d = sqlite3.connect(":memory:")
    d.row_factory = sqlite3.Row
    store.migrate(d)
    d.execute("CREATE TABLE issues (date TEXT PRIMARY KEY, state TEXT, live_at TEXT)")
    d.execute("INSERT INTO issues VALUES (?, 'live', ?)", (DAY, store.stamp(NOW - timedelta(hours=1))))
    return d


def post(d, network, number=1, *, duration=142, day=DAY):
    url = f"{SITE}/issues/{day}/shot-{number}.mp4"
    store.add_post(d, NOW, SITE, day, network, "roundup", str(number), f"Film {number} {{link}}", SITE,
                   {"title": f"Film {number}", "video": url, "portrait": True, "duration_s": duration},
                   {"has_video": "1", "delivery_mode": "scheduled"}, NOW)
    return d.execute("SELECT * FROM social_posts WHERE issue=? AND platform=? AND story=?", (day, network, str(number))).fetchone()


def never(*args, **kwargs):
    pytest.fail("Unverified account or duplicate reached the provider")


def test_linkedin_member_is_blocked_before_authorization_or_upload(desk, monkeypatch):
    monkeypatch.setenv("BOUGHT_LINKEDIN_AUTHOR", "urn:li:person:123")
    monkeypatch.setenv("BOUGHT_LINKEDIN_ACCESS_TOKEN", "fixture")
    assert not oauth.app_ready("linkedin")
    assert not pf.LinkedIn().configured()
    with pytest.raises(pf.PostError, match="Personal LinkedIn"):
        oauth.start(desk, NOW, "linkedin", SITE)
    with pytest.raises(pf.PostError, match="Personal LinkedIn"):
        oauth.connect(desk, NOW, "linkedin", SITE, "code", None, never)
    accounts.save(desk, NOW, "linkedin", name="Bought Media", external_id="urn:li:person:123", access_token="fixture")
    net = pf.LinkedIn(never, desk, NOW, fetch=never)
    assert run.post_one(desk, post(desk, "linkedin"), NOW, {"linkedin": net}) == "failed"


def test_wrong_brand_cannot_replace_existing_connection_or_leak_its_grants(desk, monkeypatch):
    page = brand.IDS["facebook"]
    accounts.save(desk, NOW, "facebook", name="Bought Media", external_id=page, access_token="original",
                  settings={"choice": page, "choices": [{"id": page, "name": "Bought Media", "token": "private-test-token"},
                            {"id": "another", "name": "An unrelated account"}]})
    monkeypatch.setattr(oauth, "exchange", lambda *args: {"access_token": "changed"})
    monkeypatch.setattr(oauth, "discover", lambda *args: [
        accounts.get(desk, "facebook"),
        {"platform": "instagram", "name": "@boughtmediahq", "external_id": "other", "settings": {}},
    ])
    with pytest.raises(pf.PostError, match="verified Bought Media"):
        oauth.connect(desk, NOW, "meta", SITE, "code", None, never)
    assert accounts.get(desk, "facebook")["access_token"] == "original"
    assert not accounts.get(desk, "instagram")
    row = status.row(desk, "facebook", NOW, SITE, pf.all_platforms(never, desk, NOW))
    assert "private-test-token" not in json.dumps(row) and "unrelated" not in json.dumps(row)
    accounts.set_settings(desk, "facebook", {"choice": "another"})
    nets = pf.all_platforms(never, desk, NOW)
    assert status.row(desk, "facebook", NOW, SITE, nets)["state"] == "blocked"
    assert run.post_one(desk, post(desk, "facebook"), NOW, nets) == "failed"


def save_page(desk, page_token="page-grant"):
    page = brand.IDS["facebook"]
    accounts.save(desk, NOW, "facebook", external_id=page, access_token="expired-user", expires_in=-60,
                  settings={"choice": page, "choices": [{"id": page, "name": "Bought Media", "token": page_token}]})


def test_facebook_reconciles_the_original_public_video_without_resending(desk):
    save_page(desk)
    item = post(desk, "facebook")
    calls = []
    page = brand.IDS["facebook"]
    video = {"id": "123", "from": {"id": page}, "status": {"video_status": "processing"},
             "privacy": {"value": "EVERYONE"}, "published": False, "permalink_url": "/reel/123/"}

    def provider(method, url, headers, **kwargs):
        assert "grant" not in url and "expired-user" not in str((url, headers, kwargs))
        calls.append(method)
        if method == "POST":
            assert url.endswith("/" + page + "/videos") and b"access_token=page-grant" in kwargs["raw"]
            return 200, {"id": "123"}, {}
        assert headers["Authorization"] == "Bearer page-grant"
        if url.endswith("/me?fields=id"):
            return 200, {"id": page}, {}
        assert "/123?fields=" in url
        return 200, video, {}

    nets = {"facebook": pf.Facebook(provider, desk, NOW)}

    def read():
        return desk.execute("SELECT * FROM social_posts WHERE id=?", (item["id"],)).fetchone()

    assert run.post_one(desk, item, NOW, nets) == "waiting"
    assert read()["status"] == "submitted" and read()["external_id"] == "123"
    assert status.delivery_summary([read()], [], store.settings(desk), DAY)["total"] == 0
    assert run.reconcile_submitted(desk, NOW, nets)["posted"] == 0
    assert run.post_one(desk, item, NOW, nets) == "waiting"
    assert read()["status"] == "submitted"
    video.update(status={"video_status": "ready"}, published=True)
    assert run.reconcile_submitted(desk, NOW + timedelta(minutes=2), nets)["posted"] == 1
    assert read()["url"] == "https://www.facebook.com/reel/123/" and read()["status"] == "posted"
    assert status.delivery_summary([read()], [], store.settings(desk), DAY)["total"] == 1
    assert run.reconcile_submitted(desk, NOW + timedelta(hours=1), nets)["posted"] == 0
    assert run.post_one(desk, item, NOW, nets) == "waiting"
    assert calls == ["GET", "POST", "GET", "GET"]


@pytest.mark.parametrize("change,expected", [
    ({"id": "777"}, "restricted"), ({"from": {"id": "another"}}, "restricted"),
    ({"from": {}}, "sending"), ({"published": False}, "sending"),
    ({"privacy": {"value": "SELF"}}, "restricted"), ({"privacy": {}}, "restricted"),
    ({"status": {"video_status": "uploading"}}, "sending"),
    ({"status": {"video_status": "upload_failed"}}, "error"),
    ({"status": {"video_status": "error"}}, "error"),
    ({"status": {"video_status": "expired"}}, "error"),
    ({"status": {"video_status": "ready", "publishing_phase": {"status": "error"}}}, "error"),
    ({"status": {"video_status": "ready", "publishing_phase": {"publish_status": "scheduled"}}}, "sending"),
    ({"status": {"video_status": "ready", "publishing_phase": {"publish_status": "draft"}}}, "restricted"),
    ({"permalink_url": "https://unrelated.example/video"}, "sent"),
])
def test_facebook_verifies_video_owner_processing_and_public_visibility(desk, change, expected):
    save_page(desk)
    video = {"id": "123", "from": {"id": brand.IDS["facebook"]}, "status": {"video_status": "ready"},
             "privacy": {"value": "EVERYONE"}, "published": True, **change}
    net = pf.Facebook(lambda *a, **kw: (200, video, {}), desk, NOW)
    result = net.poll("123")
    assert result["status"] == expected and "externalLink" not in result
    assert pf.Facebook(never, desk, NOW).poll("../me")["status"] == "restricted"


@pytest.mark.parametrize("bad", [[], {"from": "invalid"}, {"status": "invalid"}, {"privacy": True},
                                 {"id": "123", "status": {"publishing_phase": "invalid"}}])
def test_malformed_facebook_receipts_fail_safely(desk, bad):
    save_page(desk)
    net = pf.Facebook(lambda *a, **kw: (200, bad, {}), desk, NOW)
    with pytest.raises(pf.PostError, match="incomplete"):
        net.poll("123")


def test_discord_server_and_channel_and_bluesky_did_must_match(desk, monkeypatch):
    monkeypatch.setenv("CONNECT_DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/1/fixture")
    for g, c in [(brand.DISCORD_SERVER, "unrelated"), ("other", brand.DISCORD_NEWS)]:
        with pytest.raises(pf.PostError, match="verified Bought Media"):
            pf.Discord(lambda *a: (200, {"guild_id": g, "channel_id": c}, {})).check()
    n = pf.Bluesky(never)
    n.handle = "other.bsky.social"
    with pytest.raises(pf.PostError):
        n.require_brand()
    n.handle = brand.HANDLES["bluesky"]
    n._session = {"handle": n.handle, "did": "did:plc:other"}
    with pytest.raises(pf.PostError):
        n.require_brand()


def test_youtube_sign_in_uses_brand_hint_and_minimal_access(desk, monkeypatch):
    from urllib.parse import parse_qs, urlsplit
    monkeypatch.setenv("BOUGHT_GOOGLE_CLIENT_ID", "fixture")
    monkeypatch.setenv("BOUGHT_GOOGLE_CLIENT_SECRET", "fixture")
    q = parse_qs(urlsplit(oauth.start(desk, NOW, "youtube", SITE)).query)
    assert q["login_hint"] == ["bought.media.global@gmail.com"]
    assert q["access_type"] == ["offline"]
    assert q["redirect_uri"] == [SITE + "/oauth/youtube/callback"]
    assert set(q["scope"][0].split()) == {"https://www.googleapis.com/auth/youtube." + s for s in ("readonly", "upload")}
    assert "login_hint" not in oauth.authorize_url("pinterest", SITE, "test", None)


@pytest.mark.parametrize("granted,refresh,problem", [
    (("upload",), "new-refresh", "both YouTube"),
    (("readonly",), "new-refresh", "both YouTube"),
    (("upload", "readonly"), None, "offline access"),
    (("readonly", "upload"), "new-refresh", None),
])
def test_youtube_reconnect_preserves_existing_grant_unless_usable(desk, monkeypatch, granted, refresh, problem):
    channel = brand.IDS["youtube"]
    accounts.save(desk, NOW, "youtube", external_id=channel, access_token="previous", refresh_token="previous-refresh")
    tokens = {"access_token": "new", "refresh_token": refresh, "expires_in": 3600,
              "scope": " ".join("https://www.googleapis.com/auth/youtube." + s for s in granted)}
    monkeypatch.setattr(oauth, "exchange", lambda *args: tokens)
    def lookup(*args, **kwargs):
        return 200, {"items": [{"id": channel, "snippet": {"title": "Bought Media"}}]}, {}
    if problem:
        with pytest.raises(pf.PostError, match=problem):
            oauth.connect(desk, NOW, "youtube", SITE, "code", None, lookup)
    else:
        assert oauth.connect(desk, NOW, "youtube", SITE, "code", None, lookup) == ["youtube"]
    saved = accounts.get(desk, "youtube")
    assert saved["access_token"] == ("previous" if problem else "new")
    assert saved["refresh_token"] == ("previous-refresh" if problem else "new-refresh")


def test_wrong_google_channel_cannot_be_saved_polled_or_refreshed(desk):
    bad = {"id": "other-channel", "snippet": {"title": "Bought Media", "channelId": "other-channel"}}
    def wrong(*args, **kwargs):
        return 200, {"items": [bad]}, {}
    with pytest.raises(pf.PostError):
        oauth.discover("youtube", {"access_token": "fixture"}, wrong)
    accounts.save(desk, NOW, "youtube", name="Bought Media", external_id=bad["id"], access_token="fixture",
                  refresh_token="fixture", expires_in=60)
    assert session.sweep(desk, NOW, never) == []
    with pytest.raises(pf.PostError):
        session.fresh(desk, "youtube", NOW, never)
    assert run.post_one(desk, post(desk, "youtube"), NOW, pf.all_platforms(never, desk, NOW)) == "failed"


@pytest.mark.parametrize("phase,privacy,expected", [
    ("uploaded", "public", "sending"), ("processed", "private", "restricted"), ("processed", "unlisted", "restricted"),
    ("rejected", "public", "error"), ("failed", "public", "error"), ("processed", "public", "sent")])
def test_youtube_only_counts_public_processed_uploads_on_bought(desk, phase, privacy, expected):
    accounts.save(desk, NOW, "youtube", external_id=brand.IDS["youtube"], access_token="fixture")
    x = {"id": "film", "snippet": {"channelId": brand.IDS["youtube"]},
         "status": {"uploadStatus": phase, "privacyStatus": privacy}}
    net = pf.YouTube(lambda *a, **k: (200, {"items": [x]}, {}), desk, NOW)
    assert net.poll("film")["status"] == expected
    x["snippet"]["channelId"] = "not-bought"
    with pytest.raises(pf.PostError):
        net.poll("film")


def test_direct_x_cannot_spend_on_reads_or_posts_or_upload_long_video(desk):
    accounts.save(desk, NOW, "x", external_id=brand.IDS["x"], name="@BoughtMediaHQ", access_token="fixture")
    net = pf.X(never, desk, NOW, fetch=never)
    p = post(desk, "x")
    assert run.post_one(desk, p, NOW, {"x": net}) == "waiting"
    with pytest.raises(pf.PostError, match="paid X API is disabled"):
        pf.check_account(net)
    with pytest.raises(pf.PostError, match="140 seconds"):
        net.post({"media": json.loads(p["media"])})
    desk.execute("UPDATE social_posts SET status='posted',posted_at=?,external_id='old-id'", (store.stamp(NOW),))
    assert run.refresh_metrics(desk, NOW, {"x": net}, force=True) == 0
    assert store.settings(desk)["allow_paid_x"] == "0"


def test_trial_pinterest_cannot_send_and_reddit_or_tiktok_cannot_substitute(desk):
    b = brand.PINTEREST_BOARD
    accounts.save(desk, NOW, "pinterest", name="@boughtmediaglobal", external_id=brand.IDS["pinterest"],
                  settings={"choice": b, "choices": [{"id": b}]}, access_token="fixture")
    nets = pf.all_platforms(never, desk, NOW, fetch=never)
    assert run.post_one(desk, post(desk, "pinterest"), NOW, nets) == "waiting"
    assert status.row(desk, "pinterest", NOW, SITE, nets)["state"] == "blocked"
    with pytest.raises(pf.PostError, match="Standard access"):
        nets["pinterest"].post({"kind": "roundup"})
    for platform in ("reddit", "tiktok"):
        with pytest.raises(pf.PostError):
            nets[platform].post({"kind": "roundup", "media": {"video": SITE + "/film.mp4"}})


@pytest.mark.parametrize("bad", ["user", "board", "pin", "photo", "owner", "pending", ""])
def test_direct_pinterest_requires_live_owner_and_public_video_receipt(desk, monkeypatch, bad):
    monkeypatch.setenv("BOUGHT_PINTEREST_STANDARD_ACCESS", "1")
    board, owner = brand.PINTEREST_BOARD, brand.HANDLES["pinterest"]
    accounts.save(desk, NOW, "pinterest", name="@" + owner, external_id=owner, access_token="fixture",
                  settings={"choices": [{"id": board, "name": "Bought Daily"}], "choice": board})
    item = post(desk, "pinterest")
    content = {**json.loads(item["media"]), "poster": SITE + "/cover.jpg", "pinterest_media_id": "movie"}
    desk.execute("UPDATE social_posts SET media=? WHERE id=?", (json.dumps(content), item["id"]))
    item = store.posts(desk)[0]
    created = []
    def api(method, url, headers, body=None, **kwargs):
        assert headers == {"Authorization": "Bearer fixture"}
        if method == "POST":
            assert url.endswith("/pins") and body["board_id"] == board and body["media_source"]["media_id"] == "movie"
            created.append(body)
            return 201, {"id": "7345"}, {}
        assert method == "GET"
        if url.endswith("/user_account"):
            return 200, {"id": "5" if bad == "user" else brand.PINTEREST_ACCOUNT, "username": owner}, {}
        if url.endswith("/boards/" + board):
            return 200, {"id": board, "privacy": "SECRET" if bad == "board" else "PUBLIC", "owner": {"username": owner}}, {}
        if url.endswith("/media/movie"):
            return 200, {"status": "succeeded"}, {}
        assert url.endswith("/pins/7345")
        return 200, {"id": "7345", "board_id": "123" if bad == "pin" else board,
                     "is_owner": bad != "owner", "board_owner": {"username": owner},
                     "media": {} if bad == "pending" else {"media_type": "image" if bad == "photo" else "video"}}, {}
    nets = {"pinterest": pf.Pinterest(api, desk, NOW, fetch=never)}
    result = run.post_one(desk, item, NOW, nets)
    if bad in ("user", "board"):
        assert result == "failed" and not created
        return
    assert result == "waiting" and store.posts(desk)[0]["status"] == "submitted"
    assert run.post_one(desk, item, NOW, nets) == "waiting"
    run.reconcile_submitted(desk, NOW, nets)
    saved = store.posts(desk)[0]
    assert len(created) == 1 and saved["external_id"] == "7345"
    assert saved["status"] == ("submitted" if bad == "pending" else "restricted" if bad else "posted")
    if not bad:
        assert saved["url"] == "https://www.pinterest.com/pin/7345/"


def test_latest_edition_only_and_no_old_manual_replays(desk):
    accounts.save(desk, NOW, "youtube", external_id=brand.IDS["youtube"], access_token="fixture")
    nets = pf.all_platforms(never, desk, NOW, fetch=never)
    for d, t in [("2026-12-29", NOW), ("2026-12-31", NOW), (DAY, NOW + timedelta(hours=13))]:
        entry = post(desk, "youtube", day=d)
        assert run.post_one(desk, entry, t, nets) == "waiting"
        assert desk.execute("SELECT status FROM social_posts WHERE id=?", (entry["id"],)).fetchone()[0] == "skipped"


def test_summary_counts_only_distinct_receipts_for_the_current_edition(desk):
    for name in ("discord", "facebook", "youtube", "x", "instagram", "tiktok", "reddit", "snapchat"):
        for i in range(1, 4):
            p = post(desk, name, i)
            desk.execute("UPDATE social_posts SET status='posted',external_id=? WHERE id=?", ("same" if name == "x" else str(i), p["id"]))
    desk.execute("UPDATE social_posts SET status='submitted' WHERE platform='facebook' AND story='2'")
    desk.execute("UPDATE social_posts SET media='{}' WHERE platform='instagram' AND story='1'")
    report = status.delivery_summary(store.posts(desk), [], store.settings(desk))
    assert len(report["delivered"]) == 1 and report["delivered"][0][0] == "discord"
    assert len(report["remaining"]) == 10
    assert report["total"] == 8
    assert not status.delivery_summary(store.posts(desk), [], store.settings(desk), "2026-12-31")["total"]


class BufferFixture:
    """No real network. Keep the channel, upload and post receipts separate."""
    def __init__(self):
        self.uploads = []
        self.creates = []
        self.checks = []
        self.channel_override = {}
        self.scheduling = "automatic"
        self.board = {"serviceId": brand.PINTEREST_BOARD, "url": brand.PINTEREST_BOARD_URL + "/"}
        self.public_board = {"id": brand.PINTEREST_BOARD, "privacy": "PUBLIC",
                             "owner": {"username": brand.HANDLES["pinterest"]}}
        self.status = "sent"
        self.asset = {"id": "video-one", "type": "video"}
        self.url = "https://www.youtube.com/shorts/bought"
        self.existing = []
        self.listings = 0
        self.channels = []

    def __call__(self, method, url, headers=None, body=None, **kwargs):
        assert headers["Authorization"] == "Bearer fixture"
        if url == "https://api.pinterest.com/v5/boards/" + brand.PINTEREST_BOARD:
            assert method == "GET"
            return 200, self.public_board, {}
        if url.endswith("/uploads/url"):
            self.uploads.append(body["url"])
            return 200, {**self.asset, "status": "ready"}, {}
        assert method == "POST" and url == pf.Buffer.API
        data = body["variables"]["input"]
        query = body["query"]
        if "channels(input:" in query:
            assert data == {"organizationId": "org"}
            self.listings += 1
            if self.channels is None:
                return 503, {"message": "unavailable"}, {}
            result = {"channels": self.channels}
        elif "channel(input:" in query:
            network = data["id"].split("-")[-1]
            if network == "pinterest":
                assert pf.Buffer.BOARD_FIELDS in query
            if network == "tiktok":
                assert "externalLink" in query
            if network == "linkedin":
                assert pf.Buffer.COMPANY_FIELDS in query
            result = {"channel": {"id": data["id"], "service": "twitter" if network == "x" else network,
                                  "organizationId": "org", "name": "Bought Media", "serviceId": brand.IDS.get(network),
                                  "metadata": {"boards": [self.board]} if network == "pinterest" else None,
                                  **self.channel_override}}
        elif "posts(first:" in query:
            result = {"posts": {"edges": [{"node": item} for item in self.existing]}}
        elif "createPost" in query:
            self.creates.append(data)
            result = {"createPost": {"post": {"id": data["channelId"].replace("channel", "post"), "status": "scheduled"}}}
        elif "post(input:" in query:
            self.checks.append(data["id"])
            if data["id"] == "post-tiktok":
                assert "schedulingType" in query
            result = {"post": {"id": data["id"], "channelId": data["id"].replace("post", "channel"),
                               "status": self.status, "assets": [self.asset], "externalLink": self.url,
                               "schedulingType": self.scheduling}}
            if data["id"] == "post-linkedin":
                assert "schedulingType channel { " + pf.Buffer.COMPANY_FIELDS in query
                result["post"]["channel"] = self.channel_override
        else:
            raise AssertionError("Unexpected API request")
        return 200, {"data": result}, {}


@pytest.fixture
def buffered(desk, monkeypatch):
    monkeypatch.setenv("CONNECT_BUFFER_API_KEY", "fixture")
    monkeypatch.setenv("CONNECT_BUFFER_ORGANIZATION_ID", "org")
    monkeypatch.setenv("CONNECT_BUFFER_PINTEREST_BOARD_ID", brand.PINTEREST_BOARD)
    accounts.save(desk, NOW, "pinterest", name="@boughtmediaglobal", external_id=brand.IDS["pinterest"],
                  access_token="fixture", settings={"choice": brand.PINTEREST_BOARD,
                  "choices": [{"id": brand.PINTEREST_BOARD, "name": "Bought Daily"}]})
    for name in ("x", "youtube", "pinterest"):
        monkeypatch.setenv("CONNECT_BUFFER_" + name.upper() + "_CHANNEL_ID", "channel-" + name)
    api = BufferFixture()
    return api, pf.all_platforms(api, desk, NOW, fetch=never, sleep=never)


@pytest.mark.parametrize("override", [
    {"service": "other"}, {"serviceId": "wrong"}, {"organizationId": "different"},
    {"id": "wrong"}, {"isDisconnected": True}, {"isLocked": True}, {"isQueuePaused": True},
])
def test_buffer_rejects_wrong_or_disabled_channels_before_any_upload(desk, buffered, override):
    api, nets = buffered
    api.channel_override = override
    for name in ("pinterest", "x", "youtube"):
        assert run.post_one(desk, post(desk, name), NOW, nets) == "failed"
    assert not api.uploads and not api.creates


@pytest.mark.parametrize("override", [
    {"privacy": "SECRET"}, {"id": "different"}, {"owner": {"username": "another"}}, {"owner": None},
])
def test_buffer_rechecks_pinterest_board_against_native_api(desk, buffered, override):
    api, nets = buffered
    api.public_board.update(override)
    assert run.post_one(desk, post(desk, "pinterest"), NOW, nets) == "failed"
    assert not api.uploads and not api.creates


def test_buffer_accepts_numeric_service_id_only_with_matching_board(desk, buffered):
    api, nets = buffered
    api.channel_override = {"serviceId": brand.PINTEREST_ACCOUNT}
    assert pf.check_account(nets["pinterest"]) == "Bought Media"
    api.board["url"] = "https://www.pinterest.com/another/bought-daily/"
    with pytest.raises(pf.PostError):
        pf.check_account(nets["pinterest"])
    assert not api.uploads and not api.creates


def test_three_channels_share_one_asset_and_verify_brand_metadata(desk, buffered):
    api, nets = buffered
    for name in ("x", "pinterest", "youtube"):
        p = post(desk, name)
        assert run.post_one(desk, p, NOW, nets) == "waiting"
        assert run.post_one(desk, p, NOW, nets) == "waiting"
        assert status.row(desk, name, NOW, SITE, nets)["state"] == "configured"
    assert len(api.uploads) == 1 and len(api.creates) == 3
    x, pin, yt = api.creates
    assert x["metadata"]["twitter"]["isAiGenerated"] is True
    assert pin["metadata"]["pinterest"]["boardServiceId"] == brand.PINTEREST_BOARD
    assert pin["metadata"]["pinterest"]["url"].startswith(SITE + "/go/")
    assert yt["metadata"]["youtube"] == {"title": "Film 1", "categoryId": "25", "privacy": "public",
                                       "type": "short", "isAiGenerated": True, "madeForKids": False}
    assert all(item["assets"] == [{"video": {"id": "video-one"}}] for item in api.creates)
    assert store.buffer_asset(desk, "other", api.uploads[0]) is None
    assert all(p["status"] == "submitted" for p in store.posts(desk))
    assert store.settings(desk)["allow_paid_x"] == "0"
    assert run.reconcile_submitted(desk, NOW, nets)["posted"] == 3
    assert run.reconcile_submitted(desk, NOW, nets)["posted"] == 0
    assert len(api.checks) == 3


def test_buffer_does_not_fall_back_to_direct_or_change_channel_when_credentials_are_lost(desk, buffered, monkeypatch):
    api, nets = buffered
    run.post_one(desk, post(desk, "youtube"), NOW, nets)
    monkeypatch.setenv("CONNECT_BUFFER_YOUTUBE_CHANNEL_ID", "changed-channel")
    run.reconcile_submitted(desk, NOW, pf.all_platforms(never, desk, NOW))
    monkeypatch.delenv("CONNECT_BUFFER_API_KEY")
    assert not pf.all_platforms(never, desk, NOW)["youtube"].configured()
    run.reconcile_submitted(desk, NOW, {"youtube": pf.YouTube(never, desk, NOW)})
    assert store.posts(desk)[0]["status"] == "submitted" and not api.checks


@pytest.mark.parametrize("state,kind,asset_id,expected", [
    ("sent", "image", "video-one", "restricted"), ("sent", "video", "other", "restricted"),
    ("error", "video", "video-one", "failed"), ("needs_approval", "video", "video-one", "restricted"),
    ("draft", "video", "video-one", "restricted"), ("sending", "video", "video-one", "submitted"),
])
def test_buffer_rejection_or_wrong_attachment_is_not_publication(desk, buffered, state, kind, asset_id, expected):
    api, nets = buffered
    run.post_one(desk, post(desk, "youtube", duration=201), NOW, nets)
    assert api.creates[0]["metadata"]["youtube"]["type"] == "regularVideo"
    api.status = state
    api.asset = {"type": kind, "id": asset_id}
    assert not run.reconcile_submitted(desk, NOW, nets)["posted"]
    assert store.posts(desk)[0]["status"] == expected


@pytest.fixture
def company(desk, buffered, monkeypatch):
    api, _ = buffered
    monkeypatch.setenv("CONNECT_BUFFER_LINKEDIN_CHANNEL_ID", "channel-linkedin")
    monkeypatch.setenv("BOUGHT_LINKEDIN_AUTHOR", "urn:li:organization:8765")
    monkeypatch.setenv("BOUGHT_LINKEDIN_PAGE_SLUG", "boughtmediahq")
    api.channel_override = {"id": "channel-linkedin", "service": "linkedin", "organizationId": "org",
                            "type": "page", "serviceId": "8765", "displayName": "Bought Media",
                            "externalLink": "https://www.linkedin.com/company/boughtmediahq/"}
    api.url = "https://www.linkedin.com/feed/update/urn:li:activity:12345/"
    return api, pf.all_platforms(api, desk, NOW, fetch=never, sleep=never)


def linkedin_roundup(desk, index=1, **media):
    source = f"{SITE}/issues/{DAY}/shot-{index}-1080p.mp4"
    key = store.add_post(desk, NOW, SITE, DAY, "linkedin", "roundup", source, "Topic {link}",
                         f"{SITE}/#brief-{DAY}-{index}",
                         {"title": "Business & Founders", "video": source, "portrait": True, "duration_s": 149, **media},
                         {"position": str(index), "has_video": "1", "delivery_mode": "scheduled"}, NOW)
    return desk.execute("SELECT * FROM social_posts WHERE id=?", (key,)).fetchone()


@pytest.mark.parametrize("setting,value", [
    ("CONNECT_BUFFER_LINKEDIN_CHANNEL_ID", "auto"), ("BOUGHT_LINKEDIN_AUTHOR", ""),
    ("BOUGHT_LINKEDIN_AUTHOR", "urn:li:person:8765"), ("CONNECT_BUFFER_API_KEY", ""),
    ("CONNECT_BUFFER_ORGANIZATION_ID", ""),
])
def test_linkedin_company_uses_only_explicit_buffer_settings(desk, company, monkeypatch, setting, value):
    monkeypatch.setenv(setting, value)
    monkeypatch.setenv("BOUGHT_LINKEDIN_ACCESS_TOKEN", "unused-direct-token")
    nets = pf.all_platforms(never, desk, NOW)
    assert isinstance(nets["linkedin"], pf.Buffer) and not nets["linkedin"].configured()
    assert status.row(desk, "linkedin", NOW, SITE, nets)["state"] == "blocked"
    assert run.post_one(desk, linkedin_roundup(desk), NOW, nets) == "waiting"


@pytest.mark.parametrize("bad", [
    {"type": "profile"}, {"type": "group"}, {"type": None},
    {"serviceId": "urn:li:person:8765"}, {"serviceId": "8766"}, {"organizationId": "other"},
    {"displayName": "Other company"}, {"id": "channel-personal"}, {"service": "twitter"},
    {"externalLink": "https://www.linkedin.com/in/boughtmediahq/"},
    {"externalLink": "https://www.linkedin.com/company/another/"},
    {"externalLink": "https://www.linkedin.com.evil.example/company/boughtmediahq/"},
    {"isDisconnected": True}, {"isQueuePaused": True}, {"isLocked": True},
])
def test_linkedin_blocks_unverified_accounts_before_upload(desk, company, bad):
    api, nets = company
    api.channel_override.update(bad)
    assert run.post_one(desk, linkedin_roundup(desk), NOW, nets) == "failed"
    assert not api.uploads and not api.creates


@pytest.mark.parametrize("bad", [
    {"video": SITE + "/issues/2026-12-29/shot-1.mp4"}, {"video": SITE + "/issues/" + DAY + "/../film.mp4"},
    {"video": SITE + "/issues/" + DAY + "/shot-1.jpg"}, {"duration_s": 1801}, {"portrait": False},
])
def test_linkedin_requires_the_dated_original_video(desk, company, bad):
    api, nets = company
    assert run.post_one(desk, linkedin_roundup(desk, **bad), NOW, nets) == "failed"
    assert not api.uploads and not api.creates


def test_linkedin_rejects_wrong_newspaper_and_duplicate_calls(desk, company):
    api, nets = company
    item = linkedin_roundup(desk)
    assert run.post_one(desk, dict(item, target=SITE + "/#brief-2026-12-30-2"), NOW, nets) == "failed"
    assert run.post_one(desk, dict(item, link="https://other.example/"), NOW, nets) == "failed"
    assert not api.uploads and not api.creates
    api.channel_override.update(serviceId="urn:li:organization:8765", externalLink="https://www.linkedin.com/company/8765")
    row = status.row(desk, "linkedin", NOW, SITE, nets)
    assert row["via_buffer"] and row["name"] == "Bought Media company Page" and not row["can_connect"]
    store.save_buffer_asset(desk, "org", json.loads(item["media"])["video"], api.asset["id"], NOW)
    assert run.post_one(desk, item, NOW, nets) == "waiting"
    assert run.post_one(desk, item, NOW, nets) == "waiting"
    assert not api.uploads and len(api.creates) == 1
    sent = api.creates[0]
    assert sent["schedulingType"] == "automatic" and sent["channelId"] == "channel-linkedin"
    assert sent["assets"] == [{"video": {"id": "video-one"}}]
    assert item["link"] in sent["text"] and "Business & Founders" in sent["text"] and "Follow Bought Media" in sent["text"]
    assert not status.delivery_summary(store.posts(desk), [row], store.settings(desk))["total"]
    assert run.reconcile_submitted(desk, NOW, nets)["posted"] == 1
    assert run.reconcile_submitted(desk, NOW, nets)["posted"] == 0
    assert status.delivery_summary(store.posts(desk), [row], store.settings(desk))["total"] == 1


@pytest.mark.parametrize("mode", ["reminder", "wrong_page", "member", "wrong_video", "image", "fake_link", "lost_asset"])
def test_linkedin_revalidates_company_and_receipt_before_counting(desk, company, mode):
    api, nets = company
    item = linkedin_roundup(desk)
    assert run.post_one(desk, item, NOW, nets) == "waiting"
    if mode == "reminder":
        api.scheduling = "notification"
    elif mode == "wrong_page":
        api.channel_override["serviceId"] = "4321"
    elif mode == "member":
        api.channel_override["type"] = "profile"
    elif mode == "wrong_video":
        api.asset["id"] = "video-two"
    elif mode == "image":
        api.asset["type"] = "image"
    elif mode == "fake_link":
        api.url = "https://other.example/feed/update/urn:li:activity:12345/"
    elif mode == "lost_asset":
        saved = json.loads(store.posts(desk)[0]["features"])
        del saved["asset_id"]
        desk.execute("UPDATE social_posts SET features=?", (json.dumps(saved),))
    assert run.reconcile_submitted(desk, NOW, nets)["posted"] == 0
    assert store.posts(desk)[0]["status"] == "restricted"
    assert run.post_one(desk, item, NOW, nets) == "waiting" and len(api.creates) == 1


def test_linkedin_counts_unique_company_videos_and_links_only(desk, company):
    assert not brand.linkedin_post_id("https://www.linkedin.com/posts/personal_news-activity-12345-text")
    assert not brand.linkedin_post_id("https://www.linkedin.com/in/boughtmediahq/")
    for i, url in enumerate(("https://www.linkedin.com/feed/update/urn%3Ali%3AugcPost%3A100/",
                             "https://linkedin.com/feed/update/urn:li:share:200",
                             "https://www.linkedin.com/posts/boughtmediahq_news-activity-300-test?utm_source=share"), 1):
        item = linkedin_roundup(desk, i)
        f = dict(json.loads(item["features"]), provider="buffer", asset_id=f"asset-{i}",
                 organization=brand.linkedin_organization(), channel_id="channel-linkedin")
        desk.execute("UPDATE social_posts SET url=?,external_id=?,status='posted',features=? WHERE id=?",
                     (url, f"post-{i}", json.dumps(f), item["id"]))
    assert status.delivery_summary(store.posts(desk), [], store.settings(desk))["total"] == 3
    desk.execute("UPDATE social_posts SET url='https://linkedin.com/feed/update/urn:li:activity:300' WHERE external_id='post-1'")
    assert status.delivery_summary(store.posts(desk), [], store.settings(desk))["total"] == 2


@pytest.fixture
def partner(desk, buffered, monkeypatch):
    api, _ = buffered
    monkeypatch.setenv("CONNECT_BUFFER_TIKTOK_CHANNEL_ID", "channel-tiktok")
    monkeypatch.setenv("BOUGHT_BUFFER_TIKTOK_HANDLE", "bought_test")
    monkeypatch.setenv("BOUGHT_BUFFER_TIKTOK_SERVICE_ID", "approved-test-id")
    api.channel_override = {"serviceId": "approved-test-id", "externalLink": "https://www.tiktok.com/@bought_test"}
    api.url = "https://www.tiktok.com/@bought_test/video/12345"
    return api, pf.all_platforms(api, desk, NOW, fetch=never, sleep=never)


def tiktok_roundup(desk, index=1, **media):
    src = f"{SITE}/issues/{DAY}/shot-{index}.mp4"
    key = store.add_post(desk, NOW, SITE, DAY, "tiktok", "roundup", src, "Here's what happened in tech…", SITE,
                         {"title": "Technology & Launches", "video": src, "portrait": True, "duration_s": 142, **media},
                         {"position": str(index), "has_video": "1", "delivery_mode": "scheduled"}, NOW)
    return desk.execute("SELECT * FROM social_posts WHERE id=?", (key,)).fetchone()


@pytest.mark.parametrize("setting,value", [
    ("CONNECT_BUFFER_TIKTOK_CHANNEL_ID", "auto"), ("BOUGHT_BUFFER_TIKTOK_HANDLE", ""),
    ("BOUGHT_BUFFER_TIKTOK_HANDLE", "invalid/handle"), ("BOUGHT_BUFFER_TIKTOK_SERVICE_ID", ""),
])
def test_tiktok_has_no_automatic_account_selection_or_fallback(desk, partner, monkeypatch, setting, value):
    monkeypatch.setenv(setting, value)
    nets = pf.all_platforms(never, desk, NOW)
    assert isinstance(nets["tiktok"], pf.Buffer) and not nets["tiktok"].configured()
    assert status.row(desk, "tiktok", NOW, SITE, nets)["state"] == "blocked"
    assert run.post_one(desk, tiktok_roundup(desk), NOW, nets) == "waiting"


@pytest.mark.parametrize("wrong", [
    {"serviceId": "other"}, {"service": "instagram"}, {"externalLink": None},
    {"externalLink": "https://www.tiktok.com/@personal"}, {"organizationId": "elsewhere"},
    {"isLocked": True}, {"isDisconnected": True}, {"isQueuePaused": True},
])
def test_tiktok_rejects_unverified_brand_channels_before_upload(desk, partner, wrong):
    api, nets = partner
    api.channel_override.update(wrong)
    assert run.post_one(desk, tiktok_roundup(desk), NOW, nets) == "failed"
    assert not api.creates and not api.uploads


@pytest.mark.parametrize("wrong", [
    {"portrait": False}, {"duration_s": 601}, {"duration_s": 2},
    {"video": SITE + "/issues/2026-12-29/shot-1.mp4"},
    {"video": SITE + "/issues/2026-12-30/../2026-12-29/shot-1.mp4"},
    {"video": SITE + "/issues/2026-12-30/shot-1.jpg"},
])
def test_tiktok_rejects_wrong_date_orientation_and_duration(desk, partner, wrong):
    api, nets = partner
    assert run.post_one(desk, tiktok_roundup(desk, **wrong), NOW, nets) == "failed"
    assert not api.creates and not api.uploads


def test_tiktok_partner_caption_receipt_and_idempotency(desk, partner):
    api, nets = partner
    assert status.row(desk, "tiktok", NOW, SITE, nets)["name"] == "@bought_test"
    item = tiktok_roundup(desk)
    for _ in range(2):
        assert run.post_one(desk, item, NOW, nets) == "waiting"
    assert len(api.creates) == len(api.uploads) == 1
    sent = api.creates[0]
    assert sent["schedulingType"] == "automatic" and sent["mode"] == "shareNow"
    assert sent["metadata"] == {"tiktok": {"isAiGenerated": True}}
    assert "2026-12-30 · 1/3" in sent["text"] and "Technology & Launches" in sent["text"]
    assert run.reconcile_submitted(desk, NOW, nets)["posted"] == 1
    assert run.reconcile_submitted(desk, NOW, nets)["posted"] == 0
    assert store.posts(desk)[0]["url"] == api.url
    assert status.delivery_summary(store.posts(desk), [], store.settings(desk))["total"] == 1
    assert run.post_one(desk, tiktok_roundup(desk, 2), NOW, nets) == "waiting"
    assert "2026-12-30 · 2/3" in api.creates[1]["text"]
    assert api.creates[0]["text"] != api.creates[1]["text"]


@pytest.mark.parametrize("mode,url", [
    ("notification", "https://www.tiktok.com/@bought_test/video/12345"),
    ("automatic", "https://www.tiktok.com/@personal/video/12345"),
    ("automatic", "https://www.tiktok.com/@bought_test"),
    ("automatic", "https://example.com/@bought_test/video/12345"),
])
def test_tiktok_reminders_and_wrong_destination_are_not_delivery(desk, partner, mode, url):
    api, nets = partner
    api.scheduling, api.url = mode, url
    assert run.post_one(desk, tiktok_roundup(desk), NOW, nets) == "waiting"
    assert run.reconcile_submitted(desk, NOW, nets)["posted"] == 0
    assert store.posts(desk)[0]["status"] == "restricted"
    assert len(api.creates) == 1


def test_tiktok_dashboard_requires_three_different_native_links(desk, partner):
    api, nets = partner
    for i in range(1, 4):
        p = tiktok_roundup(desk, i)
        features = dict(json.loads(p["features"]), provider="buffer", channel_id="channel-tiktok", asset_id=f"video{i}")
        desk.execute("UPDATE social_posts SET status='posted',external_id=?,features=?,url=? WHERE id=?",
                     (f"receipt-{i}", json.dumps(features), api.url + str(i), p["id"]))
    assert status.delivery_summary(store.posts(desk), [], store.settings(desk))["total"] == 3
    desk.execute("UPDATE social_posts SET url=?", (api.url,))
    assert status.delivery_summary(store.posts(desk), [], store.settings(desk))["total"] == 1


def test_buffer_no_external_receipt_limits_polls_and_never_duplicates(desk, buffered):
    api, nets = buffered
    api.url = None
    p = post(desk, "youtube")
    run.post_one(desk, p, NOW, nets)
    for minute in range(150):
        r = run.reconcile_submitted(desk, NOW + timedelta(minutes=minute), nets)
        assert r == {"posted": 0, "failed": 0}
    assert store.posts(desk)[0]["status"] == "restricted"
    assert len(api.checks) == len(run.RECHECK_MINUTES)
    assert run.post_one(desk, p, NOW, nets) == "waiting"
    assert len(api.creates) == len(api.uploads) == 1


def test_recover_matching_remote_upload_without_a_second_submission(desk, buffered):
    api, nets = buffered
    p = post(desk, "youtube")
    store.save_buffer_asset(desk, "org", json.loads(p["media"])["video"], api.asset["id"], NOW)
    api.existing = [{"text": pf.with_link(p["text"], p["link"]), "id": "post-youtube", "assets": [api.asset],
                     "channelId": "channel-youtube", "status": "sending"}]
    assert run.post_one(desk, p, NOW, nets) == "waiting"
    assert not api.creates and not api.uploads
    assert run.reconcile_submitted(desk, NOW, nets)["posted"] == 1


@pytest.mark.parametrize("saved", [None, "different-film"])
def test_matching_caption_is_not_proof_of_an_upload(desk, buffered, saved):
    api, nets = buffered
    p = post(desk, "youtube")
    if saved:
        store.save_buffer_asset(desk, "org", json.loads(p["media"])["video"], saved, NOW)
    api.existing = [{"text": pf.with_link(p["text"], p["link"]), "id": "post-youtube", "assets": [api.asset],
                     "channelId": "channel-youtube", "status": "sent"}]
    assert run.post_one(desk, p, NOW, nets) == "waiting"
    assert store.posts(desk)[0]["status"] == "restricted"
    assert not api.creates and not api.uploads and not api.checks


@pytest.fixture
def auto_buffer(desk, buffered, monkeypatch):
    api, _ = buffered
    for name in pf.Buffer.DISCOVERABLE:
        monkeypatch.setenv("CONNECT_BUFFER_" + name.upper() + "_CHANNEL_ID", "auto")
        api.channels.append({"id": "channel-" + name, "organizationId": "org",
                             "service": "twitter" if name == "x" else name,
                             "serviceId": brand.IDS[name],
                             "metadata": {"boards": [api.board]} if name == "pinterest" else None})
    return api, pf.all_platforms(api, desk, NOW, fetch=never, sleep=never)


@pytest.mark.parametrize("bad", [None, {}, {"boards": None}, {"boards": []},
                                {"boards": [{"serviceId": "other", "url": brand.PINTEREST_BOARD_URL}]},
                                {"boards": [{"serviceId": brand.PINTEREST_BOARD, "url": "wrong"}]},
                                {"boards": [{"serviceId": brand.PINTEREST_BOARD, "url": brand.PINTEREST_BOARD_URL}]*2}])
def test_buffer_rejects_unverified_board_during_discovery(desk, auto_buffer, bad):
    api, nets = auto_buffer
    api.channels[-1]["metadata"] = bad
    with pytest.raises(pf.PostError):
        pf.check_account(nets["pinterest"])
    assert not nets["pinterest"].configured() and not api.uploads and not api.creates


def test_only_enabled_due_slots_check_for_brand_channels_once(desk, auto_buffer):
    api, nets = auto_buffer
    for name in pf.Buffer.DISCOVERABLE:
        post(desk, name)
        assert not nets[name].configured()
        row = status.row(desk, name, NOW, SITE, nets)
        assert row["awaiting_buffer"] and row["can_check"] and not row["can_connect"]
    run.post_due(desk, NOW, nets)
    store.save_settings(desk, {"auto_post": "1"})
    run.post_due(desk, NOW-timedelta(minutes=1), nets)
    assert not api.listings
    run.post_due(desk, NOW, nets)
    assert api.listings == 1 and len(api.creates) == 3 and len(api.uploads) == 1
    api.channels = None
    again = pf.all_platforms(api, desk, NOW)
    assert all(again[p].channel == "channel-" + p for p in pf.Buffer.DISCOVERABLE)
    assert run.post_due(desk, NOW+timedelta(minutes=1), again)["posted"] == 3
    assert api.listings == 1 and len(api.creates) == 3
    store.save_buffer_channel(desk, "org", "x", "changed", 0, NOW)
    assert store.buffer_channel(desk, "org", "x")["channel_id"] == "channel-x"
    assert not store.buffer_channel(desk, "other", "x")["channel_id"]


def test_discovery_rejects_ambiguous_locked_wrong_brand_and_paused(desk, auto_buffer):
    api, nets = auto_buffer
    store.save_settings(desk, {"auto_post":"1"})
    for name in pf.Buffer.DISCOVERABLE:
        post(desk,name)
    x, yt, pin = api.channels
    api.channels = [x, {**x, "id":"second-x"}, {**yt, "name":"Bought Media","serviceId":"other"},
                    {**yt, "isLocked":True}, {**pin, "isQueuePaused":True}, {**pin, "isDisconnected":True}]
    run.post_due(desk, NOW, nets)
    assert api.listings == 1 and not api.uploads and not api.creates
    assert all(p["status"] == "planned" for p in store.posts(desk))
    assert all(not nets[name].configured() for name in pf.Buffer.DISCOVERABLE)
    api.channels = [yt]
    # Manual Test rechecks the destination without publishing.
    assert pf.check_account(nets["youtube"]) == "Bought Media"
    assert api.listings == 2 and not api.uploads and not api.creates
    api.channel_override = {"serviceId":"different"}
    assert run.post_due(desk, NOW, nets)["failed"] == 1
    assert not api.uploads and not api.creates


def test_missing_connection_backoff_does_not_stop_working_channels(desk, auto_buffer):
    api, nets = auto_buffer
    post(desk, "x")
    post(desk, "youtube")
    post(desk, "pinterest")
    store.save_settings(desk, {"auto_post":"1","enabled_pinterest":"0"})
    yt = api.channels[1]
    api.channels = [yt]
    run.post_due(desk, NOW, nets)
    assert api.listings == 1 and len(api.creates) == 1
    assert not store.buffer_channel(desk, "org", "pinterest")["attempts"]
    api.channels = None
    post(desk, "youtube", 2)
    for minute in range(4,70):
        run.post_due(desk, NOW+timedelta(minutes=minute), pf.all_platforms(api,desk,NOW))
    assert api.listings == 3 and len(api.creates) == 2
    assert all(p["status"] == "posted" for p in store.posts(desk) if p["platform"]=="youtube")
    assert not nets["x"].configured() and store.settings(desk)["allow_paid_x"] == "0"


def test_dashboard_separates_confirmed_videos_from_blocked_channels_and_drafts(desk):
    from pipeline import social_pages

    store.save_settings(desk, {"auto_post": "1"})
    for name in ("discord", "instagram", "reddit", "snapchat"):
        for n in range(1, 4):
            post(desk, name, n)
    desk.execute("UPDATE social_posts SET status='posted', external_id=story WHERE platform='discord' AND story!='3'")
    desk.execute("UPDATE social_posts SET status='restricted', error='Instagram 2207085. private' "
                 "WHERE platform='instagram' AND story!='3'")
    connections = [{"platform": p, "state": s} for p, s in
                   [("discord", "connected"), ("instagram", "connected"), ("reddit", "blocked"), ("snapchat", "manual")]]
    rows = store.posts(desk)
    summary = status.delivery_summary(rows, connections, store.settings(desk))
    assert summary["scheduled"] == 2 and summary["held"] == 2
    assert summary["total"] == 2 and summary["awaiting"] == 0
    html = social_pages._readiness([{"p": p} for p in rows], connections, store.settings(desk))
    assert "2 confirmed video posts on 1 channel" in html and "2 scheduled" in html and "2 on hold" in html
    assert "2207085" in html and "private" not in html and "12 video posts" not in html
    store.save_settings(desk, {"auto_post": "0"})
    assert not status.delivery_summary(rows, connections, store.settings(desk))["scheduled"]


def test_dashboard_never_counts_an_instagram_upload_reference_as_a_reel(desk):
    p = post(desk, "instagram")
    desk.execute("""UPDATE social_posts SET status='posted', external_id='123',
                 features=json_set(features,'$.ig_container','123') WHERE id=?""", (p["id"],))
    assert status.delivery_summary(store.posts(desk), [], store.settings(desk))["total"] == 0
    desk.execute("UPDATE social_posts SET external_id='456' WHERE id=?", (p["id"],))
    assert status.delivery_summary(store.posts(desk), [], store.settings(desk))["total"] == 1
    desk.execute("UPDATE social_posts SET features=json_set(features,'$.ig_account','other') WHERE id=?", (p["id"],))
    assert status.delivery_summary(store.posts(desk), [], store.settings(desk))["total"] == 0
