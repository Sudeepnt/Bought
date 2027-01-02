"""Offline tests for the approved profile-only Instagram API transport."""
import os
import stat
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from pipeline import server, social_pages
from pipeline.social import brand, instagram_relay as ig

NOW = datetime(2027, 1, 2, 9, 0, tzinfo=timezone.utc)
PID = "1" * 24
TEST_KEY = "test_fixture_" + "k" * 44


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
