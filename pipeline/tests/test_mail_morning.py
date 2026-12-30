import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from pipeline import desk as dk, mailer

LIVE = datetime(2026, 12, 9, 6, 0, tzinfo=timezone.utc)          # the issue of 9 Dec goes live at 06:00 UTC
PAGE = {"issue": "2026-12-09", "stories": [{"uid": "a", "sz": "lead", "cat": "AI", "t": "Headline", "dek": "", "src": ["Src"]}]}


def test_roundup_email_opens_with_the_hook_in_both_formats():
    page = {**PAGE, "videos": [{"video": "shot.mp4"}]}
    hook = "Here's what happened in the last 24 hours in tech and geopolitics."
    msg = mailer.issue_message(page, "a@x.test", "https://bought.test", "https://bought.test/unsubscribe")
    assert "last 24 hours" in msg["Subject"]
    assert hook in msg.get_body(("plain",)).get_content()
    from html import unescape
    assert hook in unescape(msg.get_body(("html",)).get_content())
    archive = mailer.issue_message({**page, "review_only": True}, "a@x.test", "https://bought.test", "https://bought.test/unsubscribe")
    assert "last 24 hours" not in archive.as_string()


class Box:
    def __init__(self, fail=()):
        self.sent, self.fail = [], set(fail)

    def send(self, msg):
        if msg["To"] in self.fail:
            raise RuntimeError("refused")
        self.sent.append(msg["To"])


def desk(tmp_path):
    return dk.connect(tmp_path / "d.db")


def reader(d, email, country="", tz="", confirmed=LIVE - timedelta(days=3)):
    mailer.subscribe(d, email, confirmed, country, tz)
    mailer.confirm(d, d.execute("SELECT token FROM subscribers WHERE email=?", (email,)).fetchone()["token"], confirmed)


def due(d, now):
    return sorted(r["email"] for r in mailer.due_subscribers(d, "2026-12-09", LIVE, now))


def test_the_browser_time_zone_is_saved_with_the_country(tmp_path):
    d = desk(tmp_path)
    s = mailer.subscribe(d, "a@x.test", LIVE, "us", "America/Los_Angeles")
    assert (s["country"], s["timezone"]) == ("US", "America/Los_Angeles")
    s = mailer.subscribe(d, "b@x.test", LIVE, "US", "../../etc/passwd")      # not a real zone: kept as nothing, sign-up still works
    assert s["timezone"] is None
    assert mailer.clean_timezone("Not/AZone") is None and mailer.clean_timezone("x" * 80) is None and mailer.clean_timezone("UTC") == "UTC"
    mailer.confirm(d, s["token"], LIVE)
    mailer.subscribe(d, "b@x.test", LIVE, "FR", "Europe/Paris")             # a stranger typing a confirmed address changes nothing
    row = d.execute("SELECT country, timezone FROM subscribers WHERE email='b@x.test'").fetchone()
    assert (row["country"], row["timezone"]) == ("US", None)


def test_old_databases_get_the_new_column(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE subscribers (email TEXT PRIMARY KEY, status TEXT NOT NULL, token TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, confirm_sent_at TEXT, confirmed_at TEXT, unsubscribed_at TEXT, country TEXT)")
    c.commit()
    c.close()
    assert "timezone" in {r["name"] for r in dk.connect(path).execute("PRAGMA table_info(subscribers)")}


def test_each_reader_is_due_in_their_own_morning(tmp_path):
    d = desk(tmp_path)
    reader(d, "ist@x.test", "IN", "Asia/Kolkata")                  # 07:00 IST = 01:30 UTC, before the issue exists: next morning
    reader(d, "utc@x.test", "GB", "Europe/London")                 # 07:00 London = 07:00 UTC
    reader(d, "ny@x.test", "US", "America/New_York")               # 07:00 EST = 12:00 UTC
    reader(d, "la@x.test", "US", "America/Los_Angeles")            # 07:00 PST = 15:00 UTC
    at = lambda h, day=9: datetime(2026, 12, day, h, 0, tzinfo=timezone.utc)
    assert due(d, at(6, 9)) == []
    assert due(d, at(7)) == ["utc@x.test"]
    assert due(d, at(12)) == ["ny@x.test", "utc@x.test"]
    assert due(d, at(15)) == ["la@x.test", "ny@x.test", "utc@x.test"]
    assert due(d, datetime(2026, 12, 10, 1, 29, tzinfo=timezone.utc)) == ["la@x.test", "ny@x.test", "utc@x.test"]
    assert "ist@x.test" in due(d, datetime(2026, 12, 10, 1, 30, tzinfo=timezone.utc))


def test_a_country_with_many_zones_uses_the_browser_zone_not_a_guess(tmp_path):
    d = desk(tmp_path)
    reader(d, "east@x.test", "US", "America/New_York")
    reader(d, "west@x.test", "US", "America/Los_Angeles")
    reader(d, "none@x.test", "US", "")                             # no browser zone: the country's middle zone, not UTC
    zones = {r["email"]: mailer.reader_zone(r) for r in d.execute("SELECT * FROM subscribers")}
    assert zones["east@x.test"] == ZoneInfo("America/New_York") and zones["west@x.test"] == ZoneInfo("America/Los_Angeles")
    off = datetime(2026, 1, 15, tzinfo=timezone.utc).astimezone(zones["none@x.test"]).utcoffset()
    assert timedelta(hours=-8) < off < timedelta(hours=-5)


def test_zone_fallbacks(tmp_path):
    d = desk(tmp_path)
    reader(d, "in@x.test", "IN", "")                               # one zone in the country: that one
    reader(d, "nothing@x.test", "", "")                            # nothing known: the publish zone
    reader(d, "vpn@x.test", "JP", "America/New_York")              # chose Japan, browser says New York: the chosen country wins
    z = {r["email"]: mailer.reader_zone(r, "IST") for r in d.execute("SELECT * FROM subscribers")}
    assert z["in@x.test"].key in ("Asia/Kolkata", "Asia/Calcutta")
    assert z["nothing@x.test"] == ZoneInfo("Asia/Kolkata")
    assert z["vpn@x.test"].key == "Asia/Tokyo"


def test_a_new_reader_waits_for_their_next_morning(tmp_path):
    d = desk(tmp_path)
    reader(d, "late@x.test", "GB", "Europe/London", confirmed=datetime(2026, 12, 9, 8, 0, tzinfo=timezone.utc))   # confirmed after today's 07:00
    assert due(d, datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc)) == []
    assert due(d, datetime(2026, 12, 10, 7, 0, tzinfo=timezone.utc)) == ["late@x.test"]


def test_daylight_saving_moves_the_morning(tmp_path):
    z = ZoneInfo("America/New_York")
    start = datetime(2026, 7, 1, 0, 0, tzinfo=timezone.utc)
    assert mailer.morning_instant(z, "07:00", start) == datetime(2026, 7, 1, 11, 0, tzinfo=timezone.utc)     # EDT
    assert mailer.morning_instant(z, "07:00", datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)) == datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)   # EST


def test_nine_am_delivery_follows_local_time_from_earliest_nz_release(tmp_path):
    d = desk(tmp_path)
    for email, country, zone in [('nz@x.test', 'NZ', 'Pacific/Chatham'),
                                 ('in@x.test', 'IN', 'Asia/Kolkata'),
                                 ('us@x.test', 'US', 'America/New_York')]:
        reader(d, email, country, zone)
    live = datetime(2026, 12, 28, 19, 15, tzinfo=timezone.utc)
    check = lambda at: sorted(r['email'] for r in mailer.due_subscribers(d, '2026-12-29', live, at, '09:00', 'NZ-CHAT'))
    assert check(live) == ['nz@x.test']
    assert check(datetime(2026, 12, 29, 3, 30, tzinfo=timezone.utc)) == ['in@x.test', 'nz@x.test']
    # It is already 30 December in Chatham, so that day's send cannot be a stale issue.
    assert check(datetime(2026, 12, 29, 14, 0, tzinfo=timezone.utc)) == ['in@x.test', 'us@x.test']


def test_new_schedule_sends_late_issue_when_ready_but_never_yesterdays(tmp_path):
    d = desk(tmp_path)
    reader(d, 'in@x.test', 'IN', 'Asia/Kolkata')
    late = datetime(2026, 12, 29, 4, 0, tzinfo=timezone.utc)  # 09:30 IST
    assert [r['email'] for r in mailer.due_subscribers(d, '2026-12-29', late, late, '09:00', 'NZ-CHAT')] == ['in@x.test']
    old_live = datetime(2026, 12, 28, 19, 15, tzinfo=timezone.utc)
    assert mailer.due_subscribers(d, '2026-12-28', old_live, late, '09:00', 'NZ-CHAT') == []


def test_new_schedule_does_not_email_an_unauthorized_public_issue(tmp_path):
    d = desk(tmp_path); pub = tmp_path / 'public'; folder = pub / 'issues' / '2026-12-09'; folder.mkdir(parents=True)
    (pub / 'issues' / 'index.json').write_text(json.dumps({'latest': '2026-12-09'}))
    (folder / 'issue.json').write_text(json.dumps(PAGE))
    dk.save_settings(d, {'site_url': 'https://bought.test', 'publish_zone': 'NZ-CHAT', 'mail_mode': 'morning', 'mail_morning': '09:00'})
    d.execute("INSERT INTO issues (date, state, live_at) VALUES ('2026-12-09','live',?)", (dk.stamp(LIVE),))
    assert mailer.run_morning(d, pub, LIVE, box=Box())['skipped'] == 'no current automatic subscriber edition'


def test_nobody_gets_an_issue_twice_and_every_send_is_logged(tmp_path):
    d = desk(tmp_path)
    for e in ("a@x.test", "b@x.test"):
        reader(d, e, "GB", "Europe/London")
    now = datetime(2026, 12, 9, 7, 5, tzinfo=timezone.utc)
    box = Box()
    res = mailer.send_morning(d, PAGE, "https://bought.test", now, LIVE, box=box)
    assert (res["sent"], sorted(box.sent)) == (2, ["a@x.test", "b@x.test"])
    assert {r["email"]: r["status"] for r in d.execute("SELECT * FROM email_log WHERE issue='2026-12-09'")} == {"a@x.test": "sent", "b@x.test": "sent"}
    again = mailer.send_morning(d, PAGE, "https://bought.test", now + timedelta(minutes=10), LIVE, box=box)
    assert again["sent"] == 0 and len(box.sent) == 2
    # the blast-to-everyone send (and its Send button) honours the same log
    assert mailer.send_issue(d, PAGE, "https://bought.test", now, box=box) == {"sent": 0, "failed": 0}


def test_a_run_that_died_mid_send_never_causes_a_second_mail(tmp_path):
    d = desk(tmp_path)
    reader(d, "a@x.test", "GB", "Europe/London")
    now = datetime(2026, 12, 9, 7, 5, tzinfo=timezone.utc)
    assert mailer.claim(d, "2026-12-09", "a@x.test", now)           # the first run wrote "sending", then died
    assert not mailer.claim(d, "2026-12-09", "a@x.test", now)       # nobody else may claim it
    box = Box()
    assert mailer.send_morning(d, PAGE, "https://bought.test", now + timedelta(hours=1), LIVE, box=box)["sent"] == 0 and box.sent == []


def test_a_failed_send_is_retried_later_not_at_once(tmp_path):
    d = desk(tmp_path)
    reader(d, "a@x.test", "GB", "Europe/London")
    reader(d, "b@x.test", "GB", "Europe/London")
    now = datetime(2026, 12, 9, 7, 5, tzinfo=timezone.utc)
    box = Box(fail={"a@x.test"})
    res = mailer.send_morning(d, PAGE, "https://bought.test", now, LIVE, box=box)
    assert (res["sent"], res["failed"], box.sent) == (1, 1, ["b@x.test"])        # one bad address did not stop the other
    assert mailer.send_morning(d, PAGE, "https://bought.test", now + timedelta(minutes=10), LIVE, box=box)["failed"] == 0   # too soon
    box.fail.clear()
    assert mailer.send_morning(d, PAGE, "https://bought.test", now + timedelta(minutes=40), LIVE, box=box)["sent"] == 1
    assert sorted(box.sent) == ["a@x.test", "b@x.test"]


def test_an_old_issue_is_not_sent_as_this_mornings(tmp_path):
    d = desk(tmp_path)
    reader(d, "a@x.test", "GB", "Europe/London")
    assert due(d, LIVE + timedelta(hours=40)) == []
    assert due(d, LIVE - timedelta(hours=1)) == []


def test_unsubscribed_get_nothing_and_new_signup_is_due(tmp_path):
    d = desk(tmp_path)
    reader(d, "gone@x.test", "GB", "Europe/London")
    mailer.unsubscribe(d, d.execute("SELECT token FROM subscribers WHERE email='gone@x.test'").fetchone()["token"], LIVE)
    mailer.subscribe(d, "pending@x.test", LIVE, "GB", "Europe/London")
    assert due(d, LIVE + timedelta(hours=3)) == ["pending@x.test"]


def test_the_job_finds_the_live_issue_and_marks_it_emailed(tmp_path, monkeypatch):
    d = desk(tmp_path)
    pub = tmp_path / "public"
    (pub / "issues" / "2026-12-09").mkdir(parents=True)
    (pub / "issues" / "index.json").write_text(json.dumps({"latest": "2026-12-09"}))
    (pub / "issues" / "2026-12-09" / "issue.json").write_text(json.dumps(PAGE))
    dk.save_settings(d, {"site_url": "https://bought.test"})
    reader(d, "a@x.test", "GB", "Europe/London")
    now = datetime(2026, 12, 9, 7, 5, tzinfo=timezone.utc)
    box = Box()
    assert "skipped" in mailer.run_morning(d, pub, now, box=box)                  # the desk does not know the issue is live yet
    d.execute("INSERT INTO issues (date, state, live_at) VALUES ('2026-12-09','live',?)", (dk.stamp(LIVE),))
    res = mailer.run_morning(d, pub, now, box=box)
    assert res["sent"] == 1 and box.sent == ["a@x.test"]
    assert d.execute("SELECT emailed_at FROM issues WHERE date='2026-12-09'").fetchone()[0]
    assert mailer.run_morning(d, pub, now + timedelta(minutes=10), box=box)["sent"] == 0
    dk.save_settings(d, {"mail_mode": "at_publish"})
    assert "skipped" in mailer.run_morning(d, pub, now, box=box)


def test_timer_sends_authorized_daily_paper_at_release_and_deduplicates(tmp_path):
    d=desk(tmp_path);pub=tmp_path/'public';folder=pub/'issues'/'2026-12-09';folder.mkdir(parents=True)
    (pub/'issues/index.json').write_text(json.dumps({'latest':'2026-12-09'}))
    page={**PAGE,'subscriber_email_authorized':True,'review_only':False,
          'stories':[{**PAGE['stories'][0],'uid':str(i),'t':f'Report {i}','dek':'What happened.','why':'Why it matters.','src':['Src',f'https://source.test/{i}']} for i in range(50)]}
    (folder/'issue.json').write_text(json.dumps(page))
    dk.save_settings(d,{'site_url':'https://bought.test','mail_mode':'at_publish'})
    reader(d,'a@x.test','IN','Asia/Kolkata')
    d.execute("INSERT INTO issues(date,state,live_at) VALUES('2026-12-09','live',?)",(dk.stamp(LIVE),))
    box=Box()
    assert mailer.run_morning(d,pub,LIVE,box=box)['sent']==1
    assert mailer.run_morning(d,pub,LIVE+timedelta(minutes=10),box=box)['sent']==0
    assert box.sent==['a@x.test']
    page['review_only']=True;(folder/'issue.json').write_text(json.dumps(page))
    assert 'skipped' in mailer.run_morning(d,pub,LIVE+timedelta(minutes=20),box=box)
