import csv
import io
from datetime import datetime, timedelta, timezone

import pytest

from pipeline import desk as dk, mailer, subscriber_file as sf

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def new_desk(tmp_path, name="d.db"):
    return dk.connect(tmp_path / name)


def filled(d):
    for e, c, tz in (("a@x.test", "IN", "Asia/Kolkata"), ("b@x.test", "US", "America/Chicago"), ("c@x.test", "", ""), ("d@x.test", "GB", "Europe/London")):
        mailer.subscribe(d, e, NOW - timedelta(days=5), c, tz)
    for e in ("a@x.test", "b@x.test", "d@x.test"):
        mailer.confirm(d, d.execute("SELECT token FROM subscribers WHERE email=?", (e,)).fetchone()["token"], NOW - timedelta(days=4))
    mailer.unsubscribe(d, d.execute("SELECT token FROM subscribers WHERE email='d@x.test'").fetchone()["token"], NOW - timedelta(days=1))
    d.execute("INSERT INTO email_log VALUES ('2026-12-08','a@x.test','sent',NULL,'2026-12-08T07:00:00Z')")
    d.execute("INSERT INTO email_log VALUES ('2026-12-08','b@x.test','failed','RuntimeError: refused','2026-12-08T12:00:00Z')")


def rows(d, table="subscribers"):
    return [dict(r) for r in d.execute(f"SELECT * FROM {table} ORDER BY 1, 2")]


def test_a_lost_database_comes_back_whole_from_the_two_files(tmp_path):
    old = new_desk(tmp_path, "old.db")
    filled(old)
    subs, log = sf.export_subscribers(old), sf.export_log(old)
    assert subs.splitlines()[0] == "email,status,token,created_at,confirm_sent_at,confirmed_at,unsubscribed_at,country,timezone"
    fresh = new_desk(tmp_path, "new.db")
    r1, r2 = sf.import_file(fresh, subs, NOW), sf.import_file(fresh, log, NOW)
    assert (r1["kind"], r1["added"], r2["kind"], r2["added"]) == ("subscribers", 4, "send log", 2)
    assert rows(fresh) == rows(old)                       # every column, the unsubscribe tokens too
    assert rows(fresh, "email_log") == rows(old, "email_log")


def test_importing_twice_changes_nothing(tmp_path):
    d = new_desk(tmp_path)
    filled(d)
    before = (rows(d), rows(d, "email_log"))
    res = sf.import_file(d, sf.export_subscribers(d), NOW)
    assert (res["added"], res["kept"]) == (0, 4)
    sf.import_file(d, sf.export_log(d), NOW)
    assert (rows(d), rows(d, "email_log")) == before


def test_import_never_brings_back_someone_who_left_and_only_fills_gaps(tmp_path):
    d = new_desk(tmp_path)
    filled(d)
    old = sf.export_subscribers(d)
    mailer.suppress(d, "a@x.test", "complained", NOW)                       # they complained after the file was made
    mailer.subscribe(d, "e@x.test", NOW)                                    # no country or zone yet
    res = sf.import_file(d, old, NOW)
    assert d.execute("SELECT status FROM subscribers WHERE email='a@x.test'").fetchone()[0] == "complained"
    assert d.execute("SELECT status FROM subscribers WHERE email='d@x.test'").fetchone()[0] == "unsubscribed"
    assert res["added"] == 0
    mailer.subscribe(d, "f@x.test", NOW)
    extra = "email,status,token,country,timezone\nf@x.test,pending,xxxxxxxxxxxxxxxxxxxxxxxx,FR,Europe/Paris\n"
    res = sf.import_file(d, extra, NOW)
    assert res["filled"] == 1
    row = d.execute("SELECT country, timezone FROM subscribers WHERE email='f@x.test'").fetchone()
    assert (row[0], row[1]) == ("FR", "Europe/Paris")


def test_bad_rows_are_skipped_and_a_wrong_file_is_refused_before_anything_changes(tmp_path):
    d = new_desk(tmp_path)
    text = ("email,status,token,created_at,country,timezone\n"
            "good@x.test,confirmed,abcdefghijklmnopqrstuvwx,2026-12-01T00:00:00Z,in,Asia/Kolkata\n"
            "not-an-email,confirmed,abcdefghijklmnopqrstuvwy,,,\n"
            "odd@x.test,subscribed-ish,abcdefghijklmnopqrstuvwz,,,\n"
            "tok@x.test,pending,short,2026-12-01T00:00:00Z,ZZ,../etc/passwd\n")
    res = sf.import_file(d, text, NOW)
    assert (res["added"], res["skipped"]) == (2, 2)
    row = d.execute("SELECT * FROM subscribers WHERE email='tok@x.test'").fetchone()
    assert len(row["token"]) >= 16 and row["country"] is None and row["timezone"] is None       # a bad token is replaced, bad country/zone dropped
    assert row["status"] == "confirmed" and row["confirmed_at"] == row["created_at"]  # old pending exports become active
    assert d.execute("SELECT country, timezone FROM subscribers WHERE email='good@x.test'").fetchone()[:] == ("IN", "Asia/Kolkata")
    for bad in ("hello\nworld\n", "", "name,phone\nx,1\n"):
        with pytest.raises(ValueError, match="not a subscribers.csv"):
            sf.import_file(d, bad, NOW)
    assert d.execute("SELECT COUNT(*) FROM subscribers").fetchone()[0] == 2


def test_a_spreadsheet_cannot_run_a_cell_and_the_file_still_round_trips(tmp_path):
    d = new_desk(tmp_path)
    evil = "=cmd|calc@x.test"
    mailer.subscribe(d, evil, NOW)
    out = sf.export_subscribers(d)
    cell = list(csv.reader(io.StringIO(out)))[1][0]
    assert cell == "'" + evil                                               # shown as text, not run
    fresh = new_desk(tmp_path, "n.db")
    sf.import_file(fresh, out, NOW)
    assert fresh.execute("SELECT email FROM subscribers").fetchone()[0] == evil


def test_the_send_log_import_stops_a_restored_list_from_mailing_an_old_issue(tmp_path):
    old = new_desk(tmp_path, "old.db")
    filled(old)
    fresh = new_desk(tmp_path, "new.db")
    sf.import_file(fresh, sf.export_subscribers(old), NOW)
    sf.import_file(fresh, sf.export_log(old), NOW)
    live = datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc)
    due = mailer.due_subscribers(fresh, "2026-12-08", live, datetime(2026, 12, 8, 13, 0, tzinfo=timezone.utc))
    assert "a@x.test" not in [r["email"] for r in due]                      # already got it before the crash
