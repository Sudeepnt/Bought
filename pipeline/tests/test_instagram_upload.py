"""Real files on a mock Instagram connection. Never contact a live platform."""
import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from pipeline import desk
from pipeline.social import accounts, brand, instagram_upload, platforms as pf, run, status, store

ISSUE = "2027-01-02"
DUE = datetime(2027, 1, 2, 3, 25, tzinfo=timezone.utc)
ID = brand.IDS["instagram"]
GRAPH = "https://graph.facebook.com/v27.0"
MASTER = f"issues/{ISSUE}/shot-2.mp4"


def register(path, edit=None):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    playback = MASTER[:-4] + "-1080p-" + digest + ".mp4"
    manifest = {"issue": ISSUE, "videos": [{}, {"video": MASTER, "playback": playback}, {}]}
    (path.parent / "issue.json").write_text(json.dumps({**manifest, **(edit or {})}))
    return "https://bought.media/" + playback


@pytest.fixture
def job(tmp_path, monkeypatch):
    path = tmp_path / MASTER
    path.parent.mkdir(parents=True)
    path.write_bytes(b"the whole master")
    url = register(path)
    monkeypatch.setattr(desk, "public_dir", lambda: tmp_path)
    monkeypatch.setattr(desk, "out_dir", lambda: tmp_path / "private")
    db = desk.connect(tmp_path / "desk.db")
    store.save_settings(db, {"auto_post": "1"})
    accounts.save(db, DUE, "instagram", external_id=ID, name="@boughtmediahq", access_token="fake",
                  settings={"choice": ID, "choices": [{"id": ID, "name": "@boughtmediahq"}],
                            "unified_login": True, "ig_transport": "reels_url"})
    db.execute("INSERT INTO issues(date,state,live_at) VALUES(?, 'live', ?)", (ISSUE, store.stamp(DUE - timedelta(hours=8))))
    store.add_post(db, DUE, "https://bought.media", ISSUE, "instagram", "roundup", "test", "Headline",
                   "https://bought.media/", {"video": url, "portrait": True},
                   {"position": "2", "has_video": "1"}, DUE)
    yield db, path, url
    db.close()


class Graph:
    reject = False

    def __init__(self):
        self.calls = []

    def __call__(self, method, url, headers, body=None, **kwargs):
        assert headers["Authorization"] == "Bearer fake" and "fake" not in url
        if method == "GET":
            if "/content_publishing_limit" in url:
                return 200, {"data": [{"quota_usage": 1}]}, {}
            if f"/{ID}?" in url:
                return 200, {"id": ID, "username": "boughtmediahq"}, {}
            if "/321?" in url:
                return 200, {"status_code": "FINISHED", "id": "321"}, {}
            if "/654?" in url:
                return 200, {"permalink": "https://www.instagram.com/reel/xyz/"}, {}
        if method == "POST" and url == f"{GRAPH}/{ID}/media":
            assert body["caption"] == "Headline" and body["media_type"] == "REELS"
            assert body["video_url"].startswith("https://bought.media/instagram-reels/2027-01-02-2-")
            assert body["share_to_feed"] is False
            self.calls.append("create")
            return 200, {"id": "321"}, {}
        if method == "POST" and url == f"{GRAPH}/{ID}/media_publish":
            assert body == {"creation_id": "321"}
            self.calls.append("publish")
            if self.reject:
                return 400, {"error": {"code": -1, "error_subcode": 2207085, "is_transient": False}}, {}
            return 200, {"id": "654"}, {}
        raise AssertionError("unexpected request")


def tick(db, graph, minute):
    now = DUE + timedelta(minutes=minute)
    run.post_due(db, now, {"instagram": pf.Instagram(graph, db, now)})
    return db.execute("SELECT * FROM social_posts").fetchone()


@pytest.mark.parametrize("reject", [True, False])
def test_warm_then_submit_and_publish_once_after_restart(job, monkeypatch, reject):
    db, path, _ = job
    graph = Graph()
    graph.reject = reject

    def encode(source, target):
        assert source == path
        graph.calls.append("prepare")
        target.write_bytes(b"full video")

    monkeypatch.setattr(instagram_upload, "_encode", encode)
    monkeypatch.setattr(instagram_upload, "_verify", lambda *a: None)
    instagram_upload.warm_next(db, DUE - timedelta(minutes=18))
    assert graph.calls == []
    instagram_upload.warm_next(db, DUE - timedelta(minutes=10))
    assert graph.calls == ["prepare"]
    row = tick(db, graph, 0)
    assert row["status"] == "submitted" and row["external_id"] == "321"
    assert json.loads(row["features"])["ig_transport"] == "reels_url"
    assert graph.calls == ["prepare", "create"] and not row["posted_at"]
    row = tick(db, graph, 1)
    if reject:
        assert row["status"] == "restricted" and "2207085" in row["error"] and not row["posted_at"]
    else:
        assert row["status"] == "posted" and row["url"] == "https://www.instagram.com/reel/xyz/"
        assert row["external_id"] == "654"
    tick(db, graph, 2)
    assert graph.calls == ["prepare", "create", "publish"]


@pytest.mark.parametrize("mismatch", ["wrong_host", "wrong_slot", "changed_master", "private", "stale"])
def test_no_drafts_or_mismatched_master(job, monkeypatch, mismatch):
    db, path, url = job
    if mismatch == "wrong_host":
        url = url.replace("bought.media", "example.com")
    if mismatch == "wrong_slot":
        url = url.replace("shot-2", "shot-1")
    if mismatch == "changed_master":
        path.write_bytes(b"wrong video")
    if mismatch == "private":
        register(path, {"private_review": True})
    if mismatch == "stale":
        db.execute("UPDATE issues SET state='ready'")
    monkeypatch.setattr(instagram_upload, "_encode", lambda *a: pytest.fail("incorrect source"))
    with pytest.raises(pf.PostError):
        instagram_upload.video_url(db, ISSUE, "2", url, DUE)


def test_manual_reel_does_not_count_as_an_api_receipt(job):
    db, _, _ = job
    db.execute("""UPDATE social_posts SET status='posted', external_id='999',
               features=json_set(features,'$.manual_instagram_upload',json('true'))""")
    summary = status.delivery_summary(store.posts(db), [{"platform": "instagram", "state": "connected"}], store.settings(db))
    assert summary["total"] == 0
    assert any(k == "instagram" and n == 0 and "1 posted manually" in why for k, n, why in summary["remaining"])


def test_home_alert_shows_rejection_even_if_worker_exited_normally(job):
    db, _, _ = job
    assert not status.instagram_alert(db, DUE)
    db.execute("UPDATE social_posts SET status='restricted',error='Instagram 2207085. sensitive provider text'")
    warning = status.instagram_alert(db, DUE)
    assert ISSUE in warning and "1 unconfirmed Reel" in warning and "2207085" in warning
    assert "sensitive provider text" not in warning
    assert not status.instagram_alert(db, DUE + timedelta(hours=49))
    db.execute("UPDATE social_posts SET status='posted',posted_at=?", (store.stamp(DUE),))
    assert not status.instagram_alert(db, DUE + timedelta(minutes=2))


def test_home_alert_ignores_early_or_pending_but_catches_stalled_jobs(job):
    db, _, _ = job
    assert not status.instagram_alert(db, DUE - timedelta(minutes=2))
    later = DUE + timedelta(minutes=25)
    assert status.instagram_alert(db, later)
    db.execute("UPDATE social_posts SET status='submitted', features=json_set(features, '$.next_check', ?)",
               (store.stamp(later + timedelta(minutes=1)),))
    assert not status.instagram_alert(db, later)
    assert status.instagram_alert(db, later + timedelta(minutes=3))
    db.execute("UPDATE issues SET state='ready'")
    assert not status.instagram_alert(db, later + timedelta(minutes=5))


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="requires ffmpeg")
def test_real_mp4_keeps_frames_and_audio_without_edit_lists(job):
    db, path, _ = job
    subprocess.run(["ffmpeg", "-loglevel", "error", "-nostdin", "-y", "-f", "lavfi", "-i",
                    "color=c=blue:s=270x480:r=24:d=3.5", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=3.5",
                    "-c:v", "libx264", "-c:a", "aac", str(path)], check=True)
    before = path.read_bytes()
    url = register(path)
    link = instagram_upload.video_url(db, ISSUE, "2", url, DUE)
    out = desk.public_dir() / link.removeprefix("https://bought.media/")
    assert out.exists() and out != path and path.read_bytes() == before
    assert b"elst" not in out.read_bytes().split(b"mdat")[0]
    assert int(instagram_upload._streams(out)["video"]["nb_frames"]) == 84
