import json
import sqlite3
import urllib.parse
from datetime import datetime, timedelta, timezone

import pytest

from pipeline.social import accounts, brand, oauth, platforms as pf, session, status, store

NOW = datetime(2026, 12, 5, 6, 30, tzinfo=timezone.utc)
SITE = "https://bought.media"
POST = {"text": "Headline here\n\n{link}", "link": f"{SITE}/go/abc", "now": "2026-12-05T06:30:00.000Z",
        "media": {"title": "Headline here", "video": "https://r2.test/16x9.mp4", "reel": "https://r2.test/9x16.mp4", "poster": "https://r2.test/p.jpg"}}


class Router:
    """A fake network: answers by (method, url fragment), remembers every call."""
    def __init__(self, *routes):
        self.routes, self.calls = list(routes), []

    def __call__(self, method, url, headers=None, body=None, raw=None, timeout=0):
        self.calls.append({"method": method, "url": url, "headers": headers or {}, "body": body, "raw": raw})
        for m, frag, resp in self.routes:
            if m == method and frag in url:
                r = resp(self.calls[-1]) if callable(resp) else resp
                return (r[0], r[1], r[2] if len(r) > 2 else {})
        raise AssertionError(f"unexpected call {method} {url}")

    def find(self, frag, method=None):
        return [c for c in self.calls if frag in c["url"] and (method is None or c["method"] == method)]


def q(url):
    return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}


def formdata(call):
    return {k: v[0] for k, v in urllib.parse.parse_qs(call["raw"].decode()).items()}


@pytest.fixture
def desk():
    d = sqlite3.connect(":memory:")
    d.row_factory = sqlite3.Row
    store.migrate(d)
    return d


@pytest.fixture(autouse=True)
def apps(monkeypatch):
    # Fake provider IDs correspond only to the brand fixtures in these tests.
    for network, key in {"x": "9", "facebook": "P1", "instagram": "I1", "threads": "T1"}.items():
        monkeypatch.setitem(brand.IDS, network, key)
    monkeypatch.setattr(brand, "PINTEREST_BOARD", "B1")
    monkeypatch.setenv("BOUGHT_REDDIT_USERNAME", "bought_media")
    monkeypatch.setenv("BOUGHT_TIKTOK_OPEN_ID", "TT1")
    monkeypatch.setenv("BOUGHT_LINKEDIN_AUTHOR", "urn:li:organization:123")
    for l in oauth.LOGINS.values():
        if l.key == "instagram":  # Shares Facebook's app credentials.
            continue
        monkeypatch.setenv(l.id_env, "id-" + l.key)
        monkeypatch.setenv(l.secret_env, "secret-" + l.key)
    monkeypatch.setenv("BOUGHT_META_INSTAGRAM_CONFIG_ID", "igconfig")
    monkeypatch.setenv("BOUGHT_INSTAGRAM_USERNAME", "boughtmediahq")


def nets(r, desk, **kw):
    return pf.all_platforms(r, desk, NOW, fetch=lambda url, limit=0: b"FILM" * 10, sleep=lambda s: None)


def connect(desk, platform, **kw):
    test_ids = {**brand.IDS, "linkedin": "urn:li:organization:123", "tiktok": "TT1", "reddit": "bought_media"}
    accounts.save(desk, NOW, platform, name=kw.get("name", brand.HANDLES.get(platform, platform)), external_id=kw.get("external_id", test_ids[platform]), access_token="tok", refresh_token=kw.get("refresh"),
                  expires_in=kw.get("expires_in"), settings=kw.get("settings"))


# ---------------------------------------------------------------- sign-in

def test_every_login_builds_an_authorize_address_with_the_exact_callback():
    for key, l in oauth.LOGINS.items():
        u = oauth.authorize_url(key, SITE, "STATE", "CHAL")
        qs = q(u)
        assert qs["redirect_uri"] == f"{SITE}/oauth/{key}/callback"
        if key == "instagram":
            assert qs["client_id"] == "id-meta" and qs["config_id"] == "igconfig" and qs["state"] == "STATE"
            assert qs["prompt"] == "login" and "scope" not in qs
            continue
        assert qs["state"] == "STATE" and qs[l.id_param] == "id-" + key
        assert set(qs["scope"].replace(",", " ").split()) == set(l.scopes)
        assert ("code_challenge" in qs) == l.pkce
    assert q(oauth.authorize_url("youtube", SITE, "s", None))["access_type"] == "offline"
    assert q(oauth.authorize_url("reddit", SITE, "s", None))["duration"] == "permanent"


def test_x_signs_in_with_pkce_and_basic_auth_and_saves_the_account(desk):
    r = Router(("POST", "api.x.com/2/oauth2/token", (200, {"access_token": "A", "refresh_token": "R", "expires_in": 7200, "scope": "tweet.write"})),
               ("GET", "api.x.com/2/users/me", (200, {"data": {"id": "9", "username": "BoughtMediaHQ"}})))
    start = oauth.start(desk, NOW, "x", SITE)
    state = q(start)["state"]
    plat, verifier = accounts.take_state(desk, NOW, state)
    assert plat == "x" and len(verifier) >= 43
    assert accounts.take_state(desk, NOW, state) is None                       # one use only
    done = oauth.connect(desk, NOW, "x", SITE, "CODE", verifier, r)
    assert done == ["x"]
    tok = r.find("oauth2/token")[0]
    assert tok["headers"]["Authorization"].startswith("Basic ") and formdata(tok)["code_verifier"] == verifier
    a = accounts.get(desk, "x")
    assert a["name"] == "@BoughtMediaHQ" and a["access_token"] == "A" and a["refresh_token"] == "R" and a["expires_at"] == store.stamp(NOW + timedelta(hours=2))


def test_a_state_older_than_15_minutes_is_refused(desk):
    state = accounts.new_state(desk, NOW, "x", None)
    assert accounts.take_state(desk, NOW + timedelta(minutes=16), state) is None
    assert accounts.take_state(desk, NOW, "made-up") is None


def test_sign_in_without_app_keys_says_which_names_are_missing(desk, monkeypatch):
    monkeypatch.delenv("BOUGHT_X_CLIENT_SECRET")
    with pytest.raises(pf.PostError, match="BOUGHT_X_CLIENT_SECRET"):
        oauth.start(desk, NOW, "x", SITE)


def test_meta_sign_in_connects_the_page_and_its_instagram_account(desk, monkeypatch):
    # Legacy configuration, before the dedicated Instagram login was enabled.
    monkeypatch.delenv("BOUGHT_META_INSTAGRAM_CONFIG_ID")
    r = Router(("GET", "oauth/access_token", lambda c: (200, {"access_token": "LONG" if "fb_exchange_token" in c["url"] else "SHORT", "expires_in": 5000000})),
               ("GET", "/me/accounts", (200, {"data": [{"id": "P1", "name": "Bought Page", "access_token": "PT1", "instagram_business_account": {"id": "I1", "username": "boughtmediahq"}},
                                                      {"id": "P2", "name": "Other", "access_token": "PT2"}]})))
    assert oauth.connect(desk, NOW, "meta", SITE, "CODE", None, r) == ["facebook", "instagram"]
    fb, ig = accounts.get(desk, "facebook"), accounts.get(desk, "instagram")
    assert fb["name"] == "Bought Page" and [c["id"] for c in fb["settings"]["choices"]] == ["P1"]
    assert accounts.selected(fb) == {"id": "P1", "name": "Bought Page", "token": "PT1"}
    assert ig["name"] == "@boughtmediahq" and accounts.selected(ig)["token"] == "PT1" and accounts.selected(ig)["page_id"] == "P1"
    pages = r.find("/me/accounts")[0]
    assert "access_token" not in q(pages["url"])
    assert pages["headers"]["Authorization"] == "Bearer LONG"


def test_facebook_only_configuration_connects_only_the_selected_page(desk, monkeypatch):
    monkeypatch.setenv("BOUGHT_META_FACEBOOK_CONFIG_ID", "CONFIG")
    monkeypatch.setenv("BOUGHT_META_FACEBOOK_PAGE_ID", "P1")
    auth = q(oauth.start(desk, NOW, "meta", SITE))
    assert auth["config_id"] == "CONFIG" and "scope" not in auth
    request = Router(
        ("GET", "oauth/access_token", (200, {"access_token": "USER"})),
        ("GET", "/me/accounts", (200, {"data": [
            {"id": "P2", "name": "Other Page", "access_token": "OTHER"},
            {"id": "P1", "name": "Bought Media", "access_token": "PAGE"},
        ]})),
    )
    assert oauth.connect(desk, NOW, "meta", SITE, "CODE", None, request) == ["facebook"]
    fb = accounts.get(desk, "facebook")
    assert fb["access_token"] == "PAGE" and fb["expires_at"] is None and "USER" not in json.dumps(fb)
    selected = accounts.selected(fb)
    assert selected == {"id": "P1", "name": "Bought Media", "token": "PAGE"}
    assert q(request.find("/me/accounts")[0]["url"])["fields"] == "id,name,access_token"
    assert accounts.get(desk, "instagram") is None


def test_instagram_unified_only_saves_the_pinned_profile_and_keeps_the_page(desk, monkeypatch):
    monkeypatch.setenv("BOUGHT_META_FACEBOOK_CONFIG_ID", "fbconfig")
    connect(desk, "facebook", external_id="P1")
    before = accounts.get(desk, "facebook")
    url = oauth.start(desk, NOW, "instagram", SITE)
    assert q(url)["config_id"] == "igconfig"
    assert q(url)["redirect_uri"] == SITE + "/oauth/instagram/callback"
    assert accounts.take_state(desk, NOW, q(url)["state"]) == ("instagram", None)
    r = Router(("GET", "/oauth/access_token", (200, {"access_token": "IG_TOKEN"})),
               ("GET", "/me/assigned_instagram_accounts", (200, {"data": [{"id": "I0", "username": "other"},
                                                                          {"id": "I1", "username": "BoughtMediaHQ"}]})),
               ("GET", "/I1/content_publishing_limit?", (200, {"data": [{"quota_usage": 0}]})),
               ("GET", "/I1?", (200, {"id": "I1", "username": "BoughtMediaHQ"})))
    assert oauth.connect(desk, NOW, "instagram", SITE, "CODE", None, r) == ["instagram"]
    assert len(r.find("oauth/access_token")) == 1
    assert r.find("assigned_instagram_accounts")[0]["headers"]["Authorization"] == "Bearer IG_TOKEN"
    a = accounts.get(desk, "instagram")
    assert a["settings"]["choices"] == [{"id": "I1", "name": "@BoughtMediaHQ"}]
    assert accounts.selected(a)["token"] == "IG_TOKEN" and not a["expires_at"]
    assert nets(r, desk)["instagram"].check() == "@BoughtMediaHQ"
    assert accounts.get(desk, "facebook") == before


@pytest.mark.parametrize("case", ["ok", "no_basic", "wrong_app", "invalid", "extra", "wrong_account", "no_quota"])
def test_instagram_reconnect_checks_grant_and_pinned_profile_if_asset_list_fails(desk, case):
    connect(desk, "instagram")
    previous = accounts.get(desk, "instagram")
    scopes = list(oauth.LOGINS["instagram"].scopes)
    if case == "no_basic":
        scopes.remove("instagram_basic")
    if case == "extra":
        scopes.append("ads_management")
    grant = {"app_id": "other" if case == "wrong_app" else "id-meta", "type": "SYSTEM_USER",
             "scopes": scopes, "is_valid": case != "invalid"}
    profile = {"id": "wrong" if case == "wrong_account" else "I1", "username": "boughtmediahq"}
    r = Router(("GET", "/oauth/access_token", (200, {"access_token": "candidate-secret"})),
               ("GET", "/me/assigned_instagram_accounts", (400, {"error": {"code": 100, "message": "private"}})),
               ("POST", "/debug_token", (200, {"data": grant})),
               ("GET", "/I1?", (200, profile)),
               ("GET", "/I1/content_publishing_limit?", (400, {"error": {"code": 10}}) if case == "no_quota"
                else (200, {"data": [{"quota_usage": 1}]})))
    if case == "ok":
        assert oauth.connect(desk, NOW, "instagram", SITE, "CODE", None, r) == ["instagram"]
        assert accounts.get(desk, "instagram")["access_token"] == "candidate-secret"
    else:
        with pytest.raises(pf.PostError) as problem:
            oauth.connect(desk, NOW, "instagram", SITE, "CODE", None, r)
        assert "private" not in str(problem.value) and "candidate-secret" not in str(problem.value)
        if case == "no_basic":
            assert "instagram_basic" in str(problem.value) and not r.find("/I1?")
        assert accounts.get(desk, "instagram") == previous
    assert not any("candidate-secret" in call["url"] for call in r.calls)
    assert formdata(r.find("/debug_token")[0])["method"] == "GET"


def test_instagram_missing_publishing_permission_never_replaces_the_existing_connection(desk):
    connect(desk, "instagram", settings={"choice": "I1", "choices": [{"id": "I1", "name": "@boughtmediahq"}], "unified_login": True})
    before = accounts.get(desk, "instagram")
    r = Router(("GET", "/oauth/access_token", (200, {"access_token": "new"})),
               ("GET", "/me/assigned_instagram_accounts", (200, {"data": [{"id": "I1", "username": "BoughtMediaHQ"}]})),
               ("GET", "/I1/content_publishing_limit?", (400, {"error": {"code": 10}})))
    with pytest.raises(pf.InstagramGrantError, match="publishing permissions"):
        oauth.connect(desk, NOW, "instagram", SITE, "CODE", None, r)
    assert accounts.get(desk, "instagram") == before


def test_instagram_hourly_check_transient_recovery_and_revoked_access(desk):
    connect(desk, "instagram", settings={"choice": "I1", "choices": [{"id": "I1", "name": "@boughtmediahq"}], "unified_login": True})
    answers = [(503, {}), (200, {"data": [{"quota_usage": 1}]}),
               (400, {"error": {"code": 100, "error_subcode": 33, "message": "private response"}})]
    r = Router(("GET", "/I1/content_publishing_limit?", lambda c: answers.pop(0)),
               ("GET", "/I1?", (200, {"id": "I1", "username": "BoughtMediaHQ"})))
    net = nets(r, desk)["instagram"]
    assert not session.instagram_ready(net, NOW, due=True)
    assert not session.instagram_ready(net, NOW + timedelta(minutes=4), due=True)
    assert len(r.calls) == 1 and accounts.get(desk, "instagram")["status"] == "connected"
    assert session.instagram_ready(net, NOW + timedelta(minutes=5))
    assert session.instagram_ready(net, NOW + timedelta(minutes=58))
    assert len(r.calls) == 3 and not accounts.get(desk, "instagram")["error"]
    assert not session.instagram_ready(net, NOW + timedelta(hours=1), due=True)
    row = status.row(desk, "instagram", NOW, SITE, nets(r, desk))
    assert row["state"] == "reconnect" and "private response" not in row["detail"]
    assert not session.instagram_ready(net, NOW + timedelta(hours=5))
    assert len(r.calls) == 4 and all(c["method"] == "GET" for c in r.calls)


def test_brand_logins_reject_a_different_profile(desk, monkeypatch):
    monkeypatch.setenv("BOUGHT_THREADS_USERNAME", "boughtmediahq")
    r = Router(("GET", "/me/assigned_instagram_accounts", (200, {"data": [{"id": "I0", "username": "other"}]})),
               ("GET", "/me?", (200, {"id": "T0", "username": "other"})))
    for network in ("instagram", "threads"):
        with pytest.raises(pf.PostError, match="configured"):
            oauth.discover(network, {"access_token": "T"}, r)
        assert accounts.get(desk, network) is None
    monkeypatch.delenv("BOUGHT_META_INSTAGRAM_CONFIG_ID")
    assert not oauth.app_ready("instagram")
    with pytest.raises(pf.PostError):
        oauth.start(desk, NOW, "instagram", SITE)


def test_threads_refresh_uses_current_api_and_preserves_identity(desk):
    connect(desk, "threads", external_id="T1", expires_in=3600)
    r = Router(("GET", "https://graph.threads.com/refresh_access_token?", (200, {"access_token": "renewed", "expires_in": 5184000})))
    assert session.sweep(desk, NOW, r) == ["threads"]
    assert q(r.calls[0]["url"]) == {"grant_type": "th_refresh_token", "access_token": "tok"}
    a = accounts.get(desk, "threads")
    assert a["access_token"] == "renewed" and a["external_id"] == "T1"
    assert a["expires_at"] == store.stamp(NOW + timedelta(days=60))


def test_threads_swaps_for_a_long_lived_token_and_pinterest_lists_boards(desk):
    r = Router(("POST", "graph.threads.com/oauth/access_token", (200, {"access_token": "SHORT"})),
               ("GET", "graph.threads.com/access_token", (200, {"access_token": "LONG", "expires_in": 5184000})),
               ("GET", "threads.com/v1.0/me", (200, {"id": "T1", "username": "boughtmediahq"})))
    assert oauth.connect(desk, NOW, "threads", SITE, "C", None, r) == ["threads"]
    assert accounts.get(desk, "threads")["access_token"] == "LONG"
    r = Router(("POST", "pinterest.com/v5/oauth/token", (200, {"access_token": "A", "refresh_token": "R", "expires_in": 2592000, "refresh_token_expires_in": 31536000})),
               ("GET", "/v5/user_account", (200, {"username": "boughtmediaglobal", "id": brand.PINTEREST_ACCOUNT})),
               ("GET", "/v5/boards", (200, {"items": [{"id": "B2", "name": "AI"},
                    {"id": "B1", "name": "News", "privacy": "PUBLIC", "owner": {"username": "boughtmediaglobal"}}]})))
    oauth.connect(desk, NOW, "pinterest", SITE, "C", None, r)
    assert accounts.selected(accounts.get(desk, "pinterest"))["id"] == "B1"
    assert accounts.get(desk, "pinterest")["refresh_expires_at"]


def test_youtube_without_a_channel_and_reddit_default_subreddit(desk, monkeypatch):
    monkeypatch.setenv("BOUGHT_REDDIT_PROFILE_VIDEO_APPROVED", "1")
    monkeypatch.setattr(brand, "REDDIT_PROFILE", "bought_media")
    r = Router(("POST", "oauth2.googleapis.com/token", (200, {"access_token": "A", "refresh_token": "R", "expires_in": 3600})),
               ("GET", "channels?part=snippet", (200, {"items": []})))
    with pytest.raises(pf.PostError, match="no YouTube channel"):
        oauth.connect(desk, NOW, "youtube", SITE, "C", None, r)
    r = Router(("POST", "reddit.com/api/v1/access_token", (200, {"access_token": "A", "refresh_token": "R", "expires_in": 3600})),
               ("GET", "oauth.reddit.com/api/v1/me", (200, {"name": "bought_media"})))
    oauth.connect(desk, NOW, "reddit", SITE, "C", None, r)
    assert accounts.get(desk, "reddit")["settings"]["subreddit"] == "u_bought_media"
    assert "User-Agent" in r.find("api/v1/me")[0]["headers"]


# ---------------------------------------------------------------- refresh

def test_an_expiring_token_is_refreshed_and_a_rotated_refresh_token_is_kept(desk):
    connect(desk, "x", refresh="R1", expires_in=300)
    r = Router(("POST", "api.x.com/2/oauth2/token", (200, {"access_token": "A2", "refresh_token": "R2", "expires_in": 7200})))
    a = session.fresh(desk, "x", NOW, r)
    assert a["access_token"] == "A2" and a["refresh_token"] == "R2"
    assert formdata(r.calls[0])["grant_type"] == "refresh_token" and formdata(r.calls[0])["refresh_token"] == "R1"
    assert session.fresh(desk, "x", NOW, Router())["access_token"] == "A2"      # still good: no call


def test_a_failed_refresh_is_remembered_and_a_linkedin_expiry_asks_for_a_reconnect(desk):
    connect(desk, "tiktok", refresh="R", expires_in=60)
    bad = Router(("POST", "open.tiktokapis.com/v2/oauth/token", (400, {"error_description": "refresh token expired"})))
    with pytest.raises(pf.PostError, match="expired"):
        session.fresh(desk, "tiktok", NOW, bad)
    with pytest.raises(pf.PostError):                                             # tried a minute ago: no second call
        session.fresh(desk, "tiktok", NOW + timedelta(minutes=1), Router())
    connect(desk, "linkedin", expires_in=100)
    with pytest.raises(pf.PostError, match="connect it again"):
        session.fresh(desk, "linkedin", NOW + timedelta(hours=1), Router())
    assert accounts.get(desk, "linkedin")["status"] == "reconnect"
    with pytest.raises(pf.PostError, match="connected again"):
        session.fresh(desk, "linkedin", NOW + timedelta(hours=2), Router())


def test_sweep_renews_short_grants_without_repeating_every_minute(desk):
    connect(desk, "youtube", refresh="R", expires_in=300)
    connect(desk, "pinterest", refresh="R", expires_in=86400 * 20)
    r = Router(("POST", "oauth2.googleapis.com/token", (200, {"access_token": "NEW", "expires_in": 3600})))
    assert session.sweep(desk, NOW, r) == ["youtube"]
    assert session.sweep(desk, NOW + timedelta(minutes=1), r) == []
    assert len(r.calls) == 1
    assert accounts.get(desk, "youtube")["refresh_token"] == "R"                 # Google does not rotate it


def test_pinterest_tracks_the_new_refresh_window_on_each_rotation(desk):
    day = 86400
    accounts.save(desk, NOW, "pinterest", name=brand.HANDLES["pinterest"], external_id=brand.IDS["pinterest"],
                  access_token="A0", refresh_token="R0", expires_in=30 * day, refresh_expires_in=60 * day,
                  settings={"choice": "B1", "choices": [{"id": "B1", "name": "Bought Daily"}]})
    for cycle in range(1, 4):
        at = NOW + timedelta(days=29 * cycle)
        reply = {"access_token": f"A{cycle}", "refresh_token": f"R{cycle}", "expires_in": 30 * day,
                 "refresh_token_expires_in": 60 * day}
        r = Router(("POST", "pinterest.com/v5/oauth/token", (200, reply)))
        assert session.sweep(desk, at, r) == ["pinterest"]
        assert formdata(r.calls[0])["refresh_token"] == f"R{cycle - 1}"
        grant = accounts.get(desk, "pinterest")
        assert grant["refresh_token"] == f"R{cycle}" and brand.matches("pinterest", grant)
        assert grant["refresh_expires_at"] == store.stamp(at + timedelta(days=60))

    # A temporary outage after the original grant's lifetime must not force a new login.
    failure = Router(("POST", "pinterest.com/v5/oauth/token", (503, {"error": "unavailable"})))
    with pytest.raises(pf.PostError, match="unavailable"):
        session.fresh(desk, "pinterest", at + timedelta(days=30), failure)
    assert accounts.get(desk, "pinterest")["status"] == "connected"


def test_missing_refresh_lifetime_preserves_the_current_deadline(desk):
    accounts.save(desk, NOW, "youtube", access_token="A", refresh_token="R", refresh_expires_in=86400)
    accounts.update_tokens(desk, NOW + timedelta(hours=1), "youtube", {"access_token": "B", "expires_in": 3600})
    assert accounts.get(desk, "youtube")["refresh_expires_at"] == store.stamp(NOW + timedelta(days=1))


# ---------------------------------------------------------------- posting

def test_discord_uploads_playback_and_reports_rejection(desk, monkeypatch):
    monkeypatch.setenv("CONNECT_DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/1/abc")
    r = Router(("POST", "webhooks/1/abc", (200, {"id": "m1", "attachments": [{"filename": "story.mp4"}]})))
    post = {**POST, "media": {**POST["media"], "discord_video": "https://example.test/low.mp4"}}
    assert nets(r, desk)["discord"].post(post) == {"id": "m1", "url": None}
    assert b'filename="story.mp4"' in r.calls[0]["raw"]
    assert "multipart/form-data" in r.calls[0]["headers"]["Content-Type"]
    assert "wait=true" in r.calls[0]["url"] and b"wait=true" not in r.calls[0]["raw"]
    r = Router(("POST", "webhooks/1/abc", (200, {"id": "link-only"})))
    with pytest.raises(pf.PostError, match="did not confirm"):
        nets(r, desk)["discord"].post(post)
    assert len(r.calls) == 1
    r = Router(("POST", "webhooks/1/abc", (413, {"message": "too large"})))
    with pytest.raises(pf.PostError, match="Discord 1080p video upload"):
        nets(r, desk)["discord"].post(post)
    assert len(r.calls) == 1


def test_bluesky_uploads_the_film_through_its_video_service(monkeypatch, desk):
    monkeypatch.setenv("CONNECT_BLUESKY_HANDLE", "b.bsky.social")
    monkeypatch.setenv("CONNECT_BLUESKY_APP_PASSWORD", "pw")
    jobs = [{"jobId": "J", "state": "JOB_STATE_RUNNING"}] * 31 + [{"jobId": "J", "state": "JOB_STATE_COMPLETED", "blob": {"ref": "B"}}]
    r = Router(("POST", "createSession", (200, {"accessJwt": "j", "did": "did:plc:1", "handle": "b.bsky.social",
                                              "didDoc": {"service": [{"id": "#atproto_pds", "serviceEndpoint": "https://pds.example.host"}]}})),
               ("GET", "getServiceAuth", (200, {"token": "SVC"})), ("POST", "uploadVideo", (200, {"jobStatus": {"jobId": "J", "state": "JOB_STATE_CREATED"}})),
               ("GET", "getJobStatus", lambda c: (200, {"jobStatus": jobs.pop(0)})), ("POST", "createRecord", (200, {"uri": "at://did:plc:1/app.bsky.feed.post/abc"})))
    out = nets(r, desk)["bluesky"].post(POST)
    assert out["url"] == "https://bsky.app/profile/b.bsky.social/post/abc"
    assert q(r.find("getServiceAuth")[0]["url"])["aud"] == "did:web:pds.example.host"
    rec = r.find("createRecord")[0]["body"]["record"]
    assert rec["embed"]["$type"] == "app.bsky.embed.video" and rec["embed"]["video"] == {"ref": "B"}
    assert len(r.find("getJobStatus")) == 32
    f = rec["facets"][0]
    assert rec["text"].encode()[f["index"]["byteStart"]:f["index"]["byteEnd"]] == POST["link"].encode()


def test_bluesky_does_not_post_a_link_card_when_video_upload_fails(monkeypatch, desk):
    monkeypatch.setenv("CONNECT_BLUESKY_HANDLE", "b.bsky.social")
    monkeypatch.setenv("CONNECT_BLUESKY_APP_PASSWORD", "pw")
    r = Router(("POST", "createSession", (200, {"accessJwt": "j", "did": "did:plc:1", "handle": "b.bsky.social"})),
               ("GET", "getServiceAuth", (400, {"error": "no"})))
    with pytest.raises(pf.PostError, match="Bluesky video authorization"):
        nets(r, desk)["bluesky"].post(POST)
    assert not r.find("createRecord")


def test_x_and_linkedin_upload_the_film_before_posting(desk):
    connect(desk, "x")
    r = Router(("POST", "/media/upload/initialize", (200, {"data": {"id": "123"}})),
               ("POST", "/media/upload/123/append", (204, {})),
               ("POST", "/media/upload/123/finalize", (200, {"data": {"processing_info": {"state": "pending"}}})),
               ("GET", "/media/upload?", (200, {"data": {"processing_info": {"state": "succeeded"}}})),
               ("POST", "api.x.com/2/tweets", (201, {"data": {"id": "77"}})),
               ("GET", "api.x.com/2/tweets?ids", (200, {"data": [{"public_metrics": {"impression_count": 900, "like_count": 4, "retweet_count": 1, "quote_count": 1, "reply_count": 2}}]})))
    n = nets(r, desk)["x"]
    assert n.post(POST)["id"] == "77"
    assert r.find("/media/upload/initialize")[0]["body"]["total_bytes"] == len(b"FILM" * 10)
    assert r.find("/media/upload/123/append")[0]["body"]["segment_index"] == 0
    assert r.find("api.x.com/2/tweets", "POST")[0]["body"] == {"text": "Headline here\n\n" + POST["link"], "media": {"media_ids": ["123"]}}
    assert n.metrics("77") == {"views": 900, "likes": 4, "shares": 2, "replies": 2}
    connect(desk, "linkedin", external_id="urn:li:organization:123")
    r = Router(("POST", "videos?action=initializeUpload", (200, {"value": {"video": "urn:li:video:V", "uploadToken": "", "uploadInstructions": [
        {"firstByte": 0, "lastByte": 19, "uploadUrl": "https://www.linkedin.com/upload/1"},
        {"firstByte": 20, "lastByte": 39, "uploadUrl": "https://www.linkedin.com/upload/2"}]}})),
        ("PUT", "/upload/1", (200, {}, {"etag": "one"})), ("PUT", "/upload/2", (200, {}, {"etag": "two"})),
        ("POST", "videos?action=finalizeUpload", (200, {})), ("GET", "/rest/videos/", (200, {"status": "AVAILABLE"})),
        ("POST", "api.linkedin.com/rest/posts", (201, {}, {"x-restli-id": "urn:li:share:9"})))
    out = nets(r, desk)["linkedin"].post(POST)
    assert out["id"] == "urn:li:share:9"
    assert r.find("/upload/1")[0]["raw"] == (b"FILM" * 10)[:20]
    assert r.find("/upload/2")[0]["raw"] == (b"FILM" * 10)[20:40]
    assert r.find("videos?action=finalizeUpload")[0]["body"]["finalizeUploadRequest"]["uploadedPartIds"] == ["one", "two"]
    body = r.find("api.linkedin.com/rest/posts")[0]["body"]
    assert body["author"] == "urn:li:organization:123" and body["content"]["media"]["id"] == "urn:li:video:V"
    assert POST["link"] in body["commentary"]


def test_youtube_uploads_the_vertical_film_as_a_short(desk):
    connect(desk, "youtube", settings={"privacy": "unlisted"})
    r = Router(("POST", "upload/youtube/v3/videos", (200, {}, {"Location": "https://upload.example/session1"})), ("PUT", "upload.example/session1", (200, {"id": "VID"})),
               ("GET", "videos?part=statistics", (200, {"items": [{"statistics": {"viewCount": "120", "likeCount": "7", "commentCount": "2"}}]})))
    n = nets(r, desk)["youtube"]
    out = n.post(POST)
    assert out == {"id": "VID", "url": "https://youtube.com/shorts/VID", "pending": True}
    start = r.calls[0]
    assert start["body"]["snippet"]["title"].endswith("#Shorts") and start["body"]["status"]["privacyStatus"] == "unlisted" and POST["link"] in start["body"]["snippet"]["description"]
    assert r.calls[1]["raw"] == b"FILM" * 10
    assert n.metrics("VID") == {"views": 120, "likes": 7, "shares": 0, "replies": 2}


def test_pinterest_uploads_a_video_pin_to_the_chosen_board(desk):
    assert "boards:write" in oauth.LOGINS["pinterest"].scopes
    connect(desk, "pinterest", settings={"choices": [{"id": "B1", "name": "News"}, {"id": "B2", "name": "AI"}], "choice": "B2"})
    r = Router(("POST", "/v5/media", (200, {"media_id": "M1", "upload_url": "https://pinterest-media-upload.s3.amazonaws.com/", "upload_parameters": {"key": "k"}})),
               ("POST", "pinterest-media-upload.s3.amazonaws.com", (204, {})), ("GET", "/v5/media/M1", (200, {"status": "succeeded"})),
               ("POST", "/v5/pins", (201, {"id": "PIN"})), ("GET", "analytics", (200, {"all": {"summary_metrics": {"IMPRESSION": 50, "SAVE": 3}}})))
    n = nets(r, desk)["pinterest"]
    assert n.post(POST)["url"] == "https://www.pinterest.com/pin/PIN/"
    assert b'filename="bought.mp4"' in r.find("pinterest-media-upload")[0]["raw"]
    b = r.find("/v5/pins")[0]["body"]
    assert b["board_id"] == "B2" and b["link"] == POST["link"] and b["media_source"] == {"source_type": "video_id", "media_id": "M1", "cover_image_url": POST["media"]["poster"]}
    assert n.metrics("PIN") == {"views": 50, "likes": 3, "shares": 0, "replies": 0}


def test_pinterest_processing_retry_reuses_the_uploaded_media(desk):
    connect(desk, "pinterest", settings={"choices": [{"id": "B1", "name": "News"}], "choice": "B1"})
    desk.execute("INSERT INTO social_posts (id, issue, platform, kind, scheduled_at, status, token, text, link, target, media, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                 (1, "2026-12-05", "pinterest", "video", "2026-12-05T06:30:00Z", "sending", "token1", POST["text"], POST["link"], POST["link"], json.dumps(POST["media"]), "2026-12-05T06:30:00Z"))
    pending = Router(("POST", "/v5/media", (200, {"media_id": "M1", "upload_url": "https://pinterest-media-upload.s3.amazonaws.com/", "upload_parameters": {"key": "k"}})),
                     ("POST", "pinterest-media-upload.s3.amazonaws.com", (204, {})),
                     ("GET", "/v5/media/M1", (200, {"status": "processing"})))
    with pytest.raises(pf.PostError, match="still processing"):
        nets(pending, desk)["pinterest"].post({**POST, "id": 1})
    saved = json.loads(desk.execute("SELECT media FROM social_posts WHERE id=1").fetchone()[0])
    assert saved["pinterest_media_id"] == "M1"
    ready = Router(("GET", "/v5/media/M1", (200, {"status": "succeeded"})),
                   ("POST", "/v5/pins", (201, {"id": "PIN"})))
    assert nets(ready, desk)["pinterest"].post({**POST, "id": 1, "media": saved})["id"] == "PIN"
    assert not ready.find("/v5/media", "POST")


def test_facebook_posts_the_film_by_address_with_the_page_token(desk):
    connect(desk, "facebook", settings={"choices": [{"id": "P1", "name": "Bought", "token": "PT1"}], "choice": "P1"})
    r = Router(("GET", "/me?", (200, {"id": "P1", "name": "Bought"})),
               ("POST", "/P1/videos", (200, {"id": "V1"})), ("GET", "/V1?", (200, {"views": 40, "likes": {"summary": {"total_count": 5}}, "comments": {"summary": {"total_count": 1}}})))
    n = nets(r, desk)["facebook"]
    assert n.post(POST)["url"] == "https://www.facebook.com/P1/videos/V1"
    assert r.calls[0]["headers"]["Authorization"] == "Bearer PT1" and q(r.calls[0]["url"]) == {"fields": "id"}
    f = formdata(r.calls[1])
    assert f["file_url"] == POST["media"]["video"] and f["access_token"] == "PT1"
    assert n.metrics("V1") == {"views": 40, "likes": 5, "shares": 0, "replies": 1}
    assert "access_token" not in q(r.calls[-1]["url"])
    assert r.calls[-1]["headers"]["Authorization"] == "Bearer PT1"


def test_facebook_page_outlasts_the_parent_login_without_rewriting_the_saved_grant(desk):
    connect(desk, "facebook", expires_in=-3600,
            settings={"choice": "P1", "choices": [{"id": "P1", "name": "Bought", "token": "page-grant"}]})
    saved = accounts.get(desk, "facebook")
    seen = Router(("GET", "/me?", (200, {"id": "P1"})), ("POST", "/P1/videos", (200, {"id": "V1"})))
    n = nets(seen, desk)
    row = status.row(desk, "facebook", NOW, SITE, n)
    assert row["state"] == "connected" and row["expires"] is None and "page-grant" not in json.dumps(row)
    assert pf.check_account(n["facebook"]) == "Bought"
    assert n["facebook"].post(POST)["id"] == "V1"
    assert len(seen.find("/me?")) == 2 and len(seen.find("/videos", "POST")) == 1
    assert all(c["headers"]["Authorization"] == "Bearer page-grant" for c in seen.find("/me?"))
    assert formdata(seen.calls[-1])["access_token"] == "page-grant"
    assert accounts.get(desk, "facebook") == saved


@pytest.mark.parametrize("choices", [[], [{"id": "P1"}], [{"id": "P1", "token": " "}],
                                     [{"id": "P2", "token": "other"}], [{"id": "P1", "token": "a"}, {"id": "P1", "token": "b"}]])
def test_facebook_never_falls_back_to_user_or_ambiguous_grant(desk, choices):
    connect(desk, "facebook", settings={"choice": "P1", "choices": choices})
    n = nets(Router(), desk)
    assert status.row(desk, "facebook", NOW, SITE, n)["state"] == "blocked"
    with pytest.raises(pf.PostError, match="verified Bought"):
        n["facebook"].post(POST)


@pytest.mark.parametrize("code,body", [(200, {"id": "P2"}), (200, {}), (401, {"error": {"message": "do-not-log-this"}}),
                                      (429, {}), (503, {})])
def test_facebook_live_check_refuses_upload_when_identity_is_unconfirmed(desk, code, body):
    connect(desk, "facebook", expires_in=-3600,
            settings={"choice": "P1", "choices": [{"id": "P1", "name": "Bought", "token": "page-grant"}]})
    seen = Router(("GET", "/me?", (code, body)))
    with pytest.raises(pf.PostError, match="Page") as exc:
        nets(seen, desk)["facebook"].post(POST)
    assert len(seen.calls) == (2 if code >= 500 else 1)
    assert "do-not-log-this" not in str(exc.value) and "page-grant" not in str(exc.value)


def test_explicit_facebook_page_expiry_and_reconnect_are_honoured(desk):
    connect(desk, "facebook", expires_in=-3600,
            settings={"choice": "P1", "choices": [{"id": "P1", "token": "tok"}]})
    with pytest.raises(pf.PostError, match="sign-in ended"):
        nets(Router(), desk)["facebook"].post(POST)
    accounts.set_settings(desk, "facebook", {"choices": [{"id": "P1", "token": "another"}]})
    with pytest.raises(pf.PostError, match="connected again"):
        nets(Router(), desk)["facebook"].post(POST)


@pytest.mark.parametrize("grant", [None, "", "USER"])
def test_meta_without_a_distinct_page_credential_preserves_existing_connection(desk, grant):
    connect(desk, "facebook", settings={"choice": "P1", "choices": [{"id": "P1", "token": "old"}]})
    old = accounts.get(desk, "facebook")
    router = Router(("GET", "oauth/access_token", (200, {"access_token": "USER", "expires_in": 5000000})),
                    ("GET", "/me/accounts", (200, {"data": [{"id": "P1", "name": "Bought", "access_token": grant}]})))
    with pytest.raises(pf.PostError, match="separate"):
        oauth.connect(desk, NOW, "meta", SITE, "CODE", None, router)
    assert accounts.get(desk, "facebook") == old


def test_instagram_makes_a_reel_waits_for_processing_then_publishes(desk):
    connect(desk, "instagram", settings={"choices": [{"id": "I1", "name": "@b", "token": "PT1", "page_id": "P1"}], "choice": "I1"})
    status_calls = [{"status_code": "IN_PROGRESS"}, {"status_code": "FINISHED"}]
    r = Router(("POST", "/I1/media_publish", (200, {"id": "M1"})), ("POST", "/I1/media", (200, {"id": "C1"})), ("GET", "/C1?", lambda c: (200, status_calls.pop(0))),
               ("GET", "/M1?", (200, {"permalink": "https://instagram.com/reel/x/"})),
               ("GET", "/M1/insights", (200, {"data": [{"name": "views", "values": [{"value": 300}]}, {"name": "likes", "values": [{"value": 20}]}, {"name": "comments", "values": [{"value": 2}]}, {"name": "shares", "values": [{"value": 4}]}]})))
    n = nets(r, desk)["instagram"]
    out = n.post(POST)
    assert out == {"id": "M1", "url": "https://instagram.com/reel/x/"}
    f = formdata(r.find("/I1/media", "POST")[0])
    assert f["media_type"] == "REELS" and f["video_url"] == POST["media"]["reel"] and "bought.media" in f["caption"]
    assert n.metrics("M1") == {"views": 300, "likes": 20, "shares": 4, "replies": 2}
    for call in r.calls:
        if call["method"] == "GET":
            assert "access_token" not in q(call["url"])
            assert call["headers"]["Authorization"] == "Bearer PT1"


def test_instagram_reports_a_film_it_cannot_process(desk):
    connect(desk, "instagram", settings={"choices": [{"id": "I1", "name": "@b", "token": "T"}], "choice": "I1"})
    r = Router(("POST", "/I1/media", (200, {"id": "C1"})), ("GET", "/C1?", (200, {"status_code": "ERROR"})))
    with pytest.raises(pf.PostError, match="ERROR"):
        nets(r, desk)["instagram"].post(POST)


def test_threads_posts_the_vertical_film_and_reads_insights(desk):
    connect(desk, "threads", external_id="T1")
    r = Router(("POST", "/T1/threads_publish", (200, {"id": "TP"})), ("POST", "/T1/threads", (200, {"id": "TC"})), ("GET", "/TC?", (200, {"status": "FINISHED"})),
               ("GET", "/TP?fields=permalink", (200, {"permalink": "https://threads.net/@b/post/x"})),
               ("GET", "/TP/insights", (200, {"data": [{"name": "views", "values": [{"value": 90}]}, {"name": "likes", "values": [{"value": 9}]}, {"name": "replies", "values": [{"value": 1}]},
                                                       {"name": "reposts", "values": [{"value": 2}]}, {"name": "quotes", "values": [{"value": 1}]}]})))
    n = nets(r, desk)["threads"]
    assert n.post(POST)["id"] == "TP"
    f = formdata(r.find("/T1/threads", "POST")[0])
    assert f["media_type"] == "VIDEO" and f["video_url"] == POST["media"]["reel"]
    assert n.metrics("TP") == {"views": 90, "likes": 9, "shares": 3, "replies": 1}
    assert all(c["url"].startswith("https://graph.threads.com/") and "access_token" not in c["url"] for c in r.calls)


@pytest.mark.parametrize("state", ["IN_PROGRESS", None])
def test_threads_never_publishes_an_unready_video(desk, state):
    connect(desk, "threads", external_id="T1")
    r = Router(("POST", "/T1/threads", (200, {"id": "C"})), ("GET", "/C?", (200, {"status": state})))
    with pytest.raises(pf.PostError, match="still processing"):
        nets(r, desk)["threads"].post(POST)
    assert not r.find("/threads_publish")
    assert len(r.find("/C?")) == 5


@pytest.mark.parametrize("platform,endpoint", [("threads", "threads"), ("instagram", "media")])
def test_slow_video_uses_one_upload_and_publishes_once_after_processing(desk, platform, endpoint):
    connect(desk, platform, external_id="T1")
    states = iter(["IN_PROGRESS"] * 4 + ["FINISHED"])
    delays = []

    def status_call(call):
        value = next(states)
        return 200, {"status": value, "status_code": value}

    r = Router(("POST", f"/T1/{endpoint}_publish", (200, {"id": "P"})), ("POST", f"/T1/{endpoint}", (200, {"id": "C"})),
               ("GET", "/C?", status_call), ("GET", "/P?", (200, {"permalink": "https://example.org/P"})))
    net = nets(r, desk)[platform]
    net.sleep = delays.append
    assert net.post(POST)["id"] == "P"
    assert delays == [60] * 5
    assert [c["url"].split("/")[-1] for c in r.calls if c["method"] == "POST"] == [endpoint, endpoint + "_publish"]


def test_meta_already_published_is_not_reposted():
    with pytest.raises(pf.PostError, match="already published"):
        pf._wait_for_video("Threads", lambda: "PUBLISHED", lambda delay: None)


@pytest.mark.parametrize("platform,endpoint", [("threads", "threads"), ("instagram", "media")])
def test_a_link_lookup_failure_keeps_the_published_video_id(desk, platform, endpoint):
    connect(desk, platform, external_id="T1")
    r = Router(("POST", f"/T1/{endpoint}_publish", (200, {"id": "P"})), ("POST", f"/T1/{endpoint}", (200, {"id": "C"})),
               ("GET", "/C?", (200, {"status": "FINISHED", "status_code": "FINISHED"})), ("GET", "/P?", (503, {})))
    assert nets(r, desk)[platform].post(POST) == {"id": "P", "url": None}
    assert len(r.find("_publish", "POST")) == 1


def test_reddit_submits_a_link_and_reports_refusals(desk):
    connect(desk, "reddit", settings={"subreddit": "u_bought"})
    r = Router(("POST", "api/submit", (200, {"json": {"errors": [], "data": {"id": "abc", "name": "t3_abc", "url": "https://reddit.com/r/x/abc"}}})),
               ("GET", "api/info", (200, {"data": {"children": [{"data": {"score": 12, "num_comments": 3}}]}})))
    n = nets(r, desk)["reddit"]
    with pytest.raises(pf.PostError, match="No link"):
        n.post(POST)
    assert not r.calls
    link_only = {**POST, "media": {"title": "Text announcement"}}
    assert n.post(link_only)["id"] == "t3_abc"
    f = formdata(r.calls[0])
    assert f["sr"] == "u_bought" and f["kind"] == "link" and f["url"] == POST["link"] and "User-Agent" in r.calls[0]["headers"]
    assert n.metrics("t3_abc") == {"views": None, "likes": 12, "shares": 0, "replies": 3}
    r = Router(("POST", "api/submit", (200, {"json": {"errors": [["SUBREDDIT_NOTALLOWED", "you aren't allowed to post there.", "sr"]]}})))
    with pytest.raises(pf.PostError, match="aren't allowed"):
        nets(r, desk)["reddit"].post(link_only)


def test_tiktok_uploads_the_film_privately_until_audited(desk):
    connect(desk, "tiktok")
    r = Router(("POST", "post/publish/video/init", (200, {"data": {"publish_id": "PID", "upload_url": "https://up.tiktok.example/u"}})), ("PUT", "up.tiktok.example/u", (201, {})),
               ("POST", "post/publish/status/fetch", (200, {"data": {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [7123]}})),
               ("POST", "video/query", (200, {"data": {"videos": [{"view_count": 500, "like_count": 40, "comment_count": 3, "share_count": 6}]}})))
    n = nets(r, desk)["tiktok"]
    assert n.post(POST)["restricted"] is True
    init = r.calls[0]["body"]
    assert init["post_info"]["privacy_level"] == "SELF_ONLY" and init["source_info"] == {"source": "FILE_UPLOAD", "video_size": 40, "chunk_size": 40, "total_chunk_count": 1}
    assert r.find("up.tiktok.example")[0]["headers"]["Content-Range"] == "bytes 0-39/40"
    assert n.metrics("7123") == {"views": 500, "likes": 40, "shares": 6, "replies": 3} and n.metrics("PID") is None


def test_snapchat_is_manual_and_telegram_is_not_registered(desk):
    all_ = nets(Router(), desk)
    assert all_["snapchat"].manual and all_["snapchat"].configured()
    with pytest.raises(pf.PostError):
        all_["snapchat"].post(POST)
    assert "telegram" not in all_ and set(all_) == set(store.PLATFORMS)


# ---------------------------------------------------------------- desk status

def test_status_tells_what_is_missing_and_what_to_do_next(desk, monkeypatch):
    for k in ("BOUGHT_TIKTOK_CLIENT_KEY", "CONNECT_DISCORD_WEBHOOK_URL", "CONNECT_BLUESKY_HANDLE", "BOUGHT_X_ACCESS_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("BOUGHT_PINTEREST_APP_ID", "")
    n = nets(Router(), desk)
    rows = {r["platform"]: r for r in status.rows(desk, NOW, SITE, n)}
    assert rows["tiktok"]["state"] == "blocked" and not rows["tiktok"]["needs"]
    assert "approved publishing partner" in rows["tiktok"]["detail"]
    assert not any(rows["tiktok"][k] for k in ("can_connect", "can_check", "callback"))
    assert rows["pinterest"]["state"] == "app_missing"
    assert rows["x"]["state"] == "not_connected" and rows["x"]["can_connect"] and rows["x"]["callback"] == f"{SITE}/oauth/x/callback"
    assert rows["discord"]["state"] == "keys_missing" and rows["bluesky"]["needs"] == ["CONNECT_BLUESKY_HANDLE", "CONNECT_BLUESKY_APP_PASSWORD"]
    assert rows["snapchat"]["state"] == "manual"
    assert rows["facebook"]["callback"] == rows["instagram"]["callback"] == f"{SITE}/oauth/meta/callback"
    connect(desk, "linkedin", expires_in=86400 * 3)
    connect(desk, "x", expires_in=3600)
    rows = {r["platform"]: r for r in status.rows(desk, NOW, SITE, nets(Router(), desk))}
    assert rows["linkedin"]["state"] == "expiring" and rows["x"]["state"] == "connected"


def test_youtube_long_roundup_is_not_labeled_a_short(desk):
    connect(desk, 'youtube')
    r = Router(('POST', 'upload/youtube/v3/videos', (200, {}, {'Location':'https://upload.example/session1'})),
               ('PUT','upload.example/session1',(200,{'id':'LONG'})))
    post = {**POST, 'media':{**POST['media'],'duration_s':207,'portrait':True}}
    out=nets(r,desk)['youtube'].post(post)
    assert out['url']=='https://youtu.be/LONG'
    assert '#Shorts' not in r.calls[0]['body']['snippet']['title']
