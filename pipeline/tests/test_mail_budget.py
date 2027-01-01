from datetime import datetime, timedelta, timezone

from pipeline import desk as dk, mailer
from pipeline.tests.test_mail_morning import Box, LIVE, PAGE, reader

NOW = LIVE + timedelta(hours=2)


def desk(tmp_path):
    return dk.connect(tmp_path / "d.db")


def test_the_free_plan_allowance_counts_every_kind_of_mail(tmp_path):
    d = desk(tmp_path)
    assert mailer.budget(d, NOW) == 90 and mailer.budget(d, NOW, "other") == 100       # 10 are kept back for other mail
    for _ in range(95):
        mailer.note_sent(d, NOW, "issue")
    assert mailer.budget(d, NOW) == 0 and mailer.budget(d, NOW, "other") == 5          # an issue send stops at its limit
    assert mailer.budget(d, NOW + timedelta(days=1)) == 90                                # a new UTC day starts fresh
    for i in range(3000):
        d.execute("INSERT INTO mail_out VALUES (?,?)", (dk.stamp(datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc) + timedelta(minutes=i)), "issue"))
    assert mailer.budget(d, datetime(2026, 12, 30, 12, tzinfo=timezone.utc), "other") == 0   # the month is used up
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


def test_signups_use_no_email_allowance(tmp_path):
    d = desk(tmp_path)
    for i in range(104):
        mailer.subscribe(d, f"p{i}@x.test", NOW)
    assert d.execute("SELECT COUNT(*) FROM subscribers WHERE status='confirmed'").fetchone()[0] == 104
    assert d.execute("SELECT COUNT(*) FROM mail_out").fetchone()[0] == 0


def test_a_failed_send_uses_no_allowance(tmp_path):
    d = desk(tmp_path)
    reader(d, "a@x.test"); reader(d, "b@x.test")
    out = mailer.send_morning(d, PAGE, "https://bought.test", NOW, LIVE, box=Box(fail={"a@x.test"}))
    assert (out["sent"], out["failed"]) == (1, 1)
    assert d.execute("SELECT COUNT(*) FROM mail_out").fetchone()[0] == 1


def test_configured_ses_budget_uses_rolling_day(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_MAIL_DAILY_CAP", "500")
    monkeypatch.setenv("BOUGHT_MAIL_MONTHLY_CAP", "10000")
    monkeypatch.setenv("BOUGHT_MAIL_RESERVE", "10")
    monkeypatch.setenv("BOUGHT_MAIL_DAILY_WINDOW", "rolling_24h")
    d = desk(tmp_path)
    mailer.note_sent(d, NOW - timedelta(hours=23), "issue")
    mailer.note_sent(d, NOW - timedelta(hours=25), "issue")
    assert mailer.budget(d, NOW) == 489
    assert mailer.budget(d, NOW, "other") == 499


def test_invalid_mail_budget_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_MAIL_DAILY_CAP", "unlimited")
    assert mailer.budget(desk(tmp_path), NOW) == 0


def test_the_last_time_zone_does_not_lose_a_minute_each_day_at_capacity(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_MAIL_DAILY_WINDOW", "rolling_24h")
    monkeypatch.setenv("BOUGHT_MAIL_DAILY_CAP", "11")
    monkeypatch.setenv("BOUGHT_MAIL_RESERVE", "10")
    d, box = desk(tmp_path), Box()
    reader(d, "late@example.invalid", tz="Pacific/Honolulu")
    start = datetime(2027, 1, 1, 19, 0, tzinfo=timezone.utc)
    for i in range(31):
        target = start + timedelta(days=i)
        page = {**PAGE, "issue": target.date().isoformat()}
        live = target - timedelta(hours=23, minutes=50)
        if i:
            assert mailer.budget(d, target - timedelta(seconds=1)) == 0
        result = mailer.send_morning(d, page, "https://bought.test", target, live,
                                     morning="09:00", publish_zone="NZ-CHAT", box=box)
        assert result["sent"] == 1 and mailer.budget(d, target) == 0
    assert len(box.sent) == 31


def test_month_and_calendar_day_still_include_midnight(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_MAIL_DAILY_CAP", "11")
    monkeypatch.setenv("BOUGHT_MAIL_MONTHLY_CAP", "12")
    monkeypatch.setenv("BOUGHT_MAIL_RESERVE", "10")
    monkeypatch.setenv("BOUGHT_MAIL_DAILY_WINDOW", "utc_day")
    d = desk(tmp_path)
    first = datetime(2027, 1, 1, tzinfo=timezone.utc)
    mailer.note_sent(d, first, "issue")
    assert mailer.budget(d, first + timedelta(hours=23)) == 0
    monkeypatch.setenv("BOUGHT_MAIL_DAILY_WINDOW", "rolling_24h")
    assert mailer.budget(d, first + timedelta(days=1)) == 1
    mailer.note_sent(d, first + timedelta(days=1), "issue")
    assert mailer.budget(d, first + timedelta(days=2)) == 0
    assert mailer.budget(d, first.replace(month=2)) == 1


def test_full_month_capacity_accounts_for_its_actual_length(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_MAIL_DAILY_CAP", "1000")
    monkeypatch.setenv("BOUGHT_MAIL_MONTHLY_CAP", "30000")
    monkeypatch.setenv("BOUGHT_MAIL_RESERVE", "10")
    d = desk(tmp_path)
    first = datetime(2027, 1, 1, tzinfo=timezone.utc)
    assert mailer.delivery_summary(d, first)["limits"]["sustainable"] == 967
    assert mailer.delivery_summary(d, first.replace(month=2))["limits"]["sustainable"] == 990


def test_ses_morning_reaches_more_than_100_without_duplicates(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_MAIL_DAILY_CAP", "1000")
    monkeypatch.setenv("BOUGHT_MAIL_MONTHLY_CAP", "30000")
    monkeypatch.setenv("BOUGHT_MAIL_DAILY_WINDOW", "rolling_24h")
    monkeypatch.setenv("BOUGHT_MAIL_RESERVE", "10")
    d, box = desk(tmp_path), Box()
    for i in range(250):
        for _ in range(2):
            mailer.subscribe(d, f"reader{i}@example.invalid", LIVE - timedelta(days=1), timezone="UTC")
    nine = LIVE.replace(hour=9)

    def tick(at):
        return mailer.send_morning(d, PAGE, "https://bought.test", at, LIVE,
                                   morning="09:00", publish_zone="NZ-CHAT", box=box)

    assert mailer.budget(d, nine) == 990
    assert tick(nine - timedelta(seconds=1))["sent"] == 0
    initial = tick(nine)
    assert initial["sent"] == 250 and initial["held_back"] == initial["failed"] == 0
    assert tick(nine + timedelta(minutes=1))["sent"] == 0
    assert len(set(box.sent)) == len(box.sent) == 250
    assert mailer.budget(d, nine) == 740
