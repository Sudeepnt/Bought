"""What the co-founder asked for on 1 January 2027: the fact-check, visits from the newsletter, Reports, Algorithm and SOPs in Admin."""
import csv
import hashlib
import io
import json
import re
from datetime import timedelta
from pathlib import Path

import pytest

from pipeline import analytics, daily_prepare as prep, desk as dk, mailer, reports, verify
from pipeline.config import Config
from pipeline.engine import tuning as T
from test_daily_prepare import DAY, NOW, newsroom  # noqa: F401  (pytest fixture)
from test_desk import D, add, app_for, env, public, web  # noqa: F401  (pytest fixtures)

ROOT = Path(__file__).resolve().parents[2]
FEED = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Checks</title>
<item><title>Fact Check: Company 7 did NOT announce a product</title><link>https://checks.test/company-7</link><pubDate>Fri, 18 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Fact Check: Old photo does not show a flood in Paris</title><link>https://checks.test/flood</link><pubDate>Thu, 17 Dec 2026 10:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_the_fact_checkers_on_the_list_are_real_feeds_and_the_forbidden_ones_stay_off():
    feeds = verify.feeds()
    on = [f["name"] for f in feeds if f["enabled"]]
    assert on == ["Full Fact", "FactCheck.org", "Lead Stories", "Alt News"] and all(f["url"].startswith("https://") for f in feeds)
    off = {f["name"]: f["note"] for f in feeds if not f["enabled"]}
    assert set(off) == {"Snopes", "Check Your Fact", "Science Feedback"} and all(note.startswith("OFF: the terms") for note in off.values())


def test_a_story_a_fact_checker_wrote_about_is_marked_and_only_held_once_the_check_is_on(newsroom):      # noqa: F811
    news, desk, calls, root = newsroom
    pool = lambda **kw: [s["id"] for s in prep.ranked_pool(news, desk, DAY, NOW, **kw)]
    before = pool()
    assert "a07" in before and dk.get_settings(desk)["verify_mode"] == "watch"
    asked = []
    out = verify.run(news, desk, Config(), DAY, NOW, list(prep.ranked_pool(news, desk, DAY, NOW, hold=False)), fetch=lambda feed: asked.append(feed["name"]) or FEED)
    assert asked == ["Full Fact", "FactCheck.org", "Lead Stories", "Alt News"] and out["checked"] == len(before) and out["mode"] == "watch"
    assert [d["id"] for d in out["disputed"]] == ["a07"] and out["disputed"][0]["matches"][0]["url"] == "https://checks.test/company-7"      # company 8 is not company 7
    assert verify.record(DAY)["disputed"][0]["id"] == "a07" and verify.held(desk, DAY) == set() and pool() == before                          # watching: written down, nothing held
    # read again within six hours: the fact-checkers are not asked twice
    verify.run(news, desk, Config(), DAY, NOW + timedelta(hours=1), list(prep.ranked_pool(news, desk, DAY, NOW, hold=False)), fetch=lambda feed: asked.append("again") or FEED)
    assert "again" not in asked
    dk.save_settings(desk, {"verify_mode": "on"})
    assert verify.held(desk, DAY) == {"a07"} and "a07" not in pool() and len(pool()) == len(before) - 1
    # a second pass must not let it back in: the check looks at every story, also the held ones
    again = verify.run(news, desk, Config(), DAY, NOW + timedelta(hours=2), list(prep.ranked_pool(news, desk, DAY, NOW, hold=False)), fetch=lambda feed: FEED)
    assert [d["id"] for d in again["disputed"]] == ["a07"] and "a07" not in pool()
    with pytest.raises(ValueError):
        dk.save_settings(desk, {"verify_mode": "maybe"})


def test_a_fact_checker_that_does_not_answer_never_stops_the_check(newsroom):      # noqa: F811
    news, desk, calls, root = newsroom
    def fetch(feed):
        if feed["name"] == "Full Fact":
            raise OSError("no answer")
        return FEED
    got = verify.collect(news, Config(), NOW, fetch=fetch)
    assert got["Full Fact"].startswith("OSError") and got["Lead Stories"] == 2
    assert news.execute("SELECT COUNT(*) FROM factchecks").fetchone()[0] == 2 and verify.last_read(news) == dk.stamp(NOW)
    old = verify.disputes(news, [{"id": "x", "title": "Company 7 announces a product"}], NOW + timedelta(days=40))
    assert old == {}                                                                 # a verdict older than 30 days is not held against a fresh story


def test_a_visit_from_the_newsletter_is_counted_as_one_and_the_mark_is_not_kept():
    assert analytics.referrer("newsletter", "bought.media") == "Newsletter" and analytics.referrer("", "bought.media") == "Direct"
    js = (ROOT / "public/js/stats.js").read_text()
    assert 'searchParams.get("from")==="mail"' in js and 'searchParams.delete("from")' in js and 'r:mail?"newsletter":document.referrer' in js
    stamp = re.search(r"js/stats\.js\?v=([0-9a-f]{12})", (ROOT / "public/index.html").read_text()).group(1)
    assert stamp == hashlib.sha256((ROOT / "public/js/stats.js").read_bytes()).hexdigest()[:12]
    source = Path(mailer.__file__).read_text()
    assert source.count("/?from=mail#") == 2 and "from the newsletter" in (ROOT / "public/privacy.html").read_text()


def test_reports_show_the_goal_numbers_and_the_download_matches(env, web):      # noqa: F811
    cookie = web.login()
    now = web.app.clock()
    today = now.strftime("%Y-%m-%d")
    phone = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"
    web.app.stats.add({"k": "visit", "i": today, "n": True, "r": "newsletter"}, "1.1.1.1", phone, now)
    web.app.stats.add({"k": "visit", "i": today, "n": True, "r": "https://news.ycombinator.com/"}, "2.2.2.2", phone, now)
    web.app.stats.add({"k": "visit", "i": today, "n": True, "r": ""}, "3.3.3.3", phone, now)
    web.app.stats.flush()
    desk = web.app.desk()
    desk.execute("INSERT INTO subscribers (email,status,token,created_at,confirmed_at) VALUES ('a@x.test','confirmed','t1',?,?)", (dk.stamp(now), dk.stamp(now)))
    desk.execute("INSERT INTO email_log VALUES (?,?,?,?,?)", (today, "a@x.test", "sent", None, dk.stamp(now)))
    desk.commit()
    d = reports.gather(desk, web.app.news(), web.app.stats.connect(), now, 7)
    assert d["cur"]["visitors"] == 3 and d["cur"]["mail"] == 1 and d["mail_share"] == 33.3 and ("Newsletter", 1) in d["came"]
    assert d["subs"]["now"] >= 1 and d["subs"]["joined"] >= 1 and d["mail"]["sent"] == 1 and d["mail"]["rate"] == 100.0
    page = web.call("GET", "/admin/reports?days=7", cookie=cookie).text
    for text in ("Came from the newsletter", "Subscribed", "Where visits came from", "From collected to published", "What readers do, by category", "Not measured", "Money,"):
        assert text in page
    assert 'href="/admin/reports" class="on"' in page and "<script>" in page              # the tab is lit; only the page's known scripts
    rows = list(csv.reader(io.StringIO(web.call("GET", "/admin/reports.csv?days=7", cookie=cookie).text)))
    assert rows[1] == ["section", "what", "number"] and ["Goal", "Visits from the newsletter", "1"] in rows and ["Goal", "Visitors", "3"] in rows
    assert web.call("GET", "/admin/reports").status == 303 and web.call("GET", "/admin/reports.csv").status == 303      # signed in only


def test_money_is_typed_in_by_the_month_and_bad_amounts_are_refused(env, web):      # noqa: F811
    cookie = web.login()
    month = web.app.clock().strftime("%Y-%m")
    ok = web.call("POST", "/admin/money", f"month={month}&days=30&server=12.50&mail=0&ads=100", cookie=cookie)
    assert ok.status == 303 and "m=Saved." in ok.headers["Location"] and ok.headers["Location"].endswith("#money")
    got = reports.money(web.app.desk(), month)
    assert got["cost"] == 12.5 and got["revenue"] == 100 and got["have"] == {"server": 12.5, "mail": 0.0, "ads": 100.0}
    bad = web.call("POST", "/admin/money", f"month={month}&server=a+lot", cookie=cookie)
    assert "e=Type" in bad.headers["Location"] and reports.money(web.app.desk(), month)["cost"] == 12.5
    assert "e=" in web.call("POST", "/admin/money", "month=soon&server=1", cookie=cookie).headers["Location"]
    assert "revenue 100" in web.call("GET", "/admin/reports", cookie=cookie).text


def test_the_algorithm_page_says_the_real_numbers_and_switches_the_fact_check(env, web):      # noqa: F811
    cookie = web.login()
    page = web.call("GET", "/admin/algorithm", cookie=cookie).text
    for text in (f"The best {T.BUCKET}.", f"{T.PICK} are picked.", f"{T.PAPER} for the paper, up to {T.PICK - T.PAPER} spares.", "Source trust × 2", "No AI decides.",
                 "Is it real?", "Full Fact", "No: the terms forbid automated systems", "What is measured today", "Rules you can change now", "Rules that can be added", "None of these is built."):
        assert text in page, text
    assert 'name="verify_mode"' in page and '<option value="watch" selected>' in page
    saved = web.call("POST", "/admin/settings", "back=algorithm&verify_mode=on", cookie=cookie)
    assert saved.status == 303 and saved.headers["Location"].startswith("/admin/algorithm?m=Saved.")
    assert dk.get_settings(web.app.desk())["verify_mode"] == "on" and '<option value="on" selected>' in web.call("GET", "/admin/algorithm", cookie=cookie).text
    assert web.call("GET", "/admin/algorithm").status == 303


def test_the_sops_are_in_admin_under_settings(env, web):      # noqa: F811
    cookie = web.login()
    page = web.call("GET", "/admin/sops", cookie=cookie).text
    assert page.count('id="sop-0') == 12 and 'href="/admin/sops" class="on"' in page and "fact-checkers" in page
    home = web.call("GET", "/admin/settings", cookie=cookie).text
    for tab in ("Reports", "Algorithm", "SOPs"):
        assert f">{tab}</a>" in home
    assert web.call("GET", "/admin/sops").status == 303


def test_no_admin_page_carries_a_handler_the_security_rule_refuses(env, web):      # noqa: F811
    """An on...= attribute never runs in Admin (inline handlers are refused), so it is a button that does nothing."""
    from pipeline import server, social_pages
    cookie = web.login()
    for path in ("dashboard", "structure", "social", "settings", "readers", "news", "reports", "algorithm", "sops", "backup"):
        page = web.call("GET", f"/admin/{path}", cookie=cookie).text
        assert not re.search(r"<[a-z][^>]*\son[a-z]+=", page), path
    assert server.sec.script_hash(social_pages.SELECT_JS) in server.DESK_CSP and social_pages.SELECT_JS in web.call("GET", "/admin/social", cookie=cookie).text

