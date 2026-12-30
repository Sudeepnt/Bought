from pipeline import admin_pages, desk


def settings(**changes):
    return {**desk.DEFAULTS, "publish_time": "08:55", "publish_zone": "NZ-CHAT",
            "mail_mode": "morning", "mail_morning": "09:00", **changes}


def test_production_dates_show_chatham_clock_in_india_and_local_mail():
    card = admin_pages.production_schedule("2026-12-30", settings(), {})
    for text in ("29 Dec 12:40 IST", "29 Dec 21:40 IST", "30 Dec 00:40 IST",
                 "09:00 in each subscriber’s time zone"):
        assert text in card
    assert "11:30 IST" not in card
    winter = admin_pages.production_schedule("2027-06-05", settings(), {})
    assert "04 Jun 13:40 IST" in winter and "05 Jun 01:40 IST" in winter


def test_production_uses_recorded_target_and_distinguishes_mail_at_release():
    card = admin_pages.production_schedule("2026-12-30", settings(mail_mode="at_publish"), {
        "release_at": "2026-12-30T06:00:00Z", "ready_by": "2026-12-30T03:00:00Z"})
    assert "30 Dec 11:30 IST" in card and "30 Dec 08:30 IST" in card
    assert "Newsletter delivery at publication" in card and "09:00 in" not in card
