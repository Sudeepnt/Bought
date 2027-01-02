"""The reader counter (analytics.py), the Dashboard and All news pages, and what they promise about privacy."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone

from pipeline import analytics, charts, dashboard as dash, dash_pages, desk as dk, security as sec, server
from test_desk import D, NOW, add, app_for, env, public, web  # noqa: F401  (pytest fixtures)

PHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1"
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 Safari/605.1.15"
AT = datetime(2026, 11, 6, 6, 30, tzinfo=timezone.utc)        # days and hours are counted in UTC


def collector(tmp_path):
    return analytics.Collector(tmp_path / "stats.db", "bought.example")


def visit(c, ip="1.2.3.4", ua=PHONE, at=AT, **extra):
    return c.add({"k": "visit", "i": "2026-11-06", "v": "paper", "l": "en", "z": "Asia/Kolkata", **extra}, ip, ua, at)


def test_a_reader_counts_once_a_day_however_often_they_come(tmp_path):
    c = collector(tmp_path)
    for _ in range(5):
        visit(c)
    visit(c, n=True, ip="5.6.7.8", r="https://www.google.com/search?q=secret")
    visit(c, ua=MAC)                                             # same address, another browser: another person
    visit(c, at=AT + timedelta(days=1))                          # the next day counts again
    c.flush()
    db = c.connect()
    day = dict(db.execute("SELECT * FROM daily WHERE day='2026-11-06'").fetchone())
    assert (day["visitors"], day["visits"], day["new_visitors"]) == (3, 7, 1)
    assert db.execute("SELECT visitors FROM daily WHERE day='2026-11-07'").fetchone()[0] == 1
    dims = {(r["dim"], r["value"]): r["n"] for r in db.execute("SELECT * FROM dims WHERE day='2026-11-06'")}
    assert dims[("device", "Phone")] == 2 and dims[("device", "Computer")] == 1
    assert dims[("from", "Google")] == 1 and dims[("from", "Direct")] == 2
    assert tuple(db.execute("SELECT visitors, visits FROM hours WHERE day='2026-11-06' AND hour=6").fetchone()) == (3, 7)


def test_nothing_that_identifies_a_reader_is_stored(tmp_path):
    c = collector(tmp_path)
    visit(c, ip="203.0.113.77", r="https://example.org/private/page?user=asha")
    c.add({"k": "read", "i": "2026-11-06", "s": "9b997e4ce96388f2"}, "203.0.113.77", PHONE, AT)
    c.flush()
    c.add({"k": "visit", "i": "2026-11-08"}, "9.9.9.9", PHONE, AT + timedelta(days=2))   # two days on, the old hashes go
    c.flush()
    raw = b"".join(p.read_bytes() for p in tmp_path.glob("stats.db*"))
    for secret in (b"203.0.113.77", b"iPhone", b"private/page", b"user=asha"):
        assert secret not in raw
    db = c.connect()
    assert db.execute("SELECT COUNT(*) FROM seen WHERE day='2026-11-06'").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM salts WHERE day='2026-11-06'").fetchone()[0] == 0
    assert db.execute("SELECT value FROM dims WHERE dim='from' AND day='2026-11-06'").fetchone()[0] == "example.org"
    assert db.execute("SELECT visitors FROM daily WHERE day='2026-11-06'").fetchone()[0] == 1      # the totals stay


def test_bots_and_made_up_hits_are_not_counted(tmp_path):
    c = collector(tmp_path)
    assert not visit(c, ua="Googlebot/2.1 (+http://www.google.com/bot.html)")
    assert not visit(c, ua="")
    assert not visit(c, ua="curl/8.4.0")
    assert not c.add({"k": "drop table"}, "1.1.1.1", PHONE, AT)
    assert not c.add({"k": "read", "i": "2026-11-06", "s": "<script>"}, "1.1.1.1", PHONE, AT)
    assert not c.add({"k": "read", "i": "", "s": "9b997e4ce96388f2"}, "1.1.1.1", PHONE, AT)
    assert not c.add({"k": "view", "v": "admin"}, "1.1.1.1", PHONE, AT)
    assert not c.add({"k": "time", "i": "2026-11-06", "s": "9b997e4ce96388f2", "d": 99999}, "1.1.1.1", PHONE, AT)
    assert visit(c, l="<b>", z="Robert'); DROP", v="nope")
    c.flush()
    db = c.connect()
    assert db.execute("SELECT SUM(visits) FROM daily").fetchone()[0] == 1
    assert {r[0] for r in db.execute("SELECT value FROM dims WHERE dim='lang'")} == {"en"}
    assert db.execute("SELECT COUNT(*) FROM dims WHERE dim='zone'").fetchone()[0] == 0


def test_stories_count_opens_readers_time_shares_and_clicks_through(tmp_path):
    c = collector(tmp_path)
    s = {"i": "2026-11-06", "s": "9b997e4ce96388f2"}
    for ip in ("1.1.1.1", "1.1.1.1", "2.2.2.2"):
        c.add({"k": "read", **s}, ip, PHONE, AT)
    c.add({"k": "time", **s, "d": 40}, "1.1.1.1", PHONE, AT)
    c.add({"k": "time", **s, "d": 3000}, "2.2.2.2", PHONE, AT)     # a tab left open is capped
    c.add({"k": "share", **s}, "1.1.1.1", PHONE, AT)
    c.add({"k": "source", **s}, "2.2.2.2", PHONE, AT)
    c.add({"k": "listen", "i": "2026-11-06"}, "1.1.1.1", PHONE, AT)
    c.add({"k": "listen", "i": "2026-11-06"}, "1.1.1.1", PHONE, AT)
    c.flush()
    row = dict(c.connect().execute("SELECT * FROM stories").fetchone())
    assert (row["reads"], row["readers"], row["secs"], row["timed"], row["shares"], row["sources"]) == (3, 2, 1840, 2, 1, 1)
    day = dict(c.connect().execute("SELECT * FROM daily").fetchone())
    assert (day["reads"], day["readers"], day["listens"]) == (3, 2, 1)


def test_a_flood_is_dropped_not_held_in_memory(tmp_path, monkeypatch):
    monkeypatch.setattr(analytics, "QUEUE_MAX", 10)
    c = collector(tmp_path)
    assert sum(visit(c, ip=f"10.0.0.{i}") for i in range(25)) == 10
    assert c.dropped == 15
    assert c.flush() == 10


def test_the_page_endpoint_answers_204_and_counts_only_same_site(env, web, public):
    hit = json.dumps({"k": "visit", "i": "2026-11-06", "v": "paper"})
    r = public.call("POST", "/api/hit", hit, {"Content-Type": "text/plain", "User-Agent": PHONE})
    assert r.status == 204 and r.text == ""
    assert public.call("POST", "/api/hit", hit, {"Content-Type": "text/plain", "User-Agent": PHONE, "Origin": "https://evil.example"}).status == 204
    assert public.call("POST", "/api/hit", "not json", {"Content-Type": "text/plain", "User-Agent": PHONE}).status == 204
    assert web.app.stats.flush() == 1
    stats = sqlite3.connect(env.tmp / "data" / "stats.db")
    assert stats.execute("SELECT visits FROM daily").fetchone()[0] == 1


def test_one_address_cannot_flood_the_counts(env, web, public):
    hit = json.dumps({"k": "visit", "i": "2026-11-06"})
    for _ in range(310):
        public.call("POST", "/api/hit", hit, {"Content-Type": "text/plain", "User-Agent": PHONE, "X-Real-IP": "6.6.6.6"})
    assert web.app.stats.flush() == 300


def test_the_dashboard_and_news_pages_are_desk_only(env, web, public):
    for path in ("/admin/dashboard", "/admin/news", "/admin/news.csv"):
        assert public.call("GET", path).status == 404
        r = web.call("GET", path)
        assert r.status == 303 and r.headers["Location"] == "/admin/login"


def test_home_has_the_main_numbers_and_the_rest_moved_to_settings(env, web, monkeypatch):
    monkeypatch.setattr(web.app, "backend_call", lambda *a, **k: (0, {}))
    add(env.news, 9, status="used", title='<img src=x onerror="alert(1)"> Big launch')
    env.news.execute("UPDATE articles SET reject_reason='issue:2026-11-05' WHERE id='a9'")
    web.app.stats.add({"k": "visit", "i": "2026-11-05", "n": True, "r": "https://news.ycombinator.com/"}, "1.1.1.1", PHONE, NOW)
    web.app.stats.add({"k": "read", "i": "2026-11-05", "s": "a9" * 4}, "1.1.1.1", PHONE, NOW)
    web.app.stats.flush()
    cookie = web.login()
    r = web.call("GET", "/admin/dashboard?days=7", cookie=cookie)
    assert r.status == 200
    for words in ("<h1>Home</h1>", "Next paper", "Write and make films", "Visitors today", "First-time browser visits", "Email subscribers", "News collected today", "What readers like", "UTC time", "When readers come", "Where they come from", "Hacker News", "Device", "Reading language",
                  "Time zones", "More numbers", "Mail is not set up"):
        assert words in r.text, words
    for words in ("What the algorithm has learned", " IST", "India time", "Estimated visitors per day", "What they open", "Top stories", "from source to reader", "Seen first", "<h2>Sources", "<h2>Issues", "<h2>Email", "Keep a copy", "<h2>Ads", "<h2>Server"):
        assert words not in r.text, words
    assert "<img src=x" not in r.text
    csp = r.headers["Content-Security-Policy"]
    assert sec.script_hash(dash_pages.TIP_JS) in csp and "unsafe-inline" not in csp.split("script-src")[1].split(";")[0]
    assert web.call("GET", "/admin/dashboard?days=9999", cookie=cookie).status == 200      # an odd range falls back to 30 days

    news = web.call("GET", "/admin/news?show=published&q=launch", cookie=cookie)
    assert news.status == 200 and "Big launch" in news.text and "<img src=x" not in news.text and "In the paper of Thu 5 Nov" in news.text
    assert "Story 1" not in news.text


def test_the_csv_cannot_smuggle_spreadsheet_formulas(env, web):
    add(env.news, 8, title='=HYPERLINK("http://evil.example","click")')
    r = web.call("GET", "/admin/news.csv", cookie=web.login())
    assert r.status == 200 and r.headers["Content-Type"].startswith("text/csv")
    assert "'=HYPERLINK" in r.text and "\n=HYPERLINK" not in r.text
    assert len(r.text.strip().splitlines()) == 1 + env.news.execute("SELECT COUNT(*) FROM articles").fetchone()[0]


def test_ads_numbers_come_from_the_backend_when_it_is_live(env, web, monkeypatch):
    stats = {"advertisers": 4, "bidders": 3, "bids": 12, "buyers": 2, "bought_minor": 4500, "tax_minor": 810, "free_given_minor": 40000, "spent_minor": 2300,
             "spent_free_minor": 1200, "spots_sold": 5, "refunded": 1, "held_minor": 6000, "owed_minor": 1000, "withdrawn_minor": 0,
             "days": [{"day": "2026-11-05", "advertisers": 1, "bids": 3, "bought_minor": 2500}], "issues": [{"issue": "2026-11-05", "spots": 5, "points_minor": 2300, "free_minor": 1200, "views": 900, "plays": 300, "clicks": 41}],
             "open": [{"issue": "2026-11-07", "bidders": 3, "spots": 2, "top_minor": 900}]}
    calls = []

    def backend(method, path, body=None):
        calls.append(path)
        return (200, {"live": True}) if path == "admin/status" else (200, stats)
    monkeypatch.setattr(web.app, "backend_call", backend)
    r = web.call("GET", "/admin/dashboard?days=7", cookie=web.login())
    assert "admin/stats?days=7" in calls
    for words in ("45 points sold", "4 advertisers", "$10 of withdrawals to pay"):
        assert words in r.text, words


def test_the_dashboard_warns_when_an_issue_is_close_and_not_ready(env, web, monkeypatch):
    monkeypatch.setattr(web.app, "backend_call", lambda *a, **k: (0, {}))
    web.app.clock = lambda: datetime(2026, 11, 6, 0, 30, tzinfo=timezone.utc)        # 06:00 IST, an hour before 07:00 IST
    r = web.call("GET", f"/admin/dashboard", cookie=web.login())
    assert "goes online in 1h 0m and is not ready yet." in r.text


def test_the_dashboard_says_what_blocks_the_next_issue_and_what_failed(env, web, monkeypatch):
    monkeypatch.setattr(web.app, "backend_call", lambda *a, **k: (0, {}))
    monkeypatch.setattr(server.daily_release, "root_for", lambda date: env.tmp)
    env.news.execute("INSERT INTO fetch_state (source, last_error) VALUES ('TechCrunch AI', 'timed out')")
    source = env.news.execute("SELECT source FROM articles LIMIT 1").fetchone()[0]
    env.news.execute("INSERT OR REPLACE INTO fetch_state (source, last_error) VALUES (?, 'timed out')", (source,))
    env.desk.execute("INSERT INTO jobs (kind, status, started_at) VALUES ('intake', 'failed', ?)", (dk.stamp(NOW),))
    state = {"status": "blocked_source_review", "detail": "Only 41 <b>reports</b>", "deadline_missed": True}
    (env.tmp / "preparation.json").write_text(json.dumps(state))
    cookie = web.login()
    page = web.call("GET", "/admin/dashboard", cookie=cookie).text
    assert "missed its ready-by time: <b>blocked_source_review</b>. Only 41 &lt;b&gt;reports&lt;/b&gt;" in page
    assert "1 job failed" in page and 'href="/admin/log?job=' in page and "failed on the last fetch: " in page and source in page
    (env.tmp / "preparation.json").write_text(json.dumps({"status": "collecting", "detail": "Going well"}))
    assert "Going well" not in web.call("GET", "/admin/dashboard", cookie=cookie).text


def test_the_news_numbers_add_up(env):
    add(env.news, 20, status="used")
    env.news.execute("UPDATE articles SET reject_reason='issue:2026-11-05' WHERE id='a20'")
    flow = dash.news_flow(env.news, "2026-11-05", 7)
    assert (flow["scraped"], flow["today"], flow["used"], flow["issues"], flow["failing"]) == (7, 7, 1, 1, [])
    assert flow["per_day"][-1] == ("2026-11-05", 7) and len(flow["per_day"]) == 7


def test_charts_pick_round_axes_and_escape_tooltips():
    assert charts.nice_max(0) == (4, 1)
    assert charts.nice_max(93) == (100, 25)
    assert charts.nice_max(1234) == (1500, 500)
    svg = charts.columns([("2026-11-05", [3, 2])], [("A", charts.S1), ("B", charts.S2)], lambda k, v: '<x> & "y"', "t")
    assert 'data-tip="&lt;x&gt; &amp; &quot;y&quot;"' in svg
    assert charts.bars([(f"s{i}", 10 - i) for i in range(10)]).count('class="hb"') == 8      # the rest fold into Other


def test_all_news_opens_short_and_grows_and_the_download_still_has_everything(env, web):      # noqa: F811
    import csv, io
    from pipeline import dashboard as dash
    news = web.app.news()
    have = news.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    for n in range(70 - have):
        at = f"2026-11-0{1 + n % 5}T0{n % 10}:00:{n % 60:02d}Z"
        news.execute("INSERT INTO articles (id,canonical_url,source,category,source_weight,title,summary,published_at,fetched_at,score) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (f"more{n:012x}", f"https://news.test/more/{n}", "Paper", "AI", 3, f"Extra story {n}", "s", at, at, 1.0))
    news.commit()
    stats = web.app.stats.connect()
    first = dash.all_news(news, stats, {})
    assert dash.PAGE == 20 and len(first["items"]) == 20 and first["total"] == 70 and first["more"]
    second = dash.all_news(news, stats, {"page": "2"})
    assert [x["id"] for x in second["items"][:20]] == [x["id"] for x in first["items"]] and len(second["items"]) == 40      # it grows; nothing is lost from the top
    last = dash.all_news(news, stats, {"page": "9"})
    assert len(last["items"]) == 70 and not last["more"]
    assert sum(first["counts"].values()) >= first["counts"][""] == 70 and set(first["counts"]) == set(dash.NEWS_FILTERS)
    cookie = web.login()
    page = web.call("GET", "/admin/news", cookie=cookie).text
    assert page.count('<td class="hl">') == 20 and "Showing 20 of 70" in page and 'class="pager more"' in page and ">Show 20 more</a>" in page and "page=2" in page
    page = web.call("GET", "/admin/news?page=4", cookie=cookie).text
    assert page.count('<td class="hl">') == 70 and "Showing 70 of 70" in page and "Show 20 more" not in page
    rows = list(csv.reader(io.StringIO(web.call("GET", "/admin/news.csv", cookie=cookie).text)))
    assert len(rows) == 71 and len({r[0] for r in rows[1:]}) == 70                                                         # the download: every story once
    assert "idx_articles_fetched" in {r[1] for r in news.execute("PRAGMA index_list(articles)")}


def test_stories_of_a_paper_that_is_online_count_as_published_although_nobody_pressed_publish(env, web):      # noqa: F811
    """The daily release writes nothing into the news store. All news showed "Published 0" and called those stories too old."""
    from pipeline import dashboard as dash
    news, desk = web.app.news(), web.app.desk()
    news.execute("UPDATE articles SET status='new', reject_reason=NULL")
    for n in range(12):
        at = f"2026-11-0{1 + n % 3}T0{n % 10}:00:00Z"
        news.execute("INSERT INTO articles (id,canonical_url,source,category,source_weight,title,summary,published_at,fetched_at,score,status) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (f"pub{n:013x}", f"https://news.test/pub/{n}", "Paper", "AI", 3, f"Paper story {n}", "s", at, at, 1.0, "expired" if n < 4 else "new"))
    news.commit()
    ids = [f"pub{n:013x}" for n in range(12)]
    desk.execute("INSERT OR REPLACE INTO issues (date, state, list, live_at) VALUES ('2026-11-02','live',?, '2026-11-02T19:10:00Z')", (json.dumps(ids[:5]),))      # the desk's record
    desk.execute("INSERT OR REPLACE INTO issues (date, state, list) VALUES ('2099-01-01','finalized',?)", (json.dumps(ids[8:10]),))                            # fixed, not online yet
    desk.commit()
    page = dk.public_dir() / "issues" / "2026-11-03" / "issue.json"                                                                                                # a paper known only from its public file
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(json.dumps({"issue": "2026-11-03", "stories": [{"uid": i, "t": "x"} for i in ids[5:8]]}))
    before = dash.all_news(news, web.app.stats.connect(), {})["counts"]["published"]
    assert before == 0                                                                                                                                             # the fault, as the owner saw it
    cookie = web.login()
    html = web.call("GET", "/admin/news?show=published", cookie=cookie).text
    assert html.count('<td class="hl">') == 8 and "In the paper of Mon 2 Nov" in html and "In the paper of Tue 3 Nov" in html and "too old" not in html.split("<table")[1].lower()
    d = dash.all_news(news, web.app.stats.connect(), {}, picked=dk.picked_for(desk, "2026-11-05"))
    assert d["counts"]["published"] == 8 and d["counts"]["old"] == 0 and d["counts"]["waiting"] == d["counts"][""] - 8
    what = {x["id"]: (x["tag"], x["what"]) for x in d["items"]}
    assert what[ids[0]] == ("Published", "In the paper of Mon 2 Nov")                                 # an expired published story is still published
    assert what[ids[9]] == ("Picked", "For the paper of Thu 1 Jan, not online yet") and what[ids[11]] == ("Waiting", "Fresh, not yet decided")
    flow = dash.news_flow(news, "2026-11-05", 7)
    assert flow["used"] == 8 and flow["issues"] == 2
    assert dk.mark_published(news, desk) == 0                                                                                    # nothing changed: nothing written
    desk.execute("UPDATE issues SET list=? WHERE date='2026-11-02'", (json.dumps(ids[:4]),))                                     # one story taken out of that paper afterwards
    desk.commit()
    dk.mark_published(news, desk)
    assert news.execute("SELECT reject_reason FROM articles WHERE id=?", (ids[4],)).fetchone()[0] is None
    assert dash.all_news(news, web.app.stats.connect(), {})["counts"]["published"] == 7
    rows = web.call("GET", "/admin/news.csv?show=published", cookie=cookie).text
    assert rows.count("Published,In the paper of ") == 7

def test_every_story_says_what_happened_to_it_and_why_instead_of_too_old(env, web):      # noqa: F811
    """All news said "Too old" for nearly everything. The papers' own records hold the real reasons (the owner, 2 January 2027)."""
    from pipeline import dashboard as dash, fates
    news, desk = web.app.news(), web.app.desk()
    news.execute("UPDATE articles SET status='new', reject_reason=NULL")      # the fixture's own stories: all fresh
    there = news.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    def story(uid, status="expired", reason=None, published="2026-11-03T08:00:00Z", fetched="2026-11-03T09:00:00Z"):
        news.execute("INSERT INTO articles (id,canonical_url,source,category,source_weight,title,summary,published_at,fetched_at,score,status,reject_reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                     (uid, f"https://news.test/f/{uid}", "Paper", "AI", 3, f"Story {uid}", "s", published, fetched, 1.0, status, reason))
    for uid in ("spare", "passed", "thin", "undated", "lowscore", "pub"):
        story(uid)
    story("late", published="2026-10-20T08:00:00Z")                        # ten days old when it was collected
    story("early", published="2026-10-01T08:00:00Z", fetched="2026-10-01T09:00:00Z")      # before any record was kept
    story("offsub", reason="rules:not_tech")
    story("dup", reason="duplicate_of:pub")
    story("fresh", status="new", published="2026-11-05T08:00:00Z", fetched="2026-11-05T09:00:00Z")
    news.commit()
    base = dk.out_dir() / "issues" / "2026-11-04"
    base.mkdir(parents=True, exist_ok=True)
    (base / "candidate-check.json").write_text(json.dumps({"issue": "2026-11-04", "ranked_candidates": ["spare", "passed", "thin", "undated", "pub"],
        "dated_candidate_ids": ["spare", "passed", "pub"], "excluded": {"thin": "thin_source", "undated": "no_original_timestamp"}}))
    (base / "spares.json").write_text(json.dumps({"issue": "2026-11-04", "spares": [{"id": "spare", "title": "x"}]}))
    desk.execute("INSERT OR REPLACE INTO issues (date, state, list, live_at) VALUES ('2026-11-04','live',?, '2026-11-04T19:10:00Z')", (json.dumps(["pub"]),))
    desk.commit()
    cookie = web.login()
    html = web.call("GET", "/admin/news", cookie=cookie).text                 # opening the page reads the records
    d = dash.all_news(news, web.app.stats.connect(), {})
    what = {x["id"]: (x["tag"], x["what"]) for x in dash.all_news(news, web.app.stats.connect(), {"page": "9"})["items"] if x["source"] == "Paper"}
    assert what == {
        "pub": ("Published", "In the paper of Wed 4 Nov"),
        "spare": ("Accepted", "Prepared as a spare for the paper of Wed 4 Nov, not needed"),
        "passed": ("Accepted", "Passed the source check for the paper of Wed 4 Nov, other stories scored higher"),
        "thin": ("Rejected", "Source check for the paper of Wed 4 Nov: too little text on its original page"),
        "undated": ("Rejected", "Source check for the paper of Wed 4 Nov: no date on its original page"),
        "lowscore": ("Rejected", "Scored too low: not among the best stories checked for a paper"),
        "late": ("Rejected", "Already older than two days when it was collected"),
        "early": ("Not picked", "No reason was kept at that time"),
        "offsub": ("Rejected", "Off the subject: not tech"),
        "dup": ("Rejected", "Duplicate: we already had this story"),
        "fresh": ("Waiting", "Fresh, not yet decided"),
    }
    c = d["counts"]
    assert {k: v for k, v in c.items() if k} == {"published": 1, "waiting": 1 + there, "accepted": 2, "check": 2, "low": 1, "off": 1, "duplicate": 1, "ignored": 0, "old": 1, "unrecorded": 1}
    assert sum(v for k, v in c.items() if k) == c[""] == 11 + there                                     # every story is in exactly one group
    assert "Too old</span>" not in html and "too little text on its original page" in html and ">Rejected: source check<i>2</i>" in html
    assert fates.mark(news) == 0                                                                  # nothing changed: nothing read again
    assert html.count('class="pill bad">Rejected<') == 6 and 'class="pill ok">Published<' in html
    only = web.call("GET", "/admin/news?show=check", cookie=cookie).text
    assert only.count('<td class="hl">') == 2
