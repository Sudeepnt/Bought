"""Offline tests for the approved profile-only Instagram API transport."""
import json
import os
import sqlite3
import stat
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from pipeline import server, social_pages
from pipeline.social import accounts, brand, instagram_relay as ig, platforms, run, status, store

NOW = datetime(2027, 1, 2, 9, 0, tzinfo=timezone.utc)
PID = "1" * 24
TEST_KEY = "test_fixture_" + "k" * 44
AID, JOB, REEL = "2" * 24, "3" * 24, "17990000000000001"
REF = "bought-ig-2027-01-02-2"
PERMALINK = "https://www.instagram.com/reel/test-receipt/"


def verify_result():
    return {"user": {"email": brand.YOUTUBE_LOGIN}, "key": {"permission": "read-write",
            "scope": "profiles", "profileIds": [PID], "disabledResourceGroups": sorted(ig.DISABLED)}}


def test_no_setup_without_server_permission(monkeypatch, tmp_path):
    monkeypatch.setattr(ig, "STAGE", tmp_path)
    monkeypatch.setattr(ig, "ENABLE", tmp_path / "missing")
    assert not ig.setup_open(NOW)
    with pytest.raises(ig.RelayError):
        ig.stage_key(NOW, TEST_KEY)
    assert not (tmp_path / "key").exists()
    gate = SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_uid=0, st_mtime=NOW.timestamp())
    monkeypatch.setattr(ig, "ENABLE", SimpleNamespace(lstat=lambda: gate))
    assert ig.setup_open(NOW)
    gate.st_mtime -= 1200
    assert not ig.setup_open(NOW)
    gate.st_mtime = NOW.timestamp()
    os.chmod(tmp_path, 0o755)
    assert not ig.setup_open(NOW)


def test_credentials_are_write_once_and_never_echoed(tmp_path, monkeypatch):
    monkeypatch.setattr(ig, "STAGE", tmp_path)
    monkeypatch.setattr(ig, "setup_open", lambda now: True)
    handler = SimpleNamespace(_redirect=str, _send=lambda html, *a: html,
                              app=SimpleNamespace(password_ok=lambda k: k == "autofill"))
    def post(text):
        return server._social_post_impl(handler, "/admin/social/instagram-setup", {"relay_key": text}, None, NOW)
    assert 'type="password"' in social_pages.instagram_setup(False)
    with pytest.raises(ValueError, match="Clear autofill"):
        post("autofill")
    assert post(TEST_KEY) == "/admin/social/instagram-setup"
    assert TEST_KEY not in post(TEST_KEY + "changed")
    assert (tmp_path / "key").read_text() == TEST_KEY
    assert stat.S_IMODE((tmp_path / "key").stat().st_mode) == 0o600
    monkeypatch.setattr(ig, "login_url", lambda now: "https://www.instagram.com/oauth/?a=1&b=2")
    body = server._social_post_impl(handler, "/admin/social/instagram-setup", {"action": "connect"}, None, NOW)
    assert 'rel="noopener noreferrer"' in body and 'href="https://www.instagram.com/oauth/?a=1&amp;b=2"' in body
    assert TEST_KEY not in body


@pytest.mark.parametrize("failure", ["profiles", "features", "account", "redirect", "platform", None])
def test_connect_only_brand_and_posting(tmp_path, monkeypatch, failure):
    monkeypatch.setattr(ig, "STAGE", tmp_path)
    monkeypatch.setattr(ig, "setup_open", lambda now: True)
    ig.stage_key(NOW, TEST_KEY)
    data = verify_result()
    if failure == "profiles":
        data["key"]["profileIds"].append("2" * 24)
    if failure == "features":
        data["key"]["disabledResourceGroups"].remove("messages")
    if failure == "account":
        data["user"]["email"] = "elsewhere@example.org"
    url = "https://www.instagram.com/oauth/authorize"
    def call(key, method, path, body=None):
        assert key == TEST_KEY
        if path == "/auth/verify":
            assert method == "GET"
            return data
        assert (method, path) == ("POST", "/connections")
        assert body == {"profileId": PID, "platform": "instagram", "loginMethod": "instagram_login",
                        "expectedUsername": "boughtmediahq", "scopes": ["posting"]}
        return {"platform": "facebook" if failure == "platform" else "instagram", "profileId": PID,
                "status": "awaiting_authorization",
                "authUrl": "https://www.instagram.com@wrong.example/" if failure == "redirect" else url}
    monkeypatch.setattr(ig, "api", call)
    if not failure:
        assert ig.login_url(NOW) == url
    else:
        with pytest.raises(ig.RelayError) as err:
            ig.login_url(NOW)
        assert TEST_KEY not in str(err.value)


@pytest.fixture
def queue(monkeypatch):
    db = sqlite3.connect(":memory:", isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE issues (date, state, live_at)")
    db.execute("INSERT INTO issues VALUES ('2027-01-02', 'live', '2027-01-02T04:00:00Z')")
    store.save_settings(db, {"auto_post": "1"})
    uid = brand.IDS["instagram"]
    accounts.save(db, NOW, "instagram", name="@boughtmediahq", external_id=uid, access_token="fixture",
                  settings={"choice": uid, "choices": [{"id": uid}], "ig_transport": "zernio"})
    store.add_post(db, NOW, "https://bought.media", "2027-01-02", "instagram", "roundup", "film", "caption",
                   "https://bought.media/#brief-2027-01-02-2", {"video": "film", "reel": "film"},
                   {"position": "2", "has_video": "1", "delivery_mode": "scheduled"}, NOW)
    net = platforms.Instagram(request=lambda *a, **k: pytest.fail("Unexpected direct Meta send"), desk=db, now=NOW)
    monkeypatch.setattr(ig, "credentials", lambda: (TEST_KEY, PID, AID))
    monkeypatch.setattr(ig, "payload", lambda *a: {"externalId": REF, "content": "caption"})
    q = SimpleNamespace(db=db, nets={"instagram": net}, writes=0, posts=[], live=[],
                        row=lambda: db.execute("SELECT * FROM social_posts").fetchone(),
                        broken="", state="published", timeout=False)

    def fake(key, method, path, body=None, dedupe=None):
        assert key == TEST_KEY
        if path == "/auth/verify":
            return verify_result()
        if path == "/accounts?include=permissions":
            return {"pagination": {"nextCursor": None}, "data": [{
                "platform": "instagram", "id": AID, "profileId": PID, "username": "boughtmediahq",
                "platformUserId": "someone_else" if q.broken == "identity" else ig.PROFILE_USER,
                "isActive": True, "isEnabled": True, "needsReconnection": False, "status": "connected",
                "platformStatus": "active", "requestedScopeAreas": ["posting"], "permissions": sorted(ig.ACCESS)}]}
        if path.endswith("/health"):
            return dict(platform="instagram", id=AID, profileId=PID, username="boughtmediahq", tokenValid=True,
                        needsReconnect=False, canPost=q.broken != "auth", scopeAreas={"posting": "granted"})
        if path == "/posts/validations":
            return {"valid": q.broken != "media", "issues": [], "destinations": [{"platform": "instagram"}]}
        if path == "/posts?externalId=" + REF:
            return {"data": q.posts, "pagination": {"nextCursor": None}}
        if path == f"/accounts/{AID}/posts?limit=25":
            return {"data": q.live, "pagination": {"nextCursor": None}}
        if path == "/posts/" + JOB:
            return q.posts[0]
        assert (method, path) == ("POST", "/posts") and dedupe and q.row()["status"] == "submitted"
        q.writes += 1
        q.posts.append({"id": JOB, "externalId": REF, "content": "caption", "profileId": None,
                        "mediaItems": [{"type": "video", "url": "film"}],
                        "platforms": [dict(platform="instagram", accountId=AID, profileId=PID, status=q.state,
                                           platformPostId=REEL, platformPostUrl=PERMALINK)]})
        if q.timeout:
            raise TimeoutError(TEST_KEY)
        return q.posts[0]
    monkeypatch.setattr(ig, "api", fake)
    yield q
    db.close()


def feed_item():
    return dict(id=REEL, platform="instagram", mediaType="video", permalink=PERMALINK,
                message="caption", createdTime=store.stamp(NOW + timedelta(seconds=31)))


@pytest.mark.parametrize("timeout", [True, False])
def test_server_worker_recovers_by_reference_without_replaying(queue, timeout):
    q = queue
    q.timeout = timeout
    stale = q.row()
    run.post_due(q.db, NOW, q.nets)
    assert q.writes == 1 and q.row()["status"] == "submitted" and q.row()["external_id"] == REF
    assert TEST_KEY not in str(dict(q.row()))
    assert run.post_one(q.db, stale, NOW, q.nets) == "waiting"
    run.post_due(q.db, NOW + timedelta(minutes=1), q.nets)
    assert q.row()["status"] == "submitted" and not q.row()["posted_at"]
    q.live.append(feed_item())
    run.post_due(q.db, NOW + timedelta(minutes=2), q.nets)
    assert q.writes == 1 and q.row()["status"] == "posted"
    assert q.row()["url"] == PERMALINK and q.row()["external_id"] == REEL
    assert json.loads(q.row()["features"])["ig_verified"] is True
    assert status.delivery_summary([q.row()], [], store.settings(q.db))["total"] == 1


@pytest.mark.parametrize("broken", ["identity", "auth", "media", "old_job", "duplicate", "unknown_video",
                                      "paused", "too_early", "stale"])
def test_hold_before_send(queue, broken):
    q = queue
    q.broken = broken
    if broken == "old_job":
        q.posts.append({"id": JOB})
    if broken in ("duplicate", "unknown_video"):
        q.live.append({**feed_item(), "message": "caption" if broken == "duplicate" else "other video"})
    if broken == "paused":
        store.save_settings(q.db, {"auto_post": "0"})
    if broken == "too_early":
        q.db.execute("UPDATE social_posts SET scheduled_at='2027-01-02T10:30:00Z'")
    if broken == "stale":
        q.db.execute("UPDATE issues SET state='draft'")
    run.post_one(q.db, q.row(), NOW, q.nets)
    assert not q.writes and q.row()["status"] not in ("posted", "submitted")


@pytest.mark.parametrize("problem", ["failed", "pending", "account", "profile", "media", "text", "wrong_video", "photo", "wrong_link"])
def test_require_native_instagram_receipt(queue, problem):
    q = queue
    if problem in ("failed", "pending"):
        q.state = problem
    run.post_due(q.db, NOW, q.nets)
    q.live.append(feed_item())
    if problem == "account":
        q.posts[0]["platforms"][0]["accountId"] = "elsewhere"
    if problem == "profile":
        q.posts[0]["platforms"][0]["profileId"] = None
    if problem == "media":
        q.posts[0]["mediaItems"][0]["url"] = "wrong-movie"
    if problem == "text":
        q.live[0]["message"] = "other"
    if problem == "wrong_video":
        q.live[0]["id"] = "123"
    if problem == "photo":
        q.live[0]["mediaType"] = "image"
    if problem == "wrong_link":
        q.live[0]["permalink"] = "https://not-instagram.example/reel/test-receipt/"
    run.post_due(q.db, NOW + timedelta(minutes=2), q.nets)
    assert q.writes == 1 and q.row()["status"] != "posted" and not q.row()["url"]
    assert status.delivery_summary([q.row()], [], store.settings(q.db))["total"] == 0
