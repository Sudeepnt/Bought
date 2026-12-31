"""Offline checks for the approval-gated, brand-only Reddit channel."""
import json
import sqlite3
from contextlib import nullcontext
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from pipeline.social import accounts, brand, oauth, platforms as pf, reddit_video, run, session, status, store


NOW = datetime(2027, 1, 1, 4, tzinfo=timezone.utc)
SITE = "https://bought.media"
DAY = "2027-01-01"
HANDLE = brand.REDDIT_PROFILE


@pytest.fixture
def setup(monkeypatch):
    d = sqlite3.connect(":memory:")
    d.row_factory = sqlite3.Row
    store.save_settings(d, {"auto_post": "1"})
    monkeypatch.setenv("BOUGHT_REDDIT_USERNAME", HANDLE)
    monkeypatch.setenv("BOUGHT_REDDIT_CLIENT_ID", "fixture")
    monkeypatch.setenv("BOUGHT_REDDIT_CLIENT_SECRET", "fixture-only")
    monkeypatch.setenv("BOUGHT_REDDIT_PROFILE_VIDEO_APPROVED", "1")
    accounts.save(d, NOW, "reddit", external_id=HANDLE, name="u/" + HANDLE, access_token="fixture",
                  refresh_token="fixture-refresh", settings={"subreddit": "u_" + HANDLE})
    store.add_post(d, NOW, SITE, DAY, "reddit", "roundup", "film1", "Briefing", f"{SITE}/#brief-{DAY}-1",
                   {"title": "Business", "video": f"{SITE}/issues/{DAY}/shot-1.mp4",
                    "poster": f"{SITE}/issues/{DAY}/shot-1.jpg"},
                   {"position": "1", "has_video": "1", "delivery_mode": "scheduled"}, NOW)
    ctx = SimpleNamespace(signed_in=HANDLE, posts=[], fetches=[], receipt="a12bc")
    ctx.info = {"name": "t3_a12bc", "author": HANDLE, "subreddit": "u_" + HANDLE, "subreddit_type": "user",
                "is_video": True, "media": {"reddit_video": {"transcoding_status": "completed",
                "fallback_url": "https://v.redd.it/film/DASH_1080.mp4", "has_audio": True}}}

    def send(title, **kwargs):
        ctx.posts.append((title, kwargs))
        if ctx.receipt is None:
            raise TimeoutError("do not log fixture-refresh")
        return SimpleNamespace(id=ctx.receipt)

    def profile(name):
        assert name == "u_" + HANDLE
        return SimpleNamespace(submit=send)

    def fake_client(**kwargs):
        assert kwargs["check_for_updates"] is False and kwargs["refresh_token"] == "fixture-refresh"
        return nullcontext(SimpleNamespace(user=SimpleNamespace(me=lambda: SimpleNamespace(name=ctx.signed_in)),
                                           subreddit=profile))

    def read(method, url, **kwargs):
        assert method == "GET" and url == "https://oauth.reddit.com/api/info?id=t3_a12bc&raw_json=1"
        return 200, {"data": {"children": [{"data": ctx.info}]}}, {}

    def fetch(url, cap):
        ctx.fetches.append(url)
        return b"0000ftypfilm" if url.endswith(".mp4") else b"\xff\xd8\xffcover"

    monkeypatch.setattr(reddit_video, "media_client", lambda: (fake_client, lambda data, name: (data, name)))
    yield d, ctx, {"reddit": pf.Reddit(read, d, NOW, fetch=fetch)}
    d.close()


def test_reddit_has_no_implicit_permission_from_credentials_or_source_access(setup, monkeypatch):
    d, ctx, nets = setup
    monkeypatch.delenv("BOUGHT_REDDIT_PROFILE_VIDEO_APPROVED")
    assert not oauth.app_ready("reddit") and not nets["reddit"].configured()
    assert status.row(d, "reddit", NOW, SITE, nets)["state"] == "blocked"
    d.execute("UPDATE social_accounts SET expires_at=?", (store.stamp(NOW),))
    assert not session.sweep(d, NOW, lambda *a, **k: pytest.fail("No refresh without approval"))
    with pytest.raises(pf.PostError, match="needs approval"):
        oauth.connect(d, NOW, "reddit", SITE, "unused", None, lambda *a, **k: pytest.fail("No OAuth request"))
    run.post_due(d, NOW, nets)
    assert not ctx.posts and not ctx.fetches and store.posts(d)[0]["status"] == "planned"


@pytest.mark.parametrize("reason", ["operator", "target", "wrong_day", "other_domain", "no_cover"])
def test_reddit_verifies_brand_and_film_before_upload(setup, reason):
    d, ctx, nets = setup
    media = json.loads(store.posts(d)[0]["media"])
    if reason == "operator":
        ctx.signed_in = "unrelated"
    if reason == "target":
        accounts.set_settings(d, "reddit", {"subreddit": "another"})
    if reason == "wrong_day":
        media["video"] = media["video"].replace(DAY, "2026-12-31")
    if reason == "other_domain":
        media["video"] = "https://other.example/issues/2027-01-01/film.mp4"
    if reason == "no_cover":
        media["poster"] = ""
    d.execute("UPDATE social_posts SET media=?", (json.dumps(media),))
    assert run.post_due(d, NOW, nets)["failed"] == 1
    assert not ctx.posts and not ctx.fetches


def test_reddit_handles_an_ambiguous_response_without_a_second_submission(setup):
    d, ctx, nets = setup
    ctx.receipt = None
    run.post_due(d, NOW, nets)
    run.post_due(d, NOW, nets)
    row = store.posts(d)[0]
    assert row["status"] == "restricted" and not row["external_id"] and len(ctx.posts) == 1
    assert "fixture-refresh" not in row["error"]


@pytest.mark.parametrize("receipt", ["removed", "different_user", "wrong_id", "private", "photo", "muted", "pending", "ok"])
def test_reddit_requires_a_native_receipt_on_the_brand_profile(setup, receipt):
    d, ctx, nets = setup
    run.post_due(d, NOW, nets)
    row = store.posts(d)[0]
    assert row["status"] == "submitted" and row["external_id"] == "t3_a12bc"
    title, kwargs = ctx.posts[0]
    assert DAY in title and "1/3" in title and row["link"] in kwargs["selftext"]
    assert kwargs["video"]["media"][1] == "bought.mp4" and kwargs["video"]["thumbnail"][1] == "bought.jpg"
    assert not kwargs["resubmit"] and "url" not in kwargs
    ctx.info.update({"removed": {"removed_by_category": "moderator"}, "different_user": {"author": "someone"},
                     "wrong_id": {"name": "t3_other"}, "private": {"subreddit_type": "private"},
                     "photo": {"is_video": False}}.get(receipt, {}))
    if receipt == "muted":
        ctx.info["media"]["reddit_video"]["has_audio"] = False
    if receipt == "pending":
        ctx.info["media"]["reddit_video"]["transcoding_status"] = "processing"
    run.post_due(d, NOW, nets)
    row = store.posts(d)[0]
    assert row["status"] == ("posted" if receipt == "ok" else "submitted" if receipt == "pending" else "restricted")
    assert len(ctx.posts) == 1
    assert status.delivery_summary([row], [], store.settings(d))["total"] == int(receipt == "ok")
    if receipt == "ok":
        assert row["url"] == f"https://www.reddit.com/user/{HANDLE}/comments/a12bc/"
        assert not status.delivery_summary([{**dict(row), "url": SITE}], [], store.settings(d))["total"]
