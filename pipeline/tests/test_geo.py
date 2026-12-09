"""Country from an IP address (pipeline/geo.py) and the country kept with a newsletter sign-up."""
import sqlite3
from datetime import datetime, timezone

from pipeline import desk as dk, geo, mailer

NOW = datetime(2026, 12, 9, 6, 0, tzinfo=timezone.utc)
V4 = ["1.0.0.0,1.0.0.255,AU", "1.0.1.0,1.0.1.255,AU", "49.32.0.0,49.47.255.255,IN", "81.2.0.0,81.2.255.255,GB", "8.8.0.0,8.8.255.255,US"]
V6 = ["2001:4860::,2001:4860:ffff:ffff:ffff:ffff:ffff:ffff,US", "2a00:1450::,2a00:1450:ffff:ffff:ffff:ffff:ffff:ffff,IE"]


def table(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_DATA", str(tmp_path))
    geo.build(V4, V6, geo.path())
    return geo.Table(geo.path().read_bytes())


def test_lookup_ipv4_ipv6_and_gaps(tmp_path, monkeypatch):
    t = table(tmp_path, monkeypatch)
    assert t.find("49.37.8.1") == "IN" and t.find("81.2.69.142") == "GB" and t.find("8.8.8.8") == "US"
    assert t.find("1.0.0.77") == "AU" and t.find("1.0.1.9") == "AU"
    assert t.find("2a00:1450:4001:81b::200e") == "IE" and t.find("2001:4860:4860::8888") == "US"
    assert t.find("::ffff:8.8.8.8") == "US"                      # an IPv4 address that arrived as IPv6
    assert t.find("9.9.9.9") == "" and t.find("2606:4700::1") == ""   # not in the list


def test_private_and_bad_addresses_give_nothing(tmp_path, monkeypatch):
    t = table(tmp_path, monkeypatch)
    for ip in ("127.0.0.1", "10.1.2.3", "192.168.0.9", "::1", "fe80::1", "", "not an ip", "999.1.1.1"):
        assert t.find(ip) == ""


def test_missing_or_broken_file_is_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_DATA", str(tmp_path))
    assert geo.country("8.8.8.8") == ""
    geo.path().parent.mkdir(parents=True)
    geo.path().write_bytes(b"garbage")
    assert geo.country("8.8.8.8") == ""
    geo.build(V4, V6, geo.path())                                  # a new file is picked up without a restart
    assert geo.country("8.8.8.8") == "US"


def test_signup_keeps_a_valid_country_only(tmp_path):
    desk = dk.connect(tmp_path / "desk.db")
    mailer.subscribe(desk, "a@example.com", NOW, "in")
    mailer.subscribe(desk, "b@example.com", NOW, "<script>")
    mailer.subscribe(desk, "c@example.com", NOW)
    for i, bad in enumerate(("XX", "ZZ", "USA", "I", "12", " ", "\u0130N")):      # not countries
        mailer.subscribe(desk, f"bad{i}@example.com", NOW, bad)
    got = {r["email"]: r["country"] for r in desk.execute("SELECT email, country FROM subscribers")}
    assert got.pop("a@example.com") == "IN" and set(got.values()) == {None}


def test_a_known_address_keeps_its_country(tmp_path):
    desk = dk.connect(tmp_path / "desk.db")
    mailer.subscribe(desk, "a@example.com", NOW, "IN")
    mailer.subscribe(desk, "a@example.com", NOW, "FR")             # someone else typing the address must not change it
    assert mailer.subscribe(desk, "a@example.com", NOW)["country"] == "IN"
    mailer.unsubscribe(desk, mailer.subscribe(desk, "a@example.com", NOW)["token"], NOW)
    assert mailer.subscribe(desk, "a@example.com", NOW, "FR")["country"] == "FR"   # coming back is a fresh sign-up


def test_old_database_gets_the_column(tmp_path):
    path = tmp_path / "desk.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE subscribers (email TEXT PRIMARY KEY, status TEXT NOT NULL, token TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, confirm_sent_at TEXT, confirmed_at TEXT, unsubscribed_at TEXT)")
    old.execute("INSERT INTO subscribers VALUES ('x@example.com','confirmed','t','2026-01-01T00:00:00Z',NULL,NULL,NULL)")
    old.commit(); old.close()
    desk = dk.connect(path)
    assert desk.execute("SELECT country FROM subscribers").fetchone()["country"] is None


def test_browser_time_zone_fallback():
    assert geo.zone_country("Asia/Calcutta") == "IN" and geo.zone_country("Asia/Kolkata") == "IN"   # old and new names of one zone
    assert geo.zone_country("America/New_York") == "US" and geo.zone_country("Europe/London") == "GB"
    assert geo.zone_country("UTC") == "" and geo.zone_country("") == "" and geo.zone_country("<x>") == ""


def test_stale_list_is_refreshed_and_a_fresh_one_is_left_alone(tmp_path, monkeypatch):
    import os, time
    monkeypatch.setenv("BOUGHT_DATA", str(tmp_path))
    monkeypatch.setattr(geo, "update", lambda *a: 0)                  # no real download in a test
    assert geo.stale() and geo.refresh_in_background() is not None    # missing: a download starts
    geo.build(V4, V6, geo.path())
    assert not geo.stale() and geo.refresh_in_background() is None
    old = time.time() - 40 * 86400
    os.utime(geo.path(), (old, old))
    assert geo.stale()


def test_failed_download_never_raises_and_keeps_the_old_file(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_DATA", str(tmp_path))
    geo.build(V4, V6, geo.path())
    import os, time
    old = time.time() - 40 * 86400
    os.utime(geo.path(), (old, old))
    monkeypatch.setattr(geo, "update", lambda *a: (_ for _ in ()).throw(OSError("offline")))
    geo.refresh_in_background().join(5)
    assert geo.country("8.8.8.8") == "US"


def test_every_country_the_form_offers_is_accepted_and_the_list_matches_the_page():
    assert len(geo.COUNTRIES) == 250 and {"IN", "US", "GB", "DE", "FR", "BR", "JP", "AU"} <= geo.COUNTRIES
    assert all(mailer.clean_country(c.lower()) == c for c in geo.COUNTRIES)
    import re, pathlib
    page = (pathlib.Path(__file__).parents[2] / "public/js/main.js").read_text()
    assert set(re.search(r'const CODES="([A-Z ]+)"', page).group(1).split()) == geo.COUNTRIES      # the form offers exactly these


def test_every_country_the_list_can_answer_is_selectable_in_the_form():
    p = geo.path()
    if not p.exists():
        return
    assert set(geo.Table(p.read_bytes()).names) <= geo.COUNTRIES          # so a guess is never a blank box
