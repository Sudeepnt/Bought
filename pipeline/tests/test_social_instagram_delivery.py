"""Exercise actual daily Instagram queue transitions with a fake Meta endpoint."""
import json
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
        self.status_reads, self.next_page = 0, False
        self.state, self.answers, self.link = "FINISHED", [], REEL
        self.previous = "FINISHED"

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
                self.status_reads += 1
                return 200, {"status_code": self.state}, {}
            if path.endswith("/987"):
                return 200, {"id": "987", "status_code": self.previous}, {}
            if path.endswith("/456"):
                if not self.link:
                    raise pf.PostError("lookup unavailable")
                return 200, {"permalink": self.link}, {}
            if path.endswith("/media"):
                return 200, {"data": self.recent, "paging": {"next": "more"} if self.next_page else {}}, {}
        if method == "POST" and path.endswith("/" + ID + "/media"):
            self.uploads += 1
            return 200, {"id": "123"}, {}
        if method == "POST" and path.endswith("/" + ID + "/media_publish"):
            if raw is None:
                assert headers["Authorization"] == "Bearer fake_credential"
                assert set(kwargs["body"]) == {"creation_id"}
                self.requests.append(kwargs["body"]["creation_id"])
            else:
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


@pytest.mark.parametrize("reason", ["clear", "published", "pending", "unknown_reel", "page_two", "wrong_id", "same"])
def test_replacement_checks_prior_receipts_and_other_reels_at_send_time(job, reason):
    d, graph, tick = job
    original = "123" if reason == "same" else "invalid" if reason == "wrong_id" else "987"
    features = json.loads(d.execute("SELECT features FROM social_posts").fetchone()[0])
    features.update(ig_previous_containers=[original], ig_transport="reels_url")
    d.execute("UPDATE social_posts SET features=?", (json.dumps(features),))
    if reason == "published":
        graph.previous = "PUBLISHED"
    if reason == "pending":
        graph.previous = "IN_PROGRESS"
    if reason == "unknown_reel":
        graph.recent = [published_reel(caption="Different text", timestamp=store.stamp(DUE))]
    if reason == "page_two":
        graph.next_page = True
    assert tick(1)["status"] == ("posted" if reason == "clear" else "restricted")
    tick(3)
    assert graph.requests == (["123"] if reason == "clear" else [])


def test_2207085_is_rechecked_once_after_backoff(job):
    d, graph, tick = job
    graph.answers = [REJECTED]
    assert "2207085" in tick(1)["error"]
    assert tick(5)["status"] == "submitted" and graph.requests == ["123"]
    assert tick(6)["status"] == "posted"
    tick(15)
    assert graph.requests == ["123", "123"] and graph.uploads == 1


@pytest.mark.parametrize("flag", [False, "false", None, 1, "true"])
def test_no_second_write_for_nontransient_or_invalid_retry_flag(job, flag):
    _, graph, tick = job
    graph.answers = [(400, {"error": {**REJECTED[1]["error"], "is_transient": flag}})]
    first = tick(1)
    assert first["status"] == "restricted" and "2207085" in first["error"]
    assert "twice" not in first["error"] and "ig_retry" not in first["features"]
    for minute in (6, 20, 90, 150):
        assert tick(minute)["status"] == "restricted"
    assert graph.requests == ["123"] and graph.uploads == 1


def test_support_references_stay_in_the_worker_log(job, caplog):
    _, graph, tick = job
    traces = ("A_test-empty_1", "B_test-empty_2")
    graph.answers = [(400, {"error": {**REJECTED[1]["error"], "fbtrace_id": trace, "is_transient": flag}})
                     for trace, flag in zip(traces, (True, False))]
    assert tick(1)["status"] == "submitted"
    assert tick(5)["status"] == "submitted"
    row = tick(6)
    assert row["status"] == tick(15)["status"] == "restricted"
    assert graph.uploads == 1 and graph.requests == ["123", "123"]
    for attempt, trace in enumerate(traces, 1):
        assert caplog.text.count(f"attempt={attempt} transient={attempt == 1} fbtrace_id={trace}") == 1
        assert trace not in str(dict(row))
    assert "sensitive_provider_text" not in caplog.text and "fake_credential" not in caplog.text


@pytest.mark.parametrize("trace", [None, {}, 123, "bad\nline_injection", "a" * 33,
                                   "fake_credential", "prefixfake_credential", "fake_creden"])
def test_invalid_support_references_and_messages_are_never_logged(job, caplog, trace):
    _, graph, tick = job
    graph.answers = [(400, {"error": {**REJECTED[1]["error"], "fbtrace_id": trace,
                                     "is_transient": "private diagnostic"}})]
    assert tick(1)["status"] == tick(6)["status"] == "restricted"
    assert [r.getMessage() for r in caplog.records if r.name == "bought.social"] == [
        "Instagram media_publish 2207085 attempt=1 transient=unknown fbtrace_id=unavailable"]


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


def published_reel(**fields):
    return {"id": "456", "caption": "Topic", "username": "boughtmediahq", "media_type": "VIDEO",
            "media_product_type": "REELS", "timestamp": store.stamp(DUE + timedelta(minutes=3)),
            "permalink": REEL, **fields}


@pytest.mark.parametrize("failure", ["timeout", "rejected", "nontransient", "restart"])
def test_saved_upload_can_recover_a_late_receipt_without_another_post(job, failure):
    d, graph, tick = job
    if failure == "restart":
        d.execute("UPDATE social_posts SET status='sending'")
    elif failure == "timeout":
        graph.answers = [pf.PostError("connection lost")]
        assert tick(1)["status"] == "restricted"
    elif failure == "nontransient":
        graph.answers = [(400, {"error": {**REJECTED[1]["error"], "is_transient": False}})]
        assert tick(1)["status"] == "restricted" and graph.requests == ["123"]
    else:
        graph.answers = [REJECTED, REJECTED]
        tick(1)
        assert tick(6)["status"] == "restricted"
    original = graph.requests.copy()
    graph.state, graph.recent = "PUBLISHED", [published_reel()]
    assert tick(7)["status"] != "posted"
    p = tick(25)
    assert (p["status"], p["external_id"], p["url"]) == ("posted", "456", REEL)
    assert p["posted_at"] == published_reel()["timestamp"]
    assert not p["error"]
    assert tick(90)["status"] == "posted"
    assert graph.requests == original and graph.uploads == 1


@pytest.mark.parametrize("reason", ["wrong_profile", "wrong_type", "duplicate", "wrong_link", "caption", "old", "future",
                                    "wrong_kind", "stale", "disabled", "wrong_id", "ready_only", "pagination"])
def test_no_credit_for_a_different_or_unverified_reel(job, reason):
    d, graph, tick = job
    graph.answers = [pf.PostError("lost connection")]
    assert tick(1)["status"] == "restricted"
    graph.state = "PUBLISHED"
    data = published_reel()
    if reason == "wrong_profile":
        data["username"] = "someone_else"
    elif reason == "wrong_type":
        data["media_type"] = "IMAGE"
    elif reason == "duplicate":
        graph.recent.append(published_reel(id="789"))
    elif reason == "wrong_link":
        data["permalink"] = "https://not-our-link.invalid/"
    elif reason == "caption":
        data["caption"] += " other"
    elif reason == "old":
        data["timestamp"] = store.stamp(DUE - timedelta(minutes=1))
    elif reason == "future":
        data["timestamp"] = store.stamp(DUE + timedelta(hours=2))
    elif reason == "wrong_kind":
        data["media_product_type"] = "FEED"
    elif reason == "stale":
        d.execute("UPDATE issues SET state='ready'")
    elif reason == "disabled":
        store.save_settings(d, {"enabled_instagram": "0"})
    elif reason == "wrong_id":
        data["id"] = "123"
    elif reason == "ready_only":
        graph.state = "FINISHED"
    elif reason == "pagination":
        graph.next_page = True
    graph.recent.append(data)
    assert tick(25)["status"] == "restricted"
    row = tick(100)
    assert row["status"] == "restricted" and row["external_id"] == "123" and not row["posted_at"]
    assert graph.requests == ["123"] and graph.uploads == 1


def test_held_container_reads_are_bounded_and_never_publish(job):
    d, graph, tick = job
    graph.answers = [REJECTED, REJECTED]
    tick(1)
    tick(6)
    before = graph.status_reads
    for minute in (7, 12, 23, 24, 25, 30, 88, 89, 120, 180, 240, 360, 700):
        assert tick(minute)["status"] == "restricted"
    assert graph.status_reads == before + 2
    assert graph.requests == ["123", "123"] and graph.uploads == 1


def test_recovery_cannot_credit_an_earlier_reel_twice(job):
    d, graph, tick = job
    graph.answers = [pf.PostError("connection lost")]
    assert tick(1)["status"] == "restricted"
    earlier = store.add_post(d, DUE, "https://bought.media", "2026-12-31", "instagram", "roundup", "older", "Topic",
                             "https://bought.media/#brief-2026-12-31-1", {}, {"position": "1"}, DUE - timedelta(days=1))
    d.execute("UPDATE social_posts SET status='posted', external_id='456' WHERE id=?", (earlier,))
    graph.state, graph.recent = "PUBLISHED", [published_reel()]
    tick(25)
    assert d.execute("SELECT status FROM social_posts WHERE issue=?", (DATE,)).fetchone()[0] == "restricted"
    assert graph.requests == ["123"] and graph.uploads == 1
