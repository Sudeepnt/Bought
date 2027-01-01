"""What readers do with each story: counting it fairly, keeping the old database, and the facts built from it."""
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from pipeline import analytics, discussion, interest_data, interest_page, paper_map, reader_activity, server
from pipeline import desk as dk
from pipeline.tests.test_dashboard import MAC, PHONE, collector
from pipeline.tests.test_desk import env, public, web          # noqa: F401  (fixtures)

NOW = datetime(2027, 1, 10, 8, 0, tzinfo=timezone.utc)
DAY, OLD = "2027-01-10", "2027-01-05"
A, B, C = "aaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbb", "cccccccccccccccc"


def front(c, *cards, ip="1.1.1.1", ua=PHONE, issue=DAY, deepest=None, at=NOW):
    rows = [list(card) for card in cards]
    return c.add({"k": "front", "i": issue, "p": max(r[1] for r in rows) if deepest is None else deepest, "c": rows}, ip, ua, at)


def act(c, kind, story=A, ip="1.1.1.1", ua=PHONE, issue=DAY, at=NOW, **more):
    return c.add({"k": kind, "i": issue, "s": story, **more}, ip, ua, at)


def one(c, story=A):
    c.flush()
    return dict(c.connect().execute("SELECT * FROM front WHERE story=?", (story,)).fetchone())


@pytest.fixture
def paper(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("BOUGHT_PUBLIC", str(tmp_path / "public"))
    stories = [{"id": 0, "uid": A, "cat": "AI", "sz": "lead", "t": "The lead", "src": ["Example", "https://example.org/a"]},
               {"id": 1, "uid": B, "cat": "Business", "sz": "m", "t": "Second", "src": ["Other", ""]},
               {"id": 2, "uid": C, "cat": "Launches", "sz": "s", "t": "Told in a film", "src": ["Example", ""]}]
    for date in (OLD, DAY):
        (tmp_path / "public/issues" / date).mkdir(parents=True)
        (tmp_path / "public/issues" / date / "issue.json").write_text(json.dumps(
            {"stories": stories, "videos": [{"chapters": [{"id": C, "start": 3}, {"id": A, "start": 1}]}], "rx": {"1": [0, 0, 0, 0]}, "polls": {"pulse": {"o": ["x", "y"]}}}))
    (tmp_path / "public/issues/index.json").write_text(json.dumps({"dates": [DAY, OLD, "2026-06-01"], "latest": DAY}))
    return collector(tmp_path / "data")


def facts(**kw):
    return {(f["issue"], f["story"]): f for f in interest_data.story_facts(now=NOW, **kw)}


def test_one_reader_counts_once_a_day_however_often_the_page_reports(tmp_path):
    c = collector(tmp_path)
    for _ in range(50):
        front(c, (A, 0, 0, 2, 100))
        for kind in ("read", "comments", "share", "source"):
            act(c, kind)
        act(c, "time", d=1800)
    row = one(c)
    assert (row["seen"], row["skipped"], row["seen_open"], row["comments_opened"], row["sharers"], row["source_readers"], row["timed"]) == (1, 0, 1, 1, 1, 1, 1)
    assert row["dwell"] == analytics.DWELL_CAP and row["read_secs"] == analytics.READ_CAP
    front(c, (A, 0, 0, 2, 5), ip="2.2.2.2")
    front(c, (A, 0, 0, 2, 5), at=NOW + timedelta(days=1))              # tomorrow the same reader counts again, as everywhere here
    c.flush()
    assert c.connect().execute("SELECT SUM(seen) FROM front").fetchone()[0] == 3


def test_an_open_reported_before_the_card_still_counts_as_seen_and_opened(tmp_path):
    c = collector(tmp_path)
    act(c, "read")                                                      # sent at once; the cards follow in the next batch
    front(c, (A, 0, 0, 2, 3), (B, 1, 0, 2, 3))
    assert (one(c)["seen"], one(c)["seen_open"], one(c, B)["seen_open"]) == (1, 1, 0)


def test_a_story_passed_over_and_then_read_is_not_a_skip(tmp_path):
    c = collector(tmp_path)
    front(c, (A, 0, 0, 1, 0.4), (B, 1, 0, 1, 0.3))
    assert one(c)["skipped"] == 1
    front(c, (A, 0, 0, 2, 3))
    act(c, "read", B)
    assert (one(c)["seen"], one(c)["skipped"]) == (1, 0)
    assert (one(c, B)["seen"], one(c, B)["skipped"], one(c, B)["seen_open"]) == (0, 0, 0)
    front(c, (A, 0, 0, 1, 0))                                           # passing it again later doesn't undo that
    assert (one(c)["seen"], one(c)["skipped"]) == (1, 0)


def test_a_script_at_one_address_cannot_become_a_crowd(tmp_path):
    c = collector(tmp_path)
    for i in range(300):
        front(c, (A, 0, 0, 2, 9), ua=f"{MAC} v{i}")
        front(c, (B, 1, 0, 2, 9), ip=f"2001:db8:1:2::{i:x}")            # one IPv6 line, a new address each time
    assert one(c)["seen"] == one(c, B)["seen"] == analytics.BROWSERS_CAP
    for i in range(500):                                                # made-up stories can't fill the disk either
        front(c, (f"{i:016x}", 3, 0, 2, 1), ip="9.9.9.9")
    c.flush()
    assert c.connect().execute("SELECT MAX(n) FROM (SELECT COUNT(*) n FROM front_visitor GROUP BY visitor)").fetchone()[0] == analytics.STORIES_CAP


def test_only_the_exact_shape_is_accepted():
    good = {"k": "front", "i": DAY, "p": 3, "c": [[A, 0, 0, 2, 1.5]]}
    assert analytics.clean(good)["c"] == [(A, 0, 0, 2, 1.5)]
    assert analytics.clean({**good, "c": [[A, 0, 0, 2, 3000]]})["c"][0][4] == analytics.DWELL_CAP
    for cards in (None, [], {}, "x", [A], [[A, 0, 0, 2]], [[A, 0, 0, 2, 1, 1]], [["<b>", 0, 0, 2, 1]], [[7, 0, 0, 2, 1]], [[A, -1, 0, 2, 1]], [[A, 250, 0, 2, 1]],
                  [[A, 0, 8, 2, 1]], [[A, 0, 0, 3, 1]], [[A, 0, 0, True, 1]], [[A, 0.5, 0, 2, 1]], [[A, 0, 0, 2, -1]], [[A, 0, 0, 2, "9"]], [[A, 0, 0, 2, float("nan")]],
                  [[A, 0, 0, 2, 1]] * (analytics.FRONT_CARDS + 1)):
        assert analytics.clean({**good, "c": cards}) is None, cards
    for bad in ({"i": ""}, {"i": "today"}, {"p": -1}, {"p": None}, {"p": "3"}, {"p": 9999}):
        assert analytics.clean({**good, **bad}) is None, bad
    assert analytics.clean({"k": "comments", "i": DAY}) is None
    assert analytics.clean({"k": "comments", "i": DAY, "s": A})["s"] == A


def test_bots_are_dropped_and_the_visitor_rows_go(tmp_path):
    c = collector(tmp_path)
    assert not front(c, (A, 0, 0, 2, 1), ua="Googlebot/2.1")
    front(c, (A, 0, 0, 2, 1), ip="203.0.113.77")
    c.flush()
    front(c, (A, 0, 0, 2, 1), at=NOW + timedelta(days=2))
    c.flush()
    db = c.connect()
    for table in analytics.DAILY_ONLY:
        assert db.execute(f"SELECT COUNT(*) FROM {table} WHERE day=?", (DAY,)).fetchone()[0] == 0, table
    assert db.execute("SELECT seen FROM front WHERE day=?", (DAY,)).fetchone()[0] == 1                    # the totals stay
    assert b"203.0.113.77" not in b"".join(p.read_bytes() for p in tmp_path.glob("stats.db*"))


def test_an_existing_database_keeps_its_numbers(tmp_path):
    old = sqlite3.connect(tmp_path / "stats.db")
    old.executescript(analytics.SCHEMA.split("CREATE TABLE IF NOT EXISTS front ")[0])
    old.execute("INSERT INTO stories (issue, story, day, reads, readers, secs, timed, shares, sources) VALUES (?,?,?,9,7,300,6,2,1)", (OLD, A, OLD))
    old.execute("INSERT INTO daily (day, visitors, visits) VALUES (?,20,30)", (OLD,))
    old.commit()
    old.close()
    c = collector(tmp_path)
    front(c, (A, 0, 0, 2, 1))
    act(c, "read")
    c.flush()
    db = c.connect()
    assert tuple(db.execute("SELECT reads, readers, secs FROM stories WHERE issue=?", (OLD,)).fetchone()) == (9, 7, 300)
    assert db.execute("SELECT visitors FROM daily WHERE day=?", (OLD,)).fetchone()[0] == 20
    assert db.execute("SELECT seen_open FROM front").fetchone()[0] == 1


def test_facts_say_what_is_known_and_none_for_the_rest(paper):
    act(paper, "read", issue=OLD, at=NOW - timedelta(days=5))
    act(paper, "time", issue=OLD, d=40, at=NOW - timedelta(days=5))
    for ip in ("1.1.1.1", "2.2.2.2"):
        front(paper, (A, 0, 0, 2, 6), (B, 1, 3, 1, 0.4), ip=ip)
    act(paper, "read")
    act(paper, "time", d=30)
    act(paper, "read", C)
    paper.flush()
    with discussion.connect(dk.data_dir() / "discussion.db") as talk:
        for i, gone in enumerate((0, 0, 1)):
            talk.execute("INSERT INTO comments (id, issue, thread, owner, request_id, name, body, created, deleted) VALUES (?,?,?,?,?,?,?,?,?)", (str(i), DAY, A, "o", str(i), "n", "b", 1, gone))
    with reader_activity.connect(dk.data_dir() / "reader_activity.db") as taps:
        taps.execute("INSERT INTO engagement VALUES (?,?,?,?,?)", (DAY, "reaction", B, "r1", 2))
    f = facts()
    assert list(f) == [(DAY, A), (DAY, B), (DAY, C), (OLD, A), (OLD, B), (OLD, C)]
    a, b, film, old = f[DAY, A], f[DAY, B], f[DAY, C], f[OLD, A]
    assert (a["position"], a["section"], a["category"], a["source"], a["title"]) == (1, "Front page", "AI", "Example", "The lead")
    assert (a["tracked"], a["seen"], a["skipped"], a["seen_open"], a["dwell_secs"], a["opens"], a["open_readers"], a["read_secs"], a["timed"]) == (True, 2, 0, 1, 12, 1, 1, 30, 1)
    assert (a["comments"], b["comments"], a["likes"], b["likes"]) == (2, 0, None, 1)          # the lead had nothing to tap
    assert (b["position"], b["section"], b["seen"], b["skipped"], b["opens"]) == (2, "Business", 0, 2, 0)
    assert (film["has_card"], film["seen"], film["skipped"], film["position"], film["opens"]) == (False, None, None, None, 1)
    assert (old["tracked"], old["seen"], old["skipped"], old["dwell_secs"], old["comments_opened"], old["position"]) == (False,) + (None,) * 5
    assert (old["opens"], old["read_secs"], old["timed"]) == (1, 40, 1)
    assert interest_data.depth(now=NOW) == [(1, 2), (2, 2)]


def test_a_late_reader_of_an_old_issue_does_not_make_it_tracked(paper):
    act(paper, "read", issue=OLD, at=NOW - timedelta(days=5))
    paper.flush()
    front(paper, (A, 0, 0, 2, 6), issue=OLD)
    front(paper, (A, 0, 0, 2, 6))
    paper.flush()
    assert (facts()[OLD, A]["tracked"], facts()[OLD, A]["seen"], facts()[DAY, A]["tracked"]) == (False, None, True)


def test_nothing_counted_yet_is_unknown_not_zero(paper):
    f = facts()[DAY, A]
    assert {k: f[k] for k in ("seen", "opens", "read_secs", "shares", "comments", "likes")} == dict.fromkeys(("seen", "opens", "read_secs", "shares", "comments", "likes"))
    assert interest_data.depth(now=NOW) == [] and not (dk.data_dir() / "stats.db").exists()


def test_facts_cover_only_the_days_asked_for(paper):
    assert {k[0] for k in facts(days=3)} == {DAY}
    assert {k[0] for k in facts(days=6)} == {DAY, OLD}


def test_the_film_rule_matches_the_page():
    rule = re.search(r'videoCovered\.has\(s\.uid\)', js := (dk.ROOT / "public/js/issue.js").read_text())
    assert rule and f'date<"{interest_data.FILM_ONLY_FROM}"' in js and '!["lead","top"].includes(s.sz)' in js


def fact(category="AI", seen=100, **more):
    return {"issue": DAY, "story": A, "title": "T", "category": category, "source": "", "position": 1, "section": "Front page", "tracked": True, "has_card": True, "seen": seen, "skipped": 0,
            "dwell_secs": (seen or 0) * 4.0, "seen_open": 10, "comments_opened": 2, "opens": 12, "open_readers": 10, "read_secs": 300.0, "timed": 10, "shares": 1, "source_clicks": 0, "copied": 2, "likes": None, "comments": 0, **more}


def test_the_grid_shows_rates_per_reader_who_saw_the_story():
    r = interest_page.rates([fact(skipped=100), fact(has_card=False, seen=None, skipped=None, dwell_secs=None, seen_open=None, shares=50), fact(tracked=False, seen=None, opens=900)])
    assert (r["stories"], r["seen"], r["stopped"], r["looked"], r["opened"], r["read"], r["liked"], r["shared"], r["copied"]) == (1, 100, .5, 4, .1, 30, None, .01, .02)
    assert interest_page.rates([fact(likes=5), fact()])["liked"] == .05                  # only among stories that offered it
    assert interest_page.rates([fact(shares=400)])["shared"] == 1


def test_few_readers_are_shown_grey_and_never_set_the_scale():
    page = "".join(interest_page.section([fact(), fact("Business", seen=3, seen_open=3)], [(1, 103)]))
    business = page.split("<td>Business")[1].split("</tr>")[0]
    assert "background" not in business and "only 3 readers so far" in business
    assert "100%" in business and interest_page.RAMP[-1] in page.split("<td>AI")[1].split("</tr>")[0]


def test_an_empty_page_says_so_and_titles_are_escaped():
    page = "".join(interest_page.section([], []))
    assert "No numbers yet" in page and "No opens yet." in page and "No shares yet." in page
    page = "".join(interest_page.section([fact(tracked=False, seen=None, title='<img src=x onerror="alert(1)">', category="<b>x")], []))
    assert "<img" not in page and "<b>x" not in page and "&lt;img" in page


def test_reader_interest_is_part_of_home(web, public):              # noqa: F811
    assert public.call("GET", "/admin/interest").status == 404
    r = web.call("GET", "/admin/interest", cookie=web.login())
    assert r.status == 303 and r.headers["Location"] == "/admin/dashboard#interest"
    page = web.call("GET", "/admin/dashboard?days=7", cookie=web.login()).text
    assert page.count('id="interest"') == 1 and 'id="engine"' not in page and 'class="on">7 days' in page


def test_the_page_script_can_report_cards_through_the_public_address(env, web, public):      # noqa: F811
    cards = [[f"{i:016x}", 249, 7, 2, 1799.9] for i in range(analytics.FRONT_CARDS)]
    body = json.dumps({"k": "front", "i": DAY, "p": 249, "c": cards})
    assert public.call("POST", "/api/hit", body, {"Content-Type": "text/plain", "User-Agent": PHONE}).status == 204
    names = ["lead", "brief", "tops", "films", "pulse", "numbers", "talk", "index", "thread", "join", *(f"p{n}" for n in range(8)), *(f"p{n}.{k}" for n in range(1, 7) for k in (1, 2, 3, "more", "brief"))]
    body = json.dumps({"k": "boxes", "i": DAY, "b": [[n, 1, 1, 1, 3599.9, list(range(76, 96)) if at < 5 else []] for at, n in enumerate(names)]}, separators=(",", ":"))
    assert public.call("POST", "/api/hit", body, {"Content-Type": "text/plain", "User-Agent": PHONE}).status == 204
    assert web.app.stats.flush() == 2                                               # the fullest messages fit the size limit


def test_the_page_loads_the_script_it_was_stamped_with():
    import hashlib
    js = (dk.ROOT / "public/js/stats.js").read_bytes()
    assert f"js/stats.js?v={hashlib.sha256(js).hexdigest()[:12]}" in (dk.ROOT / "public/index.html").read_text()


# ------------------------------------------------------------------ the map of the paper

def boxes(c, *rows, ip="1.1.1.1", issue=DAY, at=NOW):
    return c.add({"k": "boxes", "i": issue, "b": [list(r) for r in rows]}, ip, PHONE, at)


def test_a_part_of_the_paper_counts_each_reader_once_and_only_known_names(paper):
    for _ in range(20):
        boxes(paper, ("films", 1, 1, 0, 100, [5, 95]), ("p1", 1, 0, 1, 2, []))
    boxes(paper, ("films", 0, 0, 0, .5, [5]), ip="2.2.2.2")
    good = ["films", 1, 0, 0, 1, []]
    for bad in ([], [good[:3]], [["<b>", *good[1:]]], [["p8", *good[1:]]], [["films", 2, 0, 0, 1, []]], [["films", 1, 0, 2, 1, []]], [["films", 1, 0, 0, -1, []]], [["films", 1, 0, 0, "3", []]],
                [["films", 1, 1, 0, 1, [96]]], [["films", 1, 1, 0, 1, ["5"]]], [["films", 1, 1, 0, 1, 5]], [["films", 1, 1, 0, 1, [0] * (analytics.SPOTS_SENT + 1)]], [good] * (analytics.BOXES + 1)):
        assert not boxes(paper, *bad), bad
    front(paper, (A, 0, 0, 2, 3))
    front(paper, (A, 0, 0, 2, 3), ip="2.2.2.2")
    paper.flush()
    d = interest_data.paper(now=NOW)
    assert d["parts"]["films"] == {"readers": 2, "seen": 1, "secs": analytics.BOX_CAP + .5, "tapped": 1, "copied": 0, "spots": {5: 2, 95: 1}}      # one square, one reader, once
    assert d["parts"]["join"] == {"readers": 2, "seen": 0, "secs": 0.0, "tapped": 0, "copied": 0, "spots": {}} and d["parts"]["p1"]["copied"] == 1 and "tops" not in d["parts"]      # nobody got there; not in that paper
    assert facts()[DAY, A]["seen"] == 2 and len(facts()) == 6                                                          # the story numbers stay apart


def test_the_first_reader_already_shows_and_few_are_called_few(paper):
    boxes(paper, ("lead", 1, 1, 0, 4, [30]))
    front(paper, (A, 0, 0, 2, 4))
    paper.flush()
    page = paper_map.card(interest_data.paper(now=NOW))
    assert "Readers like Lead story most." in page and "[[30, 1.0]]" in page and 'type="radio"' not in page and "Only 1 reader so far, so this can still change a lot." in page


def test_copying_counts_once_per_reader_and_never_carries_the_text(paper):
    front(paper, (A, 0, 0, 2, 3))
    for _ in range(3):
        assert paper.add({"k": "copy", "i": DAY, "s": A, "t": "the words"}, "1.1.1.1", PHONE, NOW)
    assert "the words" not in str(paper.queue)
    paper.flush()
    assert facts()[DAY, A]["copied"] == 1


def test_one_visitor_can_only_touch_so_many_squares(paper):
    for name in ("lead", "brief", "films", "numbers", "p1.1"):
        for at in range(0, 96, 16):
            boxes(paper, (name, 1, 1, 0, 1, list(range(at, at + 16))))
    paper.flush()
    assert sum(sum(p["spots"].values()) for p in interest_data.paper(now=NOW)["parts"].values()) == analytics.SPOTS_CAP


def test_the_drawing_follows_the_real_paper():
    story = lambda n, cat, sz: {"uid": f"{n:06}", "cat": cat, "sz": sz}
    stories = [story(0, "AI", "lead"), story(1, "AI", "xl"), story(2, "AI", "m"), *(story(n, "Technology", "m") for n in range(3, 8)), story(8, "Technology", "b"), story(9, "Business", "xl")]
    lay = interest_data.layout({"stories": stories, "brief": [1], "nums": [1], "polls": {}, "videos": [{"chapters": [{"id": "000009"}]}]}, "2026-12-30")
    assert lay["front"] == ["lead", "brief", "numbers", "index"] and lay["films"] == 1 and lay["films_on"] == 2          # the films follow the fifth story
    assert lay["pages"][:3] == [(1, "AI", 2, 0), (2, "Technology", 5, 1), (3, "Business", 0, 0)]
    assert {"p2.3", "p2.more", "p2.brief", "films", "join"} <= set(interest_data.parts_of(lay)) and "p1.3" not in interest_data.parts_of(lay)
    parts = {k: {"readers": 100, "seen": 80, "secs": 160.0, "tapped": n, "copied": 0, "spots": {14: n}} for n, k in enumerate(interest_data.parts_of(lay))}
    parts["p2"].update(tapped=60)
    parts["p1.1"]["readers"] = 0
    page = paper_map.card({"issue": "2026-12-30", "layout": lay, "issues": 3, "parts": parts})
    assert "Readers like Technology most." in page and "60% of readers tapped" in page and "All its stories are in the films." in page
    assert "AI, story 1: nothing measured yet" in page and "so far, so this can" not in page and page.index("More stories (2)") < page.index("The films (1)") < page.index("Page 4 · Business")
    assert "tm-sp" not in page and "Bid" not in page                                                                    # no ad spots
    warm = lambda name: page.split(f"<span>{name}</span>")[0].rsplit("<div", 1)[1]
    assert "data-heat" in warm("The films (1)") and "data-heat" not in warm("Page 3 · Technology")                       # heat lies on the parts, not on a page's heading
    assert "data-heat" not in page.split('data-tip="AI, story 1:')[0].rsplit("<div", 1)[1]                               # nobody there, no heat


def test_the_map_is_on_home_before_anyone_has_read_anything(web, public):              # noqa: F811
    folder = dk.public_dir() / "issues" / web.app.clock().date().isoformat()
    folder.mkdir(parents=True)
    (folder / "issue.json").write_text(json.dumps({"stories": [{"id": 0, "uid": A, "cat": "AI", "sz": "lead", "t": "x"}]}))
    (folder.parent / "index.json").write_text(json.dumps({"dates": [folder.name]}))
    page = web.call("GET", "/admin/dashboard", cookie=web.login()).text
    assert page.count('id="map"') == 1 and "No numbers yet. They fill in as soon as someone reads" in page
    policy = web.call("GET", "/admin/dashboard", cookie=web.login()).headers["Content-Security-Policy"]
    assert "data-heat=" not in page and paper_map.JS in page and server.sec.script_hash(paper_map.JS) in policy         # the browser may run what draws the heat


def test_on_a_phone_every_number_keeps_its_name():
    from pipeline import admin_pages, interest_page as ip
    html = admin_pages.shell("Home", "dash", "x")
    assert html.index("@media (max-width:640px)", html.index("</main>")) > 0, "after every page's own styles, and for phones only"
    row = {"stories": 3, "seen": 40, **{key: .5 for key, *_ in ip.COLUMNS}}
    grid = ip.heat([("AI", row), ("Business", {**row, "seen": 2, "opened": None})])
    assert all(grid.count(f'data-l="{label}"') == 2 for _, label, *_ in ip.COLUMNS), "the column titles are hidden there"


def test_one_map_shows_colour_without_any_taps_and_stays_drawn_when_empty(paper):
    page = paper_map.card(interest_data.paper(now=NOW))
    assert 'class="tm"' in page and 'data-heat="' not in page and "No readers have been counted in these days yet" in page       # the paper is drawn, only not coloured
    boxes(paper, ("lead", 1, 0, 0, 9, []), ("brief", 1, 0, 0, 3, []))          # looked at, never touched
    front(paper, (A, 0, 0, 2, 4))
    paper.flush()
    d = interest_data.paper(now=NOW)
    warmth = paper_map.heat(d["parts"], ["lead", "brief", "numbers"])
    assert warmth["lead"] == 1.0 and 0 < warmth["brief"] < 1 and "numbers" not in warmth
    page = paper_map.card(d)
    assert sum(v > 0 for v in paper_map.heat(d["parts"], d["parts"]).values()) == 2 and "&quot;v&quot;: 1.0" in page        # parts nobody got to stay cold
    assert "Readers like Lead story most." in page and "9.0s on screen" in page and "tapped" not in page.split("pm-list")[-1]
    assert "Taps</label>" not in page and 'id="pm-' not in page


def test_the_newest_issue_counts_even_when_its_date_is_a_day_ahead_of_utc(paper):
    from datetime import timedelta
    dates = interest_data.issue_dates(7, NOW)
    ahead = (NOW + timedelta(days=1)).strftime("%Y-%m-%d")
    index = interest_data.Path(interest_data.dk.public_dir()) / "issues" / "index.json"
    known = interest_data.json.loads(index.read_text())
    index.write_text(interest_data.json.dumps({**known, "dates": [*known["dates"], ahead]}))
    assert interest_data.issue_dates(7, NOW) == [ahead, *dates]


def test_the_invitation_to_subscribe_is_remembered_in_the_browser_only():
    """Its behaviour in a browser is web/tests/subscribe-invite.mjs; this holds the parts that must not drift."""
    import hashlib
    root = dk.ROOT / "public"
    js, css, page = (root / "js/main.js").read_text(), (root / "styles.css").read_text(), (root / "index.html").read_text()
    invite = js[js.index("const Invite=("):js.index("Invite.init();")]
    assert '"bought.subscribed"' in invite and '"bought.invite"' in invite and "REST=7*864e5" in invite and "WAIT=3000" in invite
    assert "document.cookie" not in invite and "api/hit" not in invite and invite.count("fetch(") == 1 and 'fetch("api/subscribe"' in invite      # only the subscribe call leaves the browser
    assert 'role","dialog"' in invite and 'aria-label="Close"' in invite and 'e.key==="Escape"' in invite and "e.target===el" in invite        # cross, Esc, a click beside it
    assert "review_only" in invite and 'VIEW!=="paper"' in invite and "READER_ID!==null" in invite                                           # never over a preview, a view or a story
    assert "if(d.ok)Invite.done()" in js                                                                                                       # the box at the end of the paper counts too
    assert ".invite{position:fixed" in css and "@media (max-width:560px){.invite{place-items:end center" in css
    for name in ("js/main.js", "styles.css"):
        assert f"{name}?v={hashlib.sha256((root / name).read_bytes()).hexdigest()[:12]}" in page, name
    assert "your browser remembers" in (root / "privacy.html").read_text()
