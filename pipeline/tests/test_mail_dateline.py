"""A new Chatham edition can go live before other readers reach breakfast."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from pipeline import desk as dk, mailer
from pipeline.tests.test_mail_morning import Box, PAGE, desk, reader

FIRST, SECOND = "2027-01-01", "2027-01-02"
NOW = datetime(2027, 1, 1, 20, tzinfo=timezone.utc)  # 09:00 in American Samoa
SITE = "https://bought.test"


@pytest.fixture
def two_days(tmp_path):
    d = desk(tmp_path)
    dk.save_settings(d, {"site_url": SITE, "publish_zone": "NZ-CHAT", "publish_time": "08:55",
                         "mail_mode": "morning", "mail_morning": "09:00"})
    public = tmp_path / "public"
    for day in (FIRST, SECOND):
        live = dk.due_at(day, dk.get_settings(d)) + timedelta(seconds=7)
        d.execute("INSERT INTO issues(date, state, live_at) VALUES (?, 'live', ?)", (day, dk.stamp(live)))
        folder = public / "issues" / day
        folder.mkdir(parents=True)
        stories = [{**PAGE["stories"][0], "uid": str(i), "t": f"Report {day} {i}",
                    "dek": "What happened.", "why": "Why it matters.", "src": ["Src", f"https://source.test/{i}"]}
                   for i in range(50)]
        (folder / "issue.json").write_text(json.dumps({"issue": day, "subscriber_email_authorized": True,
                                                       "review_only": False, "stories": stories}))
    (public / "issues/index.json").write_text(json.dumps({"latest": SECOND, "dates": [SECOND, FIRST]}))
    return d, public


def test_two_local_dates_share_one_run_and_remain_deduplicated(two_days):
    d, public = two_days
    reader(d, "early@x.test", "NZ", "Pacific/Chatham")
    reader(d, "west@x.test", "AS", "Pacific/Pago_Pago")
    reader(d, "niue@x.test", "NU", "Pacific/Niue")
    reader(d, "later@x.test", "IN", "Asia/Kolkata")
    box = Box()
    res = mailer.run_morning(d, public, NOW, box=box)
    assert res["sent"] == 3 and res["failed"] == 0
    assert {r["email"]: r["issue"] for r in d.execute("SELECT * FROM email_log")} == {
        "early@x.test": SECOND, "west@x.test": FIRST, "niue@x.test": FIRST}
    assert len(d.execute("SELECT date FROM issues WHERE emailed_at=?", (dk.stamp(NOW),)).fetchall()) == 2
    assert mailer.run_morning(d, public, NOW + timedelta(minutes=1), box=box)["sent"] == 0
    assert len(box.sent) == 3


def test_before_nine_late_signup_and_next_local_day(two_days):
    d, public = two_days
    reader(d, "west@x.test", "AS", "Pacific/Pago_Pago")
    box = Box()
    assert mailer.run_morning(d, public, NOW - timedelta(seconds=1), box=box)["sent"] == 0
    reader(d, "late@x.test", "AS", "Pacific/Pago_Pago", confirmed=NOW + timedelta(seconds=1))
    assert mailer.run_morning(d, public, NOW + timedelta(minutes=1), box=box)["sent"] == 1
    assert box.sent == ["west@x.test"]
    assert mailer.run_morning(d, public, NOW + timedelta(hours=15), box=box)["sent"] == 0


def test_rejected_hawaii_send_can_retry_after_chatham_rollover(two_days):
    d, public = two_days
    reader(d, "hawaii@x.test", "US", "Pacific/Honolulu")
    index = public / "issues/index.json"
    updated = index.read_text()
    index.write_text(json.dumps({"latest": FIRST, "dates": [FIRST]}))
    box = Box(fail=["hawaii@x.test"])
    at = NOW - timedelta(hours=1)
    assert mailer.run_morning(d, public, at, box=box)["failed"] == 1
    index.write_text(updated)
    box.fail.clear()
    assert mailer.run_morning(d, public, at + timedelta(minutes=29), box=box)["sent"] == 0
    assert mailer.run_morning(d, public, at + timedelta(minutes=30), box=box)["sent"] == 1
    assert d.execute("SELECT issue FROM email_log WHERE status='sent'").fetchone()[0] == FIRST
    assert box.sent == ["hawaii@x.test"]


@pytest.mark.parametrize("change", ["unlisted", "inactive", "held", "review", "unauthorized", "missing",
                                    "mismatched", "too_old", "blocked", "opted_out", "bounced", "too_few"])
def test_only_live_authorized_matching_paper_for_an_active_reader(two_days, change):
    d, public = two_days
    reader(d, "early@x.test", "NZ", "Pacific/Chatham")
    reader(d, "west@x.test", "AS", "Pacific/Pago_Pago")
    archive = public / "issues" / FIRST / "issue.json"
    page = json.loads(archive.read_text())
    if change == "unlisted":
        (public / "issues/index.json").write_text(json.dumps({"latest": SECOND, "dates": [SECOND]}))
    elif change == "inactive":
        d.execute("UPDATE issues SET state='review' WHERE date=?", (FIRST,))
    elif change == "held":
        d.execute("UPDATE issues SET held=1 WHERE date=?", (FIRST,))
    elif change == "too_old":
        d.execute("UPDATE issues SET live_at=? WHERE date=?", (dk.stamp(NOW - timedelta(hours=37)), FIRST))
    elif change == "missing":
        archive.unlink()
    elif change == "blocked":
        mailer.block(d, "west@x.test", NOW)
    elif change == "opted_out":
        token = d.execute("SELECT token FROM subscribers WHERE email='west@x.test'").fetchone()[0]
        mailer.unsubscribe(d, token, NOW)
    elif change == "bounced":
        mailer.suppress(d, "west@x.test", "bounced", NOW)
    else:
        page.update({"unauthorized": {"subscriber_email_authorized": False}, "review": {"review_only": True},
                     "mismatched": {"issue": SECOND}, "too_few": {"stories": page["stories"][:49]}}[change])
        archive.write_text(json.dumps(page))
    box = Box()
    assert mailer.run_morning(d, public, NOW, box=box)["sent"] == 1
    assert box.sent == ["early@x.test"]


def test_shared_budget_across_local_dates(two_days, monkeypatch):
    d, public = two_days
    reader(d, "early@x.test", "NZ", "Pacific/Chatham")
    reader(d, "west@x.test", "AS", "Pacific/Pago_Pago")
    monkeypatch.setenv("BOUGHT_MAIL_DAILY_CAP", "1")
    monkeypatch.setenv("BOUGHT_MAIL_RESERVE", "0")
    box = Box()
    res = mailer.run_morning(d, public, NOW, box=box)
    assert res["sent"] == 1 and res["held_back"] == 1
    assert len(box.sent) == 1 and mailer.budget(d, NOW) == 0


def test_read_the_whole_issue_stays_on_its_own_date():
    msg = mailer.issue_message(PAGE, "a@x.test", SITE, SITE + "/unsubscribe")
    for kind in ("plain", "html"):
        content = msg.get_body((kind,)).get_content()
        assert f"{SITE}/?from=mail#issue-{PAGE['issue']}" in content
        assert f"{SITE}/?from=mail#s-{PAGE['issue']}-a" in content


def test_one_edition_in_broadcast_mode(two_days):
    d, public = two_days
    reader(d, "west@x.test", "AS", "Pacific/Pago_Pago")
    dk.save_settings(d, {"mail_mode": "at_publish"})
    box = Box()
    assert mailer.run_morning(d, public, NOW, box=box)["sent"] == 1
    assert d.execute("SELECT issue FROM email_log").fetchone()[0] == SECOND
    assert box.sent == ["west@x.test"]


def test_malformed_prior_json_does_not_break_todays_delivery(two_days):
    d, public = two_days
    reader(d, "early@x.test", "NZ", "Pacific/Chatham")
    reader(d, "west@x.test", "AS", "Pacific/Pago_Pago")
    (public / "issues" / FIRST / "issue.json").write_text("{")
    box = Box()
    assert mailer.run_morning(d, public, NOW, box=box)["sent"] == 1
    assert box.sent == ["early@x.test"]


def test_review_is_never_a_signal_to_start_an_older_campaign(two_days):
    d, public = two_days
    reader(d, "west@x.test", "AS", "Pacific/Pago_Pago")
    current = public / "issues" / SECOND / "issue.json"
    current.write_text(json.dumps({"issue": SECOND, "review_only": True}))
    box = Box()
    assert "skipped" in mailer.run_morning(d, public, NOW, box=box)
    assert not box.sent
