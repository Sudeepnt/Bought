from datetime import datetime, timedelta, timezone

import pytest

from pipeline import desk as dk, mailer, readers

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def new_desk(tmp_path):
    return dk.connect(tmp_path / "d.db")


def person(d, email, status="confirmed", country="", tz=""):
    s = mailer.subscribe(d, email, NOW - timedelta(days=2), country, tz)
    if status in ("confirmed", "unsubscribed"):
        mailer.confirm(d, s["token"], NOW - timedelta(days=1))
    if status == "unsubscribed":
        mailer.unsubscribe(d, s["token"], NOW)
    return s


def status(d, email):
    return d.execute("SELECT status FROM subscribers WHERE email=?", (email,)).fetchone()[0]


def test_old_signup_gets_a_location_when_it_is_retried_or_confirmed(tmp_path):
    d = new_desk(tmp_path)
    assert mailer.clean_timezone("Asia/Calcutta") == "Asia/Kolkata"
    mailer.subscribe(d, "pending@x.test", NOW)
    mailer.subscribe(d, "pending@x.test", NOW, "IN", "Asia/Kolkata")
    row = d.execute("SELECT country, timezone FROM subscribers WHERE email='pending@x.test'").fetchone()
    assert (row["country"], row["timezone"]) == ("IN", "Asia/Kolkata")

    old = mailer.subscribe(d, "old@x.test", NOW)
    assert mailer.confirm(d, old["token"], NOW, timezone="Asia/Calcutta")
    first = d.execute("SELECT country, timezone, confirmed_at FROM subscribers WHERE email='old@x.test'").fetchone()
    assert (first["country"], first["timezone"]) == ("IN", "Asia/Kolkata")
    assert mailer.confirm(d, old["token"], NOW + timedelta(minutes=1), timezone="America/New_York")
    again = d.execute("SELECT country, timezone, confirmed_at FROM subscribers WHERE email='old@x.test'").fetchone()
    assert tuple(again) == tuple(first)


def test_a_blocked_address_is_never_mailed_never_confirmed_and_cannot_sign_up_again(tmp_path):
    d = new_desk(tmp_path)
    s = person(d, "a@x.test", "confirmed", "IN", "Asia/Kolkata")
    assert mailer.block(d, "A@X.test", NOW) == "blocked" and status(d, "a@x.test") == "blocked"
    live = NOW - timedelta(hours=1)
    assert mailer.due_subscribers(d, "2026-12-09", live, NOW + timedelta(hours=20)) == []        # the morning send skips them
    assert mailer.send_issue(d, {"issue": "2026-12-09", "stories": []}, "https://b.test", NOW, box=type("B", (), {"send": lambda *a: None})()) == {"sent": 0, "failed": 0}
    assert mailer.subscribe(d, "a@x.test", NOW, "IN")["status"] == "blocked"                      # signing up again changes nothing
    assert not mailer.confirm(d, s["token"], NOW) and status(d, "a@x.test") == "blocked"           # an old confirm link does nothing
    assert mailer.unsubscribe(d, s["token"], NOW) is True and status(d, "a@x.test") == "blocked"    # nor does an unsubscribe link: still blocked, and it says "done"
    assert mailer.suppress(d, "a@x.test", "bounced", NOW) is False and status(d, "a@x.test") == "blocked"   # a bounce report cannot rewrite it either
    assert mailer.send_confirmations(d, "https://b.test", NOW, box=type("B", (), {"send": lambda *a: (_ for _ in ()).throw(AssertionError("mailed a blocked address"))})()) == 0


def test_an_address_can_be_blocked_before_it_ever_signs_up(tmp_path):
    d = new_desk(tmp_path)
    assert mailer.block(d, "troll@x.test", NOW) == "added" and status(d, "troll@x.test") == "blocked"
    assert mailer.subscribe(d, "troll@x.test", NOW)["status"] == "blocked"
    with pytest.raises(ValueError):
        mailer.block(d, "not an email", NOW)


def test_unblocking_means_unsubscribed_not_subscribed(tmp_path):
    d = new_desk(tmp_path)
    person(d, "a@x.test")
    mailer.block(d, "a@x.test", NOW)
    assert mailer.unblock(d, "a@x.test") and status(d, "a@x.test") == "unsubscribed"
    assert not mailer.unblock(d, "a@x.test")                                    # only a blocked address can be unblocked
    assert mailer.due_subscribers(d, "2026-12-09", NOW - timedelta(hours=1), NOW + timedelta(hours=20)) == []
    assert mailer.subscribe(d, "a@x.test", NOW)["status"] == "pending"          # to come back they sign up and confirm themselves


def test_unsubscribing_stops_the_mail_and_a_second_click_still_says_done(tmp_path):
    d = new_desk(tmp_path)
    s = person(d, "a@x.test")
    assert mailer.unsubscribe(d, s["token"], NOW) and status(d, "a@x.test") == "unsubscribed"
    assert mailer.unsubscribe(d, s["token"], NOW)
    assert mailer.due_subscribers(d, "2026-12-09", NOW - timedelta(hours=1), NOW + timedelta(hours=20)) == []
    assert not mailer.unsubscribe(d, "not-a-real-token", NOW)
    b = person(d, "b@x.test", "pending")
    assert mailer.unsubscribe(d, b["token"], NOW) and status(d, "b@x.test") == "unsubscribed"       # even before confirming
    c = person(d, "c@x.test")
    mailer.suppress(d, "c@x.test", "complained", NOW)
    mailer.unsubscribe(d, c["token"], NOW)
    assert status(d, "c@x.test") == "complained"                                # a spam complaint is not softened into a plain unsubscribe


def test_the_owner_can_confirm_a_waiting_address_by_hand(tmp_path):
    d = new_desk(tmp_path)
    person(d, "a@x.test", "pending")
    assert mailer.confirm_by_owner(d, "a@x.test", NOW) and status(d, "a@x.test") == "confirmed"
    assert not mailer.confirm_by_owner(d, "a@x.test", NOW)
    person(d, "gone@x.test", "unsubscribed")
    assert not mailer.confirm_by_owner(d, "gone@x.test", NOW) and status(d, "gone@x.test") == "unsubscribed"      # not for someone who left


def test_the_list_counts_filters_and_searches(tmp_path):
    d = new_desk(tmp_path)
    person(d, "in1@x.test", "confirmed", "IN", "Asia/Kolkata")
    person(d, "in2@x.test", "pending", "IN")
    person(d, "us1@x.test", "confirmed", "US", "America/Chicago")
    person(d, "none@x.test", "pending")
    person(d, "left@x.test", "unsubscribed", "GB")
    mailer.block(d, "bad_guy@x.test", NOW)
    over = readers.overview(d)
    assert over["status"] == {"confirmed": 2, "pending": 2, "unsubscribed": 1, "blocked": 1, "bounced": 0, "complained": 0} and over["total"] == 6
    assert {c["c"]: (c["confirmed"], c["total"]) for c in over["countries"]} == {"IN": (1, 2), "US": (1, 1), "GB": (0, 1), "": (0, 2)}
    assert over["no_zone"] == 4
    emails = lambda **kw: sorted(r["email"] for r in readers.listing(d, **kw)["rows"])
    assert emails() == sorted(["in1@x.test", "in2@x.test", "us1@x.test", "none@x.test", "left@x.test", "bad_guy@x.test"])
    assert emails(country="IN") == ["in1@x.test", "in2@x.test"] and emails(country="none") == ["bad_guy@x.test", "none@x.test"]
    assert emails(status="pending") == ["in2@x.test", "none@x.test"] and emails(status="blocked") == ["bad_guy@x.test"]
    assert emails(q="US1") == ["us1@x.test"] and emails(q="_") == ["bad_guy@x.test"]            # _ is a letter to look for, not a wildcard
    assert emails(q="%") == [] and emails(status="nonsense", country="x'; drop table subscribers;--") == emails()
    assert readers.listing(d, status="confirmed", country="IN")["rows"][0]["sent"] == 0


def test_the_list_is_paged(tmp_path):
    d = new_desk(tmp_path)
    for i in range(250):
        mailer.subscribe(d, f"p{i:03d}@x.test", NOW + timedelta(seconds=i))
    a, b, c = (readers.listing(d, page=n) for n in (1, 2, 3))
    assert (len(a["rows"]), len(b["rows"]), len(c["rows"]), a["pages"], a["total"]) == (100, 100, 50, 3, 250)
    assert a["rows"][0]["email"] == "p249@x.test"                                               # newest first
    assert readers.listing(d, page=99)["page"] == 3 and readers.listing(d, page=0)["page"] == 1
