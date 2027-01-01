"""Admin's Structure page: the owner's map of how Bought works, with real numbers and the real settings behind its nodes."""
import json
import re
from datetime import timedelta

from pipeline import daily_release, desk as dk, structure_page as sp
from pipeline.tests.test_desk import NOW, env, web          # noqa: F401  (fixtures)


def test_every_step_is_on_the_map_and_opens_its_own_details(env, web):      # noqa: F811
    cookie = web.login()
    r = web.call("GET", "/admin/structure", cookie=cookie)
    assert r.status == 200 and ">Structure</a>" in r.text and "<h1>Structure</h1>" in r.text
    keys = [k for k, *_ in sp.NODES]
    assert len(keys) == len(set(keys)) == 25 and {k for k, _ in sp.STEPS} == set(keys)
    for k in keys:
        assert r.text.count(f'href="#p-{k}"') >= 2 and r.text.count(f'id="p-{k}"') == 1, k       # on the map, in the phone's list, and one panel
    assert {a for a, *_ in sp.EDGES} | {b for _, b, *_ in sp.EDGES} == set(keys)                   # nothing stands alone
    for name in ("Trigger time", "Scraping algorithm", "1000 news bucket", "200 news bucket", "65 news bucket", "15 news backup", "Today's news",
                 "Social KPIs", "Website KPIs", "Metrics KPIs", "Category placement", "News deleted?", "Get from backup"):
        assert name.replace("'", "&#x27;") in r.text or name in r.text, name
    assert " IST" not in r.text and "India" not in r.text and "UTC" in r.text
    assert r.text.count("<script>") == 2 and "nothing yet" in r.text          # only the clock and the list script every page has; an empty server still draws


def test_a_time_changed_on_the_map_is_the_time_the_server_works_by(env, web):      # noqa: F811
    cookie = web.login()
    desk = dk.connect()
    date = dk.working_date(desk, NOW)
    before = dk.start_at(date, dk.get_settings(desk))
    r = web.call("POST", "/admin/settings", "back=structure&prepare_hours=8", cookie=cookie)
    assert r.status == 303 and r.headers["Location"].startswith("/admin/structure?") and "Saved" in r.headers["Location"]
    s = dk.get_settings(desk)
    assert s["prepare_hours"] == "8" and dk.start_at(date, s) - before == timedelta(hours=int(dk.DEFAULTS["prepare_hours"]) - 8)
    r = web.call("POST", "/admin/settings", "back=structure&publish_utc=21%3A30", cookie=cookie)
    assert r.status == 303 and r.headers["Location"].startswith("/admin/structure?")
    s = dk.get_settings(desk)
    due = dk.due_at(dk.working_date(desk, NOW), s)
    assert due.astimezone(sp.timezone.utc).strftime("%H:%M") == "21:30"
    page = web.call("GET", "/admin/structure", cookie=cookie).text
    assert "21:30 UTC" in page and (due - timedelta(hours=8)).astimezone(sp.timezone.utc).strftime("%H:%M UTC") in page      # the paper moved, and collecting with it
    assert 'value="21:30"' in web.call("GET", "/admin/settings", cookie=cookie).text                                          # the Times page reads the same setting
    bad = web.call("POST", "/admin/settings", "back=structure&prepare_hours=40", cookie=cookie)
    assert bad.status == 303 and bad.headers["Location"].startswith("/admin/structure?") and "e=" in bad.headers["Location"]
    assert dk.get_settings(desk)["prepare_hours"] == "8"
    assert web.call("POST", "/admin/settings", "prepare_hours=9", cookie=cookie).headers["Location"].startswith("/admin/settings?")      # the Times page still returns to itself
    moved = web.call("POST", "/admin/settings", "back=structure&engine_mode=shadow", cookie=cookie)
    assert moved.status == 303 and dk.get_settings(desk)["engine_mode"] == "shadow" and "only watching" in web.call("GET", "/admin/structure", cookie=cookie).text


def test_the_three_video_times_are_saved_from_the_map(env, web):      # noqa: F811
    from pipeline.social import schedule, store
    cookie = web.login()
    desk = dk.connect()
    store.migrate(desk)
    page = web.call("GET", "/admin/structure", cookie=cookie).text
    release = re.search(r'name="release_at" value="(\d\d:\d\d)"', page).group(1)
    was = re.findall(r'name="video_(\d)" value="(\d\d:\d\d)"', page)
    assert [n for n, _ in was] == ["1", "2", "3"] and release == schedule.next_release(desk, NOW).strftime("%H:%M")
    h, m = map(int, release.split(":"))
    first = f"{(h + 1) % 24:02d}:{m:02d}"
    r = web.call("POST", "/admin/social/settings", f"back=structure&release_at={release}&video_1={first}&video_2={was[1][1]}&video_3={was[2][1]}".replace(":", "%3A"), cookie=cookie)
    assert r.status == 303 and r.headers["Location"].startswith("/admin/structure?m="), r.headers["Location"]
    assert store.settings(desk)["slots"].split(",")[0] == "60"
    bad = web.call("POST", "/admin/social/settings", f"back=structure&release_at={release}&video_1={first}&video_2={first}&video_3={was[2][1]}".replace(":", "%3A"), cookie=cookie)
    assert bad.headers["Location"].startswith("/admin/structure?e=") and store.settings(desk)["slots"].split(",")[0] == "60"


def test_the_numbers_come_from_what_the_edition_recorded(env, web):      # noqa: F811
    desk = dk.connect()
    date = dk.working_date(desk, NOW)
    base = daily_release.root_for(date)
    base.mkdir(parents=True)
    (base / "intake-stats.json").write_text(json.dumps({"read": 1042, "sources": 131, "unique": 990, "duplicates": 52, "expired": 30, "off_brief": 210, "on_brief": 750}))
    (base / "candidate-check.json").write_text(json.dumps({"available": 410, "dated_candidate_ids": ["x"] * 88, "exclusion_counts": {"thin_source": 31, "unavailable": 12}}))
    (base / "spares.json").write_text(json.dumps({"issue": date, "spares": [{"id": str(n)} for n in range(15)]}))
    (base / "preparation.json").write_text(json.dumps({"status": "awaiting_editorial", "selected_count": 50}))
    page = web.call("GET", "/admin/structure", cookie=web.login()).text
    for words in ("1,042 collected", ">750<", ">292<", "88 of 410 passed", "15 ready", "Waiting for the writing", "Too little text on the original page", "The original page could not be opened"):
        assert words in page, words
    assert "Not built yet" in page          # what the map shows but the server does not do yet is said on the node
