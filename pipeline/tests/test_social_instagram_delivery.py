"""Exercise actual daily Instagram queue transitions with a fake Meta endpoint."""
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest

from pipeline import desk as dk
from pipeline.social import accounts, brand, platforms as pf, run, store

DUE = datetime(2027, 1, 1, 3, 25, 7, tzinfo=timezone.utc)
DATE = "2027-01-01"
ID = brand.IDS["instagram"]
REEL = "https://www.instagram.com/reel/TEST_ID/"
REJECTED = (400, {"error": {"code": -1, "error_subcode": 2207085, "message": "sensitive_provider_text"}})


class Meta:
    def __init__(self):
        self.uploads, self.requests, self.recent = 0, [], []
        self.state, self.answers, self.link = "FINISHED", [], REEL

    def __call__(self, method, url, headers=None, raw=None, **kwargs):
        path = urlsplit(url).path
        assert "fake_credential" not in url
        if method == "GET":
            assert headers["Authorization"] == "Bearer fake_credential"
            if path.endswith("/content_publishing_limit"):
                return 200, {"data": [{"quota_usage": 0}]}, {}
            if path.endswith("/" + ID):
                return 200, {"id": ID, "username": "boughtmediahq"}, {}
            if path.endswith("/123"):
                return 200, {"status_code": self.state}, {}
            if path.endswith("/456"):
                if not self.link:
                    raise pf.PostError("lookup unavailable")
                return 200, {"permalink": self.link}, {}
            if path.endswith("/media"):
                return 200, {"data": self.recent}, {}
        if method == "POST" and path.endswith("/" + ID + "/media"):
            self.uploads += 1
            return 200, {"id": "123"}, {}
        if method == "POST" and path.endswith("/" + ID + "/media_publish"):
            self.requests.append(parse_qs(raw.decode())["creation_id"][0])
            answer = self.answers.pop(0) if self.answers else (200, {"id": "456"})
            if isinstance(answer, Exception):
                raise answer
            return answer[0], answer[1], {}
        raise AssertionError("unexpected route")


@pytest.fixture
def job(tmp_path):
    db = tmp_path / "desk.db"
    d = dk.connect(db)
    store.save_settings(d, {"auto_post": "1"})
    accounts.save(d, DUE, "instagram", external_id=ID, name="@boughtmediahq", access_token="fake_credential",
                  settings={"choice": ID, "choices": [{"id": ID, "name": "@boughtmediahq"}], "unified_login": True})
    d.execute("INSERT INTO issues(date,state,live_at) VALUES(?, 'live', ?)", (DATE, store.stamp(DUE - timedelta(minutes=15))))
    store.add_post(d, DUE, "https://bought.media", DATE, "instagram", "roundup", "test", "Topic",
                   "https://bought.media/#brief-2027-01-01-1",
                   {"video": "https://bought.media/issues/2027-01-01/film.mp4", "portrait": True}, {"position": "1"}, DUE)
    graph = Meta()

    def tick(minutes):
        # A new connection each time, like the actual systemd worker.
        other = dk.connect(db)
        now = DUE + timedelta(minutes=minutes)
        try:
            run.post_due(other, now, {"instagram": pf.Instagram(graph, other, now,
                         sleep=lambda _: pytest.fail("the upload blocked other networks"))})
        finally:
            other.close()
        return d.execute("SELECT * FROM social_posts").fetchone()

    row = tick(0)
    assert row["external_id"] == "123" and row["status"] == "submitted" and not row["posted_at"]
    assert graph.uploads == 1 and not graph.requests
    yield d, graph, tick
    d.close()


def test_restart_keeps_the_same_upload_until_permanent_receipt(job):
    d, graph, tick = job
    graph.state = "IN_PROGRESS"
    assert tick(1)["status"] == "submitted"
    graph.state = "FINISHED"
    row = tick(2)
    assert (row["status"], row["external_id"], row["url"]) == ("posted", "456", REEL)
    assert tick(3)["status"] == "posted" and graph.requests == ["123"] and graph.uploads == 1


def test_2207085_is_rechecked_once_after_backoff(job):
    d, graph, tick = job
    graph.answers = [REJECTED]
    assert "2207085" in tick(1)["error"]
    assert tick(5)["status"] == "submitted" and graph.requests == ["123"]
    assert tick(6)["status"] == "posted"
    tick(15)
    assert graph.requests == ["123", "123"] and graph.uploads == 1


@pytest.mark.parametrize("response", [pf.PostError("lost response"), (200, {}), (500, {}),
                                     (400, {"error": {"code": 100}}), (200, {"id": "123"})])
def test_no_second_write_on_ambiguous_or_other_errors(job, response):
    d, graph, tick = job
    graph.answers = [response]
    assert tick(1)["status"] == tick(10)["status"] == "restricted"
    assert graph.requests == ["123"] and graph.uploads == 1


@pytest.mark.parametrize("reason", ["duplicate", "published", "rejected", "error", "expired", "tampered"])
def test_retry_stops_without_publishing_twice(job, reason):
    d, graph, tick = job
    graph.answers = [REJECTED, REJECTED]
    assert tick(1)["status"] == "submitted"
    if reason == "duplicate":
        graph.recent = [{"timestamp": store.stamp(DUE), "caption": "Topic"}]
    elif reason == "tampered":
        d.execute("UPDATE social_posts SET external_id='987'")
    elif reason != "rejected":
        graph.state = reason.upper()
    assert tick(6)["status"] == "restricted"
    row = tick(30)
    assert row["status"] == "restricted" and row["external_id"] and not row["posted_at"]
    assert graph.requests == ["123"] * (2 if reason == "rejected" else 1) and graph.uploads == 1
    assert "sensitive_provider_text" not in row["error"]


def test_check_enablement_and_current_issue_before_publishing(job):
    d, graph, tick = job
    store.save_settings(d, {"enabled_instagram": "0"})
    assert tick(1)["status"] == "submitted"
    store.save_settings(d, {"enabled_instagram": "1"})
    d.execute("UPDATE issues SET state='ready'")
    assert tick(2)["status"] == "restricted" and graph.requests == []


def test_check_scheduled_window_and_assigned_account(job):
    d, graph, tick = job
    assert tick(-1)["status"] == "submitted"
    assert tick(721)["status"] == "restricted"
    assert not graph.requests


def test_bad_account_never_gets_a_write(job):
    d, graph, tick = job
    d.execute("UPDATE social_accounts SET external_id='not-ours'")
    assert tick(1)["status"] == "submitted" and not graph.requests


def test_failed_link_lookup_does_not_lose_the_post(job):
    d, graph, tick = job
    graph.link = None
    assert tick(1)["status"] == "posted"
    assert tick(9)["external_id"] == "456" and graph.requests == ["123"] and graph.uploads == 1
