"""Admin's Structure page: the owner's map of how Bought works, with real numbers and the real settings behind its nodes."""
import json
import re
from datetime import timedelta

from pipeline import daily_release, desk as dk, structure_page as sp
from pipeline.tests.test_desk import NOW, env, web          # noqa: F401  (fixtures)


def test_market_times_follow_daylight_saving_and_previous_day():
    winter = sp.markets("2027-01-02")
    summer = sp.markets("2027-07-02")
    assert "14:00 UTC" in winter and "13:00 UTC" in summer
    assert "19:15 UTC · previous day" in winter
    assert "20:15 UTC · previous day" in summer
    assert "03:30 UTC" in winter and "03:30 UTC" in summer


def test_every_step_is_on_the_map_and_opens_its_own_details(env, web):      # noqa: F811
    cookie = web.login()
    r = web.call("GET", "/admin/structure", cookie=cookie)
    assert r.status == 200 and ">Structure</a>" in r.text and "<h1>Structure</h1>" in r.text
    keys = [k for k, *_ in sp.NODES]
    assert len(keys) == len(set(keys)) == 25 and {k for k, _ in sp.STEPS} == set(keys)
    for k in keys:
        assert r.text.count(f'href="#p-{k}"') >= 2 and r.text.count(f'id="p-{k}"') == 1, k       # on the map, in the phone's list, and one panel
    assert {a for a, *_ in sp.EDGES} | {b for _, b, *_ in sp.EDGES} == set(keys)                   # nothing stands alone
    lines = {(a, b) for a, b, *_ in sp.EDGES}
    for pair in (("trigger", "algo"), ("algo", "b1000"), ("b1000", "repo"), ("repo", "accepted"), ("repo", "rejected"), ("b1000", "b200"), ("b200", "b65"), ("b65", "backup15"),
                 ("b65", "ai"), ("ai", "today"), ("today", "publish"), ("publish", "socials"), ("publish", "newspaper"), ("socials", "social_kpis"), ("newspaper", "web_kpis"),
                 ("newspaper", "deleted"), ("deleted", "get_backup"), ("backup15", "get_backup"), ("social_kpis", "metrics"), ("web_kpis", "metrics"), ("metrics", "algo"), ("metrics", "admin")):
        assert pair in lines and pair[::-1] not in lines, pair                                     # the owner's map, in its direction
    for name in ("Trigger time", "Scraping algorithm", "1000 news bucket", "200 news bucket", "65 news bucket", "15 news backup", "Today's news",
                 "Social KPIs", "Website KPIs", "Metrics KPIs", "Category placement", "News deleted?", "Get from backup"):
        assert name.replace("'", "&#x27;") in r.text or name in r.text, name
    assert " IST" not in r.text and "India" in r.text and "UTC" in r.text
    assert r.text.count("<script>") == 2 and "nothing yet" in r.text          # only the clock and the list script every page has; an empty server still draws


def test_a_time_changed_on_the_map_is_the_time_the_server_works_by(env, web):      # noqa: F811
    cookie = web.login()
    desk = dk.connect()
    date = dk.working_date(desk, NOW)
    before = dk.start_at(date, dk.get_settings(desk))
    page = web.call("GET", "/admin/structure", cookie=cookie).text
    forms = {m.group(1): m.group(2) for m in re.finditer(r'<section class="pn" id="p-(\w+)".*?(<form method="post".*?</form>|</section>)', page, re.S)}
    named = lambda key: (re.search(r'action="([^"]+)"', forms[key]).group(1), set(re.findall(r'name="(\w+)"', forms[key])))
    assert named("trigger") == ("/admin/settings", {"back", "prepare_hours"}) and named("newspaper") == ("/admin/settings", {"back", "publish_utc"})       # the fields the server reads
    assert named("algo") == ("/admin/settings", {"back", "engine_mode", "engine_min_per_category"}) and named("emails") == ("/admin/settings", {"back", "mail_morning"})
    assert named("socials") == ("/admin/social/settings", {"back", "release_at", "video_1", "video_2", "video_3"})
    r = web.call("POST", "/admin/settings", "back=structure&prepare_hours=8", cookie=cookie)
    assert r.status == 303 and r.headers["Location"] == "/admin/structure?m=Saved."              # no date: the page always shows the coming paper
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
    moved = web.call("POST", "/admin/settings", "back=structure&engine_mode=shadow&engine_min_per_category=5&mail_morning=07%3A30", cookie=cookie)
    s = dk.get_settings(desk)
    assert moved.status == 303 and (s["engine_mode"], s["engine_min_per_category"], s["mail_morning"]) == ("shadow", "5", "07:30")
    page = web.call("GET", "/admin/structure", cookie=cookie).text
    assert "only watching" in page and "Spares are prepared only when the algorithm picks the paper" in page and "20 places kept for each category" not in page
    # `back` only chooses between two fixed pages, and the date never reaches a header as it came
    for evil in ("//evil.test", "https%3A%2F%2Fevil.test", "structure%0d%0aX-Injected%3A1"):
        where = web.call("POST", "/admin/settings", f"back={evil}&prepare_hours=9", cookie=cookie).headers
        assert where["Location"].startswith("/admin/settings?") and "X-Injected" not in where
    bad = web.call("POST", "/admin/settings", "date=2026-11-06%0d%0aX-Injected%3A1&prepare_hours=9", cookie=cookie).headers
    assert "X-Injected" not in bad and "%0D%0A" in bad["Location"].upper()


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
    # the stored pool's totals (read 9000) are not one paper's numbers: the run's own counters and the last 24 hours are
    (base / "intake-stats.json").write_text(json.dumps({"read": 9000, "on_brief": 7000, "off_brief": 1500, "intake_at": dk.stamp(NOW),
                                                        "scrape": {"items_seen": 1042, "new_items": 310, "skipped_items": 732, "feeds_attempted": 131, "feeds_failed": 4}}))
    from pipeline import db
    news = db.connect(dk.data_dir() / "news.db")
    already = news.execute("SELECT COUNT(*) FROM articles WHERE status LIKE 'selected%' OR status='new'").fetchone()[0]      # the fixture's own fresh stories
    def story(n, status, reason, hours):
        at = dk.stamp(NOW - timedelta(hours=hours))
        news.execute("INSERT INTO articles (id,canonical_url,source,category,source_weight,title,summary,published_at,fetched_at,score,status,reject_reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                     (f"{n:016x}", f"https://news.test/{n}", "Paper", "AI", 3, f"Story {n}", "s", at, at, 1.0, status, reason))
    for n in range(7):
        story(n, "new", None, 2)
    story(20, "rejected", "rules:off brief", 3), story(21, "rejected", "duplicate_of:0", 3), story(22, "rejected", "rules:not news", 5)
    story(23, "expired", None, 6), story(24, "expired", "issue:2026-11-06", 6)          # kept when the paper was made; aged out or published since
    story(30, "new", None, 40), story(31, "rejected", "rules:off brief", 40)          # older than the 24 hours: not this paper's
    news.commit()
    (base / "candidate-check.json").write_text(json.dumps({"available": 410, "ranked_candidates": ["c"] * 200, "dated_candidate_ids": ["x"] * 88,
                                                            "exclusion_counts": {"thin_source": 31, "unavailable": 12, "page_error:TimeoutError": 5, "page_error:OSError": 2}}))
    (base / "selection-revisions" / "a").mkdir(parents=True)
    (base / "selection-revisions" / "a" / "replacement-record.json").write_text(json.dumps({"replacements": [{"old_id": "1", "prepared_spare": True}, {"old_id": "2"}, {"old_id": "3", "prepared_spare": False}]}))
    (base / "spares.json").write_text(json.dumps({"issue": date, "spares": [{"id": str(n)} for n in range(15)]}))
    (base / "preparation.json").write_text(json.dumps({"status": "awaiting_editorial", "selected_count": 50}))
    page = web.call("GET", "/admin/structure", cookie=web.login()).text
    for words in ("1,042 read · 310 new", f"{already + 9} in 24 hours", "3 in 24 hours", "127 of 131", "88 of 200 passed", "<dt>Already known</dt><dd>0</dd>",
                  "<dt>Left out at the feed</dt><dd>732</dd>", "The original page could not be read</dt><dd>7</dd>", "<dt>Spares used in this paper</dt><dd>1</dd>",
                  "<dt>Replaced from the wider pool</dt><dd>2</dd>", "15 ready", "Waiting for the writing", "Too little text on the original page", "The original page could not be opened"):
        assert words in page, words
    assert "9,000" not in page and "7,000" not in page
    assert "Not built yet" in page          # what the map shows but the server does not do yet is said on the node


def test_the_state_is_the_coming_papers_own_and_older_numbers_say_whose_they_are(env, web):      # noqa: F811
    desk = dk.connect()
    date = dk.working_date(desk, NOW)
    earlier = (sp.datetime.strptime(date, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
    old = daily_release.root_for(earlier)
    old.mkdir(parents=True)
    (old / "intake-stats.json").write_text(json.dumps({"read": 5, "intake_at": dk.stamp(NOW - timedelta(days=1)), "scrape": {"items_seen": 900, "new_items": 200, "skipped_items": 600}}))
    (old / "preparation.json").write_text(json.dumps({"status": "ready", "detail": "<b>yesterday</b>"}))
    cookie = web.login()
    page = web.call("GET", "/admin/structure", cookie=cookie).text
    assert "Not started yet" in page and "Ready, waiting for its time" not in page          # yesterday's paper was ready; the coming one has not begun
    assert "The numbers on the buckets are from the paper of" in page and "900 read · 200 new" in page and "<dt>Already known</dt><dd>100</dd>" in page
    new = daily_release.root_for(date)
    new.mkdir(parents=True)
    (new / "preparation.json").write_text(json.dumps({"status": "collecting", "detail": "<script>x</script>"}))
    page = web.call("GET", "/admin/structure", cookie=cookie).text
    assert "Collecting news" in page and "<script>x</script>" not in page and "&lt;script&gt;x&lt;/script&gt;" in page


def test_a_broken_record_file_never_breaks_the_page(env, web):      # noqa: F811
    desk = dk.connect()
    base = daily_release.root_for(dk.working_date(desk, NOW))
    base.mkdir(parents=True)
    (base / "intake-stats.json").write_text(json.dumps({"scrape": "no", "intake_at": 7}))
    (base / "candidate-check.json").write_text(json.dumps({"exclusion_counts": {"thin_source": "many"}, "ranked_candidates": "x", "dated_candidate_ids": None, "available": "lots"}))
    (base / "spares.json").write_text(json.dumps({"spares": "none"}))
    (base / "preparation.json").write_text(json.dumps(["not", "an", "object"]))
    cookie = web.login()
    assert web.call("GET", "/admin/structure", cookie=cookie).status == 200
    (base / "intake-stats.json").write_text("[1, 2]")
    assert web.call("GET", "/admin/structure", cookie=cookie).status == 200
    assert web.call("GET", "/admin/structure?date=0001-01-01", cookie=cookie).status in (200, 400)
