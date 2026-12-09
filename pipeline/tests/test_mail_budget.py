from datetime import datetime, timedelta, timezone

from pipeline import desk as dk, mailer
from pipeline.tests.test_mail_morning import Box, LIVE, PAGE, reader

NOW = LIVE + timedelta(hours=2)


def desk(tmp_path):
    return dk.connect(tmp_path / "d.db")


def test_the_free_plan_allowance_counts_every_kind_of_mail(tmp_path):
    d = desk(tmp_path)
    assert mailer.budget(d, NOW) == 90 and mailer.budget(d, NOW, "confirm") == 100       # 10 are kept back for confirmations
    for _ in range(95):
        mailer.note_sent(d, NOW, "issue")
    assert mailer.budget(d, NOW) == 0 and mailer.budget(d, NOW, "confirm") == 5          # an edition send stops; sign-ups still get their link
    assert mailer.budget(d, NOW + timedelta(days=1)) == 90                                # a new UTC day starts fresh
    for i in range(3000):
        d.execute("INSERT INTO mail_out VALUES (?,?)", (dk.stamp(datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc) + timedelta(minutes=i)), "issue"))
    assert mailer.budget(d, datetime(2026, 12, 30, 12, tzinfo=timezone.utc), "confirm") == 0   # the month is used up
    assert mailer.budget(d, datetime(2027, 1, 2, 12, tzinfo=timezone.utc)) == 90


def test_morning_send_stops_at_the_allowance_and_the_rest_stay_due(tmp_path):
    d = desk(tmp_path)
    for i in range(95):
        reader(d, f"r{i}@x.test")
    box = Box()
    first = mailer.send_morning(d, PAGE, "https://bought.test", NOW, LIVE, box=box)
    assert first["sent"] == 90 and first["held_back"] == 5 and len(box.sent) == 90
    again = mailer.send_morning(d, PAGE, "https://bought.test", NOW + timedelta(minutes=10), LIVE, box=box)
    assert again["sent"] == 0 and len(box.sent) == 90                                    # nothing more today, and nobody gets it twice
    nxt = mailer.send_morning(d, PAGE, "https://bought.test", NOW + timedelta(days=1) - timedelta(hours=3), LIVE, box=box)
    assert nxt["sent"] == 5 and len(set(box.sent)) == 95                                 # the next UTC day, still inside the 36 hours: the rest go out


def test_confirmations_count_and_stop_at_the_hundred(tmp_path):
    d = desk(tmp_path)
    for i in range(104):
        mailer.subscribe(d, f"p{i}@x.test", NOW)
    box = Box()
    assert mailer.send_confirmations(d, "https://bought.test", NOW, box=box) == 100
    assert mailer.send_confirmations(d, "https://bought.test", NOW, box=box) == 0
    assert d.execute("SELECT COUNT(*) FROM mail_out WHERE kind='confirm'").fetchone()[0] == 100
    assert mailer.send_confirmations(d, "https://bought.test", NOW + timedelta(days=1), box=box) == 4


def test_a_failed_send_uses_no_allowance(tmp_path):
    d = desk(tmp_path)
    reader(d, "a@x.test"); reader(d, "b@x.test")
    out = mailer.send_morning(d, PAGE, "https://bought.test", NOW, LIVE, box=Box(fail={"a@x.test"}))
    assert (out["sent"], out["failed"]) == (1, 1)
    assert d.execute("SELECT COUNT(*) FROM mail_out").fetchone()[0] == 1
