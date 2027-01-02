"""A system user must never redirect publishing, leak secrets, or broaden access."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest

from pipeline import desk as dk, server, social_pages
from pipeline.social import accounts, brand, instagram_service as service, learn, oauth, platforms, session, status, store

NOW = datetime(2026, 12, 31, 17, tzinfo=timezone.utc)
UID = "72381889991"
TEST = "fixture_generated_grant"


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_OUT", str(tmp_path / "out"))
    monkeypatch.setenv("BOUGHT_PUBLIC", str(tmp_path / "public"))
    monkeypatch.setenv("BOUGHT_META_APP_ID", "ourapp")
    monkeypatch.setenv("BOUGHT_META_APP_SECRET", "fixture_secret")
    monkeypatch.setenv("BOUGHT_INSTAGRAM_USERNAME", "@boughtmediahq")
    monkeypatch.setenv("BOUGHT_INSTAGRAM_SYSTEM_USER_ID", UID)
    database = dk.connect(tmp_path / "desk.db")
    for net in ("instagram", "facebook", "threads"):
        accounts.save(database, NOW, net, access_token="old_" + net)
    yield database
    database.close()


class Graph:
    def __init__(self, **data):
        self.data = dict(app_id="ourapp", user_id=UID, type="SYSTEM_USER", scopes=list(service.SCOPE),
                         is_valid=True, expires_at=0) | data
        self.account = {"id": brand.IDS["instagram"], "username": brand.HANDLES["instagram"]}
        self.quota = {"data": [{"quota_usage": 3}]}
        self.refreshes = 0
        self.failing = False
        self.current = TEST

    def __call__(self, method, url, headers, raw=None, body=None, timeout=None):
        assert body is None
        assert url.startswith(oauth.INSTAGRAM_GRAPH + "/")
        assert self.current not in url and "fixture_secret" not in url
        if url.endswith("/oauth/access_token"):
            assert method == "POST"
            self.refreshes += 1
            params = parse_qs(raw.decode())
            assert params["fb_exchange_token"] == [self.current]
            assert params["set_token_expires_in_60_days"] == ["true"]
            if self.failing:
                raise platforms.PostError("Forbidden " + TEST)
            self.current = "another_grant"
            self.data["expires_at"] += 55 * 86400
            return 200, {"access_token": self.current}, {}
        if url.endswith("/debug_token"):
            assert headers["Authorization"] == "Bearer ourapp|fixture_secret" and method == "POST"
            assert parse_qs(raw.decode()) == {"input_token": [self.current], "method": ["GET"]}
            return 200, {"data": self.data}, {}
        assert method == "GET" and headers["Authorization"] == "Bearer " + self.current
        if "/content_publishing_limit?" in url:
            return 200, self.quota, {}
        assert f"/{brand.IDS['instagram']}?" in url
        return 200, self.account, {}


def render(desk):
    rows = status.rows(desk, NOW, "https://bought.media", platforms.all_platforms(desk=desk, now=NOW))
    return social_pages.page([], rows, store.settings(desk), learn.analyse(desk, NOW), {})


def test_available_only_for_pinned_identity(desk, monkeypatch):
    monkeypatch.delenv("BOUGHT_INSTAGRAM_SYSTEM_USER_ID")
    assert 'name="system_token"' not in render(desk)
    with pytest.raises(ValueError):
        service.connect(desk, NOW, TEST, lambda *a, **kw: pytest.fail("No request without a pinned system user"))
    assert accounts.get(desk, "instagram")["access_token"] == "old_instagram"


@pytest.mark.parametrize("scopes,expect", [
    ([], "instagram_content_publish"), (list(service.SCOPE), "Business integration verified"),
    ([*service.SCOPE, "ads_management"], "additional permissions"),
])
def test_read_only_instagram_check(desk, monkeypatch, scopes, expect):
    graph = Graph(scopes=scopes, user_id="99887766")
    def request(method, url, **kwargs):
        assert TEST not in url
        if "/me/assigned_instagram_accounts?" in url:
            assert method == "GET" and kwargs["headers"]["Authorization"] == "Bearer " + TEST
            return 200, {"data": [graph.account]}, {}
        if "/me?fields=client_business_id" in url:
            return 200, {"client_business_id": "9876"}, {}
        return graph(method, url, **kwargs)

    monkeypatch.setattr(platforms, "http", request)
    before = accounts.get(desk, "instagram")
    handler = SimpleNamespace(_redirect=str, _send=str, app=SimpleNamespace(password_ok=lambda value: False))
    html = server._social_post_impl(handler, "/admin/social/instagram-check", {"system_token": TEST}, desk, NOW)
    assert expect in html and "saved connection is unchanged" in html and TEST not in html
    assert 'method="post" action="/admin/social/instagram-check"' in html and 'type="password"' in html
    assert accounts.get(desk, "instagram") == before
    with pytest.raises(ValueError):
        service.connect(desk, NOW, TEST, request)


@pytest.mark.parametrize("failure", [None, "wrong_owner", "employee", "no_ig", "wrong_asset", "extra",
                                     "wrong_id", "no_owner", "oauth_error", "invalid_code", "numeric_employee",
                                     "more", "expires", "quota", "broken_response", "wrong_app"])
def test_bought_portfolio_callback_pins_the_login_and_asset(desk, monkeypatch, failure):
    monkeypatch.setenv("BOUGHT_INSTAGRAM_VERIFY_PORTFOLIO", "1")
    monkeypatch.setenv("BOUGHT_META_INSTAGRAM_CONFIG_ID", "config")
    graph = Graph(scopes=[*service.SCOPE, "business_management"], user_id="99887766")
    if failure == "employee":
        graph.data["user_id"] = UID
    elif failure == "numeric_employee":
        graph.data["user_id"] = int(UID)
    elif failure in ("oauth_error", "invalid_code"):
        graph.data["scopes"] = []
    elif failure == "no_ig":
        graph.data["scopes"] = ["business_management"]
    elif failure == "extra":
        graph.data["scopes"].append("pages_manage_posts")
    elif failure == "wrong_app":
        graph.data["app_id"] = "another"
    elif failure == "expires":
        graph.data["expires_at"] = int(NOW.timestamp()) + 900
    elif failure == "quota":
        graph.quota = {}
    elif failure == "wrong_asset":
        graph.account["id"] = "other"

    def request(method, url, **kwargs):
        assert TEST not in url
        if url.endswith("/me?fields=client_business_id"):
            if failure == "broken_response":
                raise platforms.PostError("private " + TEST)
            if failure in ("oauth_error", "invalid_code"):
                code = 190 if failure == "oauth_error" else TEST
                return 400, {"error": {"code": code, "message": TEST}}, {}
            if failure == "no_owner":
                return 200, {"id": graph.data["user_id"]}, {}
            return 200, {"client_business_id": "other" if failure == "wrong_owner" else int(service.BOUGHT_PORTFOLIO),
                         "id": "333333" if failure == "wrong_id" else int(graph.data["user_id"])}, {}
        if "/me/assigned_instagram_accounts?" in url:
            data = {"data": [graph.account]}
            if failure == "more":
                data["paging"] = {"next": "private " + TEST}
            return 200, data, {}
        return graph(method, url, **kwargs)

    monkeypatch.setattr(oauth, "exchange", lambda *args: {"access_token": TEST})
    before = {key: accounts.get(desk, key) for key in ("facebook", "instagram", "threads")}

    def login():
        return oauth.connect(desk, NOW, "instagram", "https://bought.media", "test", None, request)

    if failure:
        with pytest.raises(oauth.InstagramConnectionError) as problem:
            login()
        assert TEST not in str(problem.value)
        if failure in ("oauth_error", "invalid_code", "no_ig"):
            assert "instagram_content_publish" in str(problem.value)
        if failure == "oauth_error":
            assert "Meta 190" in str(problem.value) and "No business management grant" in str(problem.value)
        assert all(accounts.get(desk, key) == row for key, row in before.items())
        return
    assert login() == ["instagram"]
    a = accounts.get(desk, "instagram")
    assert a["settings"]["client_business_id"] == service.BOUGHT_PORTFOLIO
    assert a["settings"]["system_user_id"] is None and a["settings"]["config_id"] == "config"
    assert accounts.selected(a)["token"] == TEST and set(a["scopes"].split()) == set(graph.data["scopes"])
    assert all(accounts.get(desk, key) == before[key] for key in ("facebook", "threads"))


def test_read_only_check_protects_credentials_and_owner_login(desk, monkeypatch):
    def error(*args, **kwargs):
        raise platforms.PostError("Unusable token " + TEST)
    assert TEST not in service.check_integration(TEST, error)
    handler = SimpleNamespace(_redirect=str, _send=str, app=SimpleNamespace(password_ok=lambda x: x == TEST))
    with pytest.raises(ValueError, match="Clear autofill"):
        server._social_post_impl(handler, "/admin/social/instagram-check", {"system_token": TEST}, desk, NOW)


def test_form_saves_only_instagram_and_never_echoes_the_grant(desk, monkeypatch):
    graph = Graph()
    monkeypatch.setattr(platforms, "http", graph)
    others = {k: accounts.get(desk, k) for k in ("threads", "facebook")}
    assert 'name="system_token"' not in render(desk)             # Connections is off the Social page (the owner, 1 January 2027); the route still saves
    handler = SimpleNamespace(_redirect=str, app=SimpleNamespace(password_ok=lambda value: False))
    result = server._social_post_impl(handler, "/admin/social/credentials",
        {"platform": "instagram", "system_token": TEST}, desk, NOW)
    a = accounts.get(desk, "instagram")
    assert brand.matches("instagram", a)
    assert TEST not in str(a["settings"]) and TEST not in render(desk) + result
    row = status.row(desk, "instagram", NOW, "https://bought.media", platforms.all_platforms(desk=desk, now=NOW))
    assert "Access is checked before every upload" in row["detail"]
    assert accounts.selected(a)["token"] == TEST and a["expires_at"] is None
    assert session.sweep(desk, NOW + timedelta(days=100), graph) == [] and not graph.refreshes
    assert all(accounts.get(desk, k) == v for k, v in others.items())


@pytest.mark.parametrize("platform,field", [
    ("instagram", "system_token"), ("bluesky", "app_password"),
    ("discord", "bot_token"), ("discord", "webhook"),
])
def test_social_form_does_not_forward_an_autofilled_desk_login(desk, monkeypatch, platform, field):
    def unexpected(*args, **kwargs):
        pytest.fail("An autofilled login reached a provider.")
    monkeypatch.setattr(platforms, "http", unexpected)
    monkeypatch.setattr(platforms.Net, "check", unexpected)
    handler = SimpleNamespace(_redirect=str, app=SimpleNamespace(password_ok=lambda value: value == "fixture-login"))
    path = "/admin/social/community" if field == "bot_token" else "/admin/social/credentials"
    for value in ("fixture-login", "  fixture-login "):
        with pytest.raises(ValueError, match="Clear autofill") as problem:
            server._social_post_impl(handler, path, {"platform": platform, field: value}, desk, NOW)
        assert "fixture-login" not in str(problem.value)
    assert accounts.get(desk, "instagram")["access_token"] == "old_instagram"


def test_changed_system_user_stops_dispatch_before_network_access(desk, monkeypatch):
    service.connect(desk, NOW, TEST, Graph())
    monkeypatch.setenv("BOUGHT_INSTAGRAM_SYSTEM_USER_ID", "93451746223")
    def unexpected(*args, **kwargs):
        pytest.fail("No credential may be used after the operator changes.")
    assert not session.instagram_ready(platforms.Instagram(desk=desk, now=NOW, request=unexpected), NOW, due=True)
    assert accounts.get(desk, "instagram")["status"] == "reconnect"


@pytest.mark.parametrize("patch", [
    {"user_id": "personal"}, {"app_id": "other"}, {"type": "USER"}, {"is_valid": False},
    {"expires_at": None}, {"data_access_expires_at": 100}, {"expires_at": int(NOW.timestamp())},
    {"scopes": []}, {"scopes": [*service.SCOPE, "ads_management"]}, {"scopes": [None, {}]},
    {"wrong_profile": True}, {"wrong_id": True}, {"quota_denied": True}])
def test_wrong_identity_permission_or_lifetime_is_never_saved(desk, patch):
    graph = Graph(**patch)
    if patch.get("wrong_profile"):
        graph.account["username"] = "other"
    if patch.get("wrong_id"):
        graph.account["id"] = "other"
    if patch.get("quota_denied"):
        graph.quota = {"error": {"code": 10, "message": TEST}}
    before = accounts.get(desk, "instagram")
    with pytest.raises(ValueError) as err:
        service.connect(desk, NOW, TEST, graph)
    assert TEST not in str(err.value)
    assert accounts.get(desk, "instagram") == before


def test_refresh_checks_scope_and_identity_and_prevents_duplicate_renewal(desk):
    graph = Graph(expires_at=int(NOW.timestamp()) + 60 * 86400)
    service.connect(desk, NOW, TEST, graph)
    late = NOW + timedelta(days=59)
    assert session.sweep(desk, NOW, graph) == []
    assert session.sweep(desk, late, graph) == ["instagram"]
    assert accounts.get(desk, "instagram")["access_token"] == "another_grant"
    assert session.sweep(desk, late, graph) == [] and graph.refreshes == 1


def test_expiring_grant_still_works_during_early_renewal_failure(desk):
    graph = Graph(expires_at=int(NOW.timestamp()) + 60 * 86400)
    service.connect(desk, NOW, TEST, graph)
    graph.failing = True
    late = NOW + timedelta(days=59)
    assert session.sweep(desk, late, graph) == []
    assert session.instagram_ready(platforms.Instagram(desk=desk, now=late, request=graph), late, due=True)
    assert session.sweep(desk, late + timedelta(minutes=1), graph) == [] and graph.refreshes == 1
    assert session.sweep(desk, NOW + timedelta(days=60), graph) == []
    a = accounts.get(desk, "instagram")
    assert a["status"] == "reconnect" and TEST not in a["error"]


def test_renewal_cannot_overwrite_concurrent_reconnect(desk):
    graph = Graph(expires_at=int(NOW.timestamp()) + 60 * 86400)
    service.connect(desk, NOW, TEST, graph)
    prior = accounts.get(desk, "instagram")
    accounts.save(desk, NOW, "instagram", access_token="changed")
    assert not service.renew(desk, NOW + timedelta(days=59), prior, graph)
    assert accounts.get(desk, "instagram")["access_token"] == "changed"
