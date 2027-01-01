"""The engine (pipeline/engine/): what it learns, how it picks, and that it changes nothing while it only watches. No network."""
import json
import random
from collections import Counter
from datetime import date, timedelta

import pytest

from pipeline import daily_prepare as prep, desk as dk
from pipeline.engine import flow, learn, outside, page, pick, tuning as T
from pipeline.engine.features import ORDER, describe
from pipeline.output import write_feed

from test_source_pool import DAY, NOW, pool  # noqa: F401  (pool is a fixture)

SECTIONS = ("AI", "Technology", "Tech business", "Founders & startups", "Product launches", "Tech geopolitics")


# ---------------------------------------------------------------- learning

def fact(issue, story, position, seen=300, q=1.0, **more):
    seen, card = seen or 300, seen is not None
    row = {"issue": issue, "story": story, "title": story, "category": "AI", "source": "S", "position": position, "tracked": True, "has_card": card,
            "seen": seen, "skipped": round(seen * .3 / q), "opens": 0, "open_readers": round(seen * .12 * q), "seen_open": round(seen * .12 * q),
            "read_secs": round(seen * .12 * q) * 40 * q, "timed": round(seen * .12 * q), "dwell_secs": seen * 3 * q, "likes": round(seen * .03 * q),
            "comments": round(seen * .02 * q), "comments_opened": round(seen * .08 * q), "shares": round(seen * .02 * q), "source_clicks": round(seen * .03), **more}
    return row if card else {**row, "seen": None, "skipped": None, "dwell_secs": None, "seen_open": None}


def reward(facts):
    return {r["story"]: r["y"] for r in learn.rewards(facts)}


def issue_of(day="2027-01-01", n=20, **changes):
    return [fact(day, f"{day}-{i}", i + 1, **changes.get(f"s{i}", {})) for i in range(n)]


def test_sharing_and_reading_lift_a_story_and_clicks_alone_never_do():
    y = reward(issue_of(s7=dict(q=2.0), s12=dict(seen_open=290, source_clicks=200), s15=dict(skipped=280)))
    typical = y["2027-01-01-9"]
    assert y["2027-01-01-7"] > typical + 0.3
    others = y["2027-01-01-11"]                                      # a typical story of the same part of the paper
    assert y["2027-01-01-12"] - others < 0.1 < y["2027-01-01-7"] - y["2027-01-01-12"]      # clicked by nearly everyone, read no longer than usual
    assert y["2027-01-01-15"] < others


def test_the_place_in_the_paper_is_not_mistaken_for_interest():
    facts = []
    for d in range(12):                                              # the lead always gets twice the attention
        day = (date(2027, 1, 1) + timedelta(days=d)).isoformat()
        facts += issue_of(day, s0=dict(q=2.0))
    y = reward(facts)
    lead = [v for k, v in y.items() if k.endswith("-0")]
    assert max(lead) < 0.25


def test_one_visitor_cannot_make_a_story():
    base = issue_of()
    flooded = [dict(f, comments=f["comments"] + 60, comments_opened=f["comments_opened"] + 1, shares=f["shares"] + 1, likes=f["likes"] + 1, opens=5000,
                    read_secs=f["read_secs"] + 1800, dwell_secs=f["dwell_secs"] + 120) if f["position"] == 8 else f for f in base]
    assert reward(flooded)["2027-01-01-7"] - reward(base)["2027-01-01-7"] < 0.12


def test_unknown_is_not_zero_and_film_stories_are_compared_with_each_other():
    rows = issue_of(n=10)
    rows += [fact("2027-01-01", f"film{i}", None, seen=None, likes=None) for i in range(6)]
    rows += [dict(fact("2026-11-01", "old", 1), tracked=False, seen=None)]
    y = reward(rows)
    assert "old" not in y and len(y) == 16
    assert abs(y["film0"] - y["2027-01-01-5"]) < 0.25


def test_stories_few_people_reach_are_not_marked_down_for_it():
    rnd, facts = random.Random(5), []
    for d in range(30):
        day = (date(2027, 1, 1) + timedelta(days=d)).isoformat()
        for i in range(48):                                          # everyone behaves the same; far down there are only fewer people
            seen = max(3, round(60 * .95 ** i))
            did = lambda chance: sum(rnd.random() < chance for _ in range(seen))
            opens = did(.1)
            facts.append(fact(day, f"{day}-{i}", i + 1, seen=seen, seen_open=opens, open_readers=opens, timed=opens, read_secs=opens * 60, shares=did(.01), likes=None, comments=0,
                              dwell_secs=seen * 4, skipped=did(.3), source_clicks=0))
    y = [(int(k.rsplit("-", 1)[1]), v) for k, v in reward(facts).items()]
    mean = lambda low, high: sum(v for i, v in y if low <= i < high) / sum(low <= i < high for i, _ in y)
    assert abs(mean(0, 16) - mean(32, 48)) < 0.01


def world(topic_bias, readers=400, issues=25, seed=3):
    rnd, rows = random.Random(seed), []
    for d in range(issues):
        day = (date(2027, 1, 1) + timedelta(days=d)).isoformat()
        facts, feats = [], {}
        for i in range(50):
            cat, topic = rnd.choice(ORDER), rnd.choice(("chips", "fusion", "robots", "privacy"))
            x = {f"cat:{cat}": 1.0, f"topic:{topic}": 1.0, f"src:S{rnd.randrange(20)}": 1.0}
            facts.append(fact(day, f"{day}-{i}", i + 1, seen=readers, q=topic_bias.get(topic, 1) * topic_bias.get(cat, 1) * rnd.uniform(.7, 1.3)))
            feats[f"{day}-{i}"] = x
        rows += [dict(issue=r["issue"], x=feats[r["story"]], y=r["y"], w=learn.weight(r, date(2027, 1, 26))) for r in learn.rewards(facts)]
    return learn.fit(rows)


def test_it_learns_a_planted_preference_and_forgets_old_ones():
    model = world({"fusion": 1.8, "Launches": 0.6})
    e = lambda k: model["features"][k]["effect"]
    assert e("topic:fusion") > 0.2 and e("topic:fusion") > max(e(f"topic:{t}") for t in ("chips", "robots", "privacy")) + 0.2
    assert e("cat:Launches") < min(e(f"cat:{c}") for c in ORDER if c != "Launches")
    row = dict(issue="2027-01-01", seen=100)
    assert learn.weight(row, date(2027, 1, 15)) == pytest.approx(learn.weight(row, date(2027, 1, 1)) / 2)


def test_it_only_has_a_say_when_its_guesses_come_true():
    liked, nothing = world({"fusion": 1.8, "Launches": 0.6}), world({})
    assert liked["proven"] > 0.8 and nothing["proven"] < 0.2
    stories = lambda: [dict(id=t, category="AI", source="s", base=8.0, x={"cat:AI": 1.0, f"topic:{t}": 1.0}) for t in ("chips", "fusion")]
    first, second = pick.score(stories(), liked)
    assert first["id"] == "fusion" and first["score"] - second["score"] > 1.5             # as much as a step of source trust: enough to change the paper
    assert max(abs(s["interest_points"]) for s in pick.score(stories(), nothing)) < 0.5
    grown = None
    for _ in range(10):
        grown = pick.sizes(grown, liked)
    assert grown["Launches"] < pick.even()["Launches"] and min(grown.values()) >= T.MIN_PER_CATEGORY


def test_without_readers_the_score_is_exactly_todays_score():
    empty = learn.fit([])
    assert empty["trust"] == 0 and learn.predict(empty, {"cat:AI": 1.0}) == (0.0, 1.0, {})
    stories = [dict(id=str(i), category="AI", source="s", base=float(i), x={"cat:AI": 1.0}) for i in range(5)]
    assert [s["score"] for s in pick.score(stories, empty)] == [4, 3, 2, 1, 0]
    unknown = pick.score([dict(id="new", category="AI", source="n", base=5.0, x={"topic:nothing like it": 1.0})], world({}))[0]
    assert 0 < unknown["explore_points"] <= T.EXPLORE_POINTS


# ---------------------------------------------------------------- picking

def many(n, cats=ORDER, seed=1, **kw):
    rnd = random.Random(seed)
    return [dict(id=f"n{i:04}", title=f"Story {i}", category=cats[i % len(cats)], source=f"S{rnd.randrange(60)}", base=rnd.uniform(3, 13), x={f"cat:{cats[i % len(cats)]}": 1.0}, **kw)
            for i in range(n)]


def test_sizes_move_slowly_add_up_and_keep_every_category():
    model = {"trust": 1.0, "features": {"cat:AI": {"effect": 3.0}, "cat:Launches": {"effect": -3.0}, "cat:Founders": {"effect": -3.0}}}
    now = None
    for _ in range(40):
        before, now = now or pick.even(), pick.sizes(now, model)
        assert sum(now.values()) == 50 and max(abs(now[c] - before[c]) for c in ORDER) <= T.SIZE_STEP
        assert all(now[c] >= T.MIN_PER_CATEGORY for c in ORDER) and max(now.values()) <= T.MAX_PER_CATEGORY
    assert now["AI"] == T.MAX_PER_CATEGORY and now["Launches"] == T.MIN_PER_CATEGORY and now["Founders"] == T.FILM_FLOORS["Founders"]
    assert pick.sizes(None, {}) == pick.even()


@pytest.mark.parametrize("usable,spares", [(300, 15), (65, 15), (57, 7), (50, 0), (49, 0)])
def test_fewer_usable_stories_mean_fewer_spares_never_padding(usable, spares):
    ranked = pick.score(many(usable), {})
    main, extra = pick.choose(pick.bucket(ranked), pick.sizes(None, {}))
    assert (len(main), len(extra)) == (min(50, usable), spares)
    assert len({s["id"] for s in main + extra}) == len(main) + len(extra)
    if spares == 15:
        assert {s["category"] for s in extra} == set(ORDER)


def test_a_loud_category_cannot_push_the_others_out_and_a_thin_one_cannot_empty_the_paper():
    stories = many(400)
    for s in stories:
        s["base"] += 50 * (s["category"] == "AI")
    kept = pick.bucket(pick.score(stories, {}))
    assert len(kept) == 200 and min(Counter(s["category"] for s in kept).values()) >= T.BUCKET_MIN
    main, _ = pick.choose(kept, pick.sizes(None, {}))
    assert Counter(s["category"] for s in main) == pick.even()
    thin = [s for s in stories if s["category"] != "Launches"] + [s for s in stories if s["category"] == "Launches"][:2]
    main, _ = pick.choose(pick.score(thin, {}), pick.sizes(None, {}))
    assert len(main) == 50 and Counter(s["category"] for s in main)["Launches"] == 2


def test_repeated_source_and_subject_count_for_less():
    rows = [dict(id=f"a{i:02}", category="AI", source="Same", base=10 - i * .01, x={"topic:chips": 1.0}) for i in range(20)]
    rows += [dict(id=f"b{i:02}", category="AI", source=f"o{i}", base=7.5, x={}) for i in range(20)]
    main, _ = pick.choose(pick.score(rows, {}), {"AI": 15}, paper=15, total=15)
    assert 3 <= sum(s["source"] == "Same" for s in main) < 12


def test_order_gives_films_their_subjects_and_leaves_every_category_for_the_text_sections():
    main, _ = pick.choose(pick.score(many(300), {}), pick.sizes(None, {}))
    for s in main[:10]:
        s["picture"] = False
    ids = pick.arrange(main)
    assert sorted(s["id"] for s in ids) == sorted(s["id"] for s in main)
    front, back = Counter(s["category"] for s in ids[:30]), {s["category"] for s in ids[30:]}
    assert back == set(ORDER) and front["Geopolitics"] >= 6 and front["Business"] + front["Founders"] == 10


def test_a_story_without_a_picture_changes_places_only_within_its_category():
    m = lambda i, c, p: dict(id=i, category=c, score=5.0, picture=p)
    main, spares = pick.prefer_pictures([m("a", "AI", False), m("b", "Business", False), m("c", "AI", True)], [m("x", "Launches", True), m("y", "AI", False), m("z", "AI", True)])
    assert [s["id"] for s in main] == ["z", "b", "c"] and [s["id"] for s in spares] == ["x", "y", "a"]


# ---------------------------------------------------------------- the daily preparation

@pytest.fixture
def newsroom(pool, monkeypatch):  # noqa: F811
    news, desk, base, rows, add, visits = pool
    def more(n, cats=SECTIONS):
        for i in range(65, n):
            add(i)
        for r in news.execute("SELECT id FROM articles").fetchall():
            i = int(r["id"][1:])
            news.execute("UPDATE articles SET category=?, image_url=? WHERE id=?", (cats[i % len(cats)], f"https://img.test/{i}.jpg", r["id"]))
    more(65)
    dk.save_settings(desk, {"engine_mode": "shadow"})           # most of these tests start from watching; the ones about picking turn it on
    monkeypatch.setattr(flow, "usable_picture", lambda urls, agent, fetch=None: bool(urls))
    monkeypatch.setattr(flow, "refresh", lambda *a, **k: {"trust": 0.0, "stories": 0})
    return news, desk, base, rows, more, visits


def read(base, name):
    return json.loads((base / name).read_text())


def two_runs(newsroom, monkeypatch, second):
    """The files of a run with the engine watching, and of the same run with `second` in its place."""
    news, desk, base, rows, more, visits = newsroom
    more(120)
    import shutil
    out = []
    for fake in (None, second):
        with monkeypatch.context() as m:
            if fake:
                m.setattr(prep.engine, "shadow", fake)
            result = prep.run(DAY, now=NOW)
        files = {p.relative_to(base).as_posix(): p.read_bytes() for p in base.rglob("*") if p.is_file() and p.name != "production-events.jsonl"}      # that one holds the times
        out.append((result, dk.final_list(desk, DAY), files))
        shutil.rmtree(base)
        desk.execute("DELETE FROM issues")
    return out


def test_shadow_run_writes_the_same_files_as_a_run_without_the_engine(newsroom, monkeypatch):
    with_engine, without = two_runs(newsroom, monkeypatch, lambda *a: None)
    assert with_engine == without and "spares.json" not in with_engine[2]
    r = flow.record(DAY)
    assert r["mode"] == "shadow" and len(r["picked"]) == 50 and len(r["spares"]) == 15 and r["paper"] == with_engine[1]
    assert not dk.public_dir().exists()


def test_a_fault_in_the_engine_never_costs_an_issue(newsroom, monkeypatch):
    news, desk, base, rows, more, visits = newsroom
    real = flow.plan_for
    monkeypatch.setattr(flow, "plan_for", lambda *a: 1 / 0)
    assert prep.run(DAY, now=NOW)["status"] == "awaiting_editorial" and flow.record(DAY) is None
    usual = dk.final_list(desk, DAY)
    (base / "issue.json").unlink()
    (base / "editorial-input.json").unlink()
    desk.execute("DELETE FROM issues")
    dk.save_settings(desk, {"engine_mode": "on"})
    prep.run(DAY, now=NOW)
    assert dk.final_list(desk, DAY) == usual and "spares" not in read(base, "editorial-input.json")
    (base / "issue.json").unlink()
    (base / "editorial-input.json").unlink()
    desk.execute("DELETE FROM issues")
    monkeypatch.setattr(flow, "plan_for", real)
    monkeypatch.setattr(flow, "select", lambda *a: 1 / 0)       # a fault after the plan, while picking
    assert prep.run(DAY, now=NOW)["status"] == "awaiting_editorial"
    assert dk.final_list(desk, DAY) == usual and "spares" not in read(base, "editorial-input.json")
    assert read(base, "intake-selection.json")["chosen_by"] == "rules"


def start(newsroom, n=65, bad=0):
    news, desk, base, rows, more, visits = newsroom
    more(n)
    for i in range(bad):
        rows[i] = None
    dk.save_settings(desk, {"engine_mode": "on"})
    return prep.run(DAY, now=NOW)


@pytest.mark.parametrize("bad,spares", [(0, 15), (8, 7), (15, 0)])
def test_on_prepares_the_paper_and_as_many_spares_as_qualify(newsroom, bad, spares):
    news, desk, base, *_ = newsroom
    assert start(newsroom, bad=bad)["status"] == "awaiting_editorial"
    ids, inputs = dk.final_list(desk, DAY), read(base, "editorial-input.json")
    assert len(ids) == 50 and inputs["ranked_ids"] == ids == [s["id"] for s in inputs["stories"]]
    extra = [s["id"] for s in inputs.get("spares", [])]
    assert len(extra) == spares and not set(extra) & set(ids)
    assert all((base / "source-evidence" / f"{i}.json").exists() for i in extra)
    assert len(flow.record(DAY)["spares"]) == spares
    text = (base / "issue.json").read_text()
    assert not any(i in text for i in extra) and not dk.public_dir().exists()
    assert not prep.occupied(desk, "2027-01-01")[0] & set(extra)                        # free for tomorrow


def test_forty_nine_usable_stories_are_still_too_few(newsroom):
    news, desk, base, *_ = newsroom
    with pytest.raises(ValueError, match="Only 49 of 65"):
        start(newsroom, bad=16)
    assert not dk.final_list(desk, DAY) and not (base / "editorial-input.json").exists()


def test_a_short_category_is_searched_further_before_others_take_its_places(newsroom):
    news, desk, base, rows, more, visits = newsroom
    more(330)
    for i in range(330):
        if i % 6 == 4 and i < 240:                                                       # the first 40 launches cannot be read
            rows[i] = None
    dk.save_settings(desk, {"engine_mode": "on"})
    prep.run(DAY, now=NOW)
    cats = Counter(s["category"] for s in read(base, "editorial-input.json")["stories"])
    assert cats["Product launches"] >= T.MIN_PER_CATEGORY and sum(cats.values()) == 50
    assert read(base, "candidate-check.json")["available"] == 330                        # the full record stays


def report(base, ids, **keys):
    write_feed(dict(issue=DAY, ranked_ids=ids, publication_blocked=True, **keys), base / "editorial-source-review.json")


def test_swaps_take_a_prepared_spare_of_the_same_category_in_the_same_place(newsroom):
    news, desk, base, *_ = newsroom
    start(newsroom)
    ids, inputs = dk.final_list(desk, DAY), read(base, "editorial-input.json")
    cat = {s["id"]: s["category"] for s in inputs["stories"] + inputs["spares"]}
    spares = {s["id"] for s in inputs["spares"]}
    write_feed({"episodes": [{"timeline": "one.json"}, {"timeline": "two.json"}]}, base / "editorial-plan.json")
    write_feed({"chunks": [{"id": "intro"}, {"id": ids[4]}]}, base / "one.json")
    write_feed({"chunks": [{"id": "intro"}, {"id": ids[2]}]}, base / "two.json")
    report(base, ids, source_inaccessible_ids=[ids[2]], image_unavailable_ids=[ids[40]])
    prep.run(DAY, now=NOW + timedelta(minutes=5))
    now = dk.final_list(desk, DAY)
    assert [i for i in range(50) if now[i] != ids[i]] == [2, 40]
    assert {now[2], now[40]} <= spares and cat[now[2]] == cat[ids[2]] and cat[now[40]] == cat[ids[40]]
    r = read(base, "editorial-source-review.json")
    assert r["publication_blocked"] and [(x["old_id"], x["new_id"], x["reason"], x["prepared_spare"], x["films_to_render_again"]) for x in r["replacements"]] == [
        (ids[2], now[2], "source_inaccessible_ids", True, [2]), (ids[40], now[40], "image_unavailable_ids", True, [])]
    after = read(base, "editorial-input.json")
    assert after["ranked_ids"] == now and {s["id"] for s in after["spares"]} == spares - {now[2], now[40]}
    assert ids[2] not in {s["id"] for s in after["spares"]}
    assert {s["id"] for s in flow.load_spares(base, DAY)} == spares - {now[2], now[40]}


def test_when_spares_run_out_bad_sources_use_the_wider_pool_and_missing_pictures_stay_as_text(newsroom):
    news, desk, base, rows, more, visits = newsroom
    start(newsroom, n=200)
    ids, inputs = dk.final_list(desk, DAY), read(base, "editorial-input.json")
    cat = {s["id"]: s["category"] for s in inputs["stories"]}
    flow.save_spares(base, DAY, NOW, [])
    report(base, ids, invalid_source_ids=[ids[0]], footage_unavailable_ids=[ids[1]])
    prep.run(DAY, now=NOW + timedelta(minutes=5))
    now, r = dk.final_list(desk, DAY), read(base, "editorial-source-review.json")
    assert now[0] != ids[0] and now[1:] == ids[1:] and r["kept_as_text_ids"] == [ids[1]]
    assert not r["replacements"][0]["prepared_spare"]
    assert {s["id"]: s["category"] for s in read(base, "editorial-input.json")["stories"]}[now[0]] == cat[ids[0]]


def test_picture_reports_change_nothing_while_the_engine_only_watches(newsroom):
    news, desk, base, *_ = newsroom
    prep.run(DAY, now=NOW)
    ids = dk.final_list(desk, DAY)
    report(base, ids, image_unavailable_ids=ids[:3])
    prep.run(DAY, now=NOW + timedelta(minutes=5))
    assert dk.final_list(desk, DAY) == ids and not (base / "selection-revisions").exists()


@pytest.mark.parametrize("state", ["held", "live"])
def test_held_and_live_issues_are_never_swapped(newsroom, state):
    news, desk, base, *_ = newsroom
    start(newsroom)
    ids = dk.final_list(desk, DAY)
    report(base, ids, invalid_source_ids=ids[:2])
    dk.set_issue(desk, DAY, **({"held": 1} if state == "held" else {"state": "live"}))
    prep.run(DAY, now=NOW + timedelta(minutes=5))
    assert dk.final_list(desk, DAY) == ids and len(flow.load_spares(base, DAY)) == 15


def test_a_dead_spare_is_not_used(newsroom, monkeypatch):
    news, desk, base, rows, *_ = newsroom
    start(newsroom)
    ids, spares = dk.final_list(desk, DAY), read(base, "editorial-input.json")["spares"]
    cat = {s["id"]: s["category"] for s in read(base, "editorial-input.json")["stories"]}
    old = next(i for i in ids if cat[i] == spares[0]["category"])
    same = [s["id"] for s in spares if s["category"] == spares[0]["category"]]
    rows[int(same[0][1:])] = None
    (base / "source-screen" / f"{same[0]}.json").unlink()
    report(base, ids, invalid_source_ids=[old])
    prep.run(DAY, now=NOW + timedelta(minutes=5))
    new = dk.final_list(desk, DAY)[ids.index(old)]
    assert new != same[0] and new != old


# ---------------------------------------------------------------- settings, the admin section, outside the paper

def test_settings_are_checked_and_the_engine_picks_unless_turned_off(pool):  # noqa: F811
    desk = pool[1]
    assert flow.on(desk) and flow.minimum(desk) == 4            # on since 1 January 2027, the owner's decision
    dk.save_settings(desk, {"engine_mode": "shadow"})
    assert flow.mode(desk) == "shadow" and not flow.on(desk)
    for bad in ({"engine_mode": "yes"}, {"engine_min_per_category": "9"}, {"engine_min_per_category": "0"}):
        with pytest.raises(ValueError):
            dk.save_settings(desk, bad)
    dk.save_settings(desk, {"engine_mode": "on", "engine_min_per_category": "5"})
    assert flow.on(desk) and flow.minimum(desk) == 5


def test_learning_from_facts_uses_the_features_saved_with_the_issue(pool):  # noqa: F811
    news = pool[0]
    write_feed({"issue": "2026-12-28", "features": {"a001": {"topic:saved": 1.0}}}, flow.record_path("2026-12-28"))
    facts = [fact("2026-12-28", f"a{i:03}", i + 1) for i in range(5)]
    model = flow.refresh(news, NOW, facts=facts)
    assert model["stories"] == 5 and model["issues"] == 1 and flow.load_model()["views"] == 1500
    assert model["features"]["src:Outlet"]["stories"] == 4                             # the saved story kept what was saved
    assert flow.refresh(news, NOW)["stories"] == 5                                      # once a day


def test_the_section_is_short_escaped_and_only_reads(newsroom):
    news, desk, base, *_ = newsroom
    assert "has not learned from readers yet" in page.section(desk) and not flow.folder().exists()
    news.execute("UPDATE articles SET title='<script>alert(1)</script> chips ' || id")
    prep.run(DAY, now=NOW)
    model = world({"fusion": 1.8})
    model["features"]["name:<b>Acme"] = {"effect": .5, "stories": 9}
    write_feed({"stories": 1250, "issues": 25, "views": 500000, **model}, flow.folder() / "model.json")
    r = flow.record(DAY)
    r["paper"] = r["paper"][5:]
    write_feed(r, flow.record_path(DAY))
    html = page.section(desk)
    assert "Watching only" in html and "Fusion" in html and "1,250 stories" in html and "31 December" in html
    assert "<script" not in html and "<b>Acme" not in html


def test_guidance_orders_sources_without_adding_or_dropping(monkeypatch):
    class S:
        def __init__(self, name): self.name = name
    model = {"trust": .5, "features": {"src:B": {"effect": .4, "stories": 9}, "src:C": {"effect": -.3, "stories": 9}, "topic:chips": {"effect": .2, "stories": 9}}}
    monkeypatch.setattr(flow, "load_model", lambda: model)
    assert [s.name for s in flow.order_sources([S("A"), S("C"), S("B"), S("D")])] == ["B", "A", "D", "C"]
    assert outside.guidance(model)["subjects"][0]["subject"] == "chips"
    monkeypatch.setattr(flow, "load_model", lambda: None)
    assert [s.name for s in flow.order_sources([S("A"), S("C")])] == ["A", "C"]


def test_social_ranking_follows_readers_until_posts_have_numbers():
    model = dict(world({}), trust=1.0)
    model["names"], model["inverse"] = ["src:Good"], [[.1]]
    model["features"] = {"src:Good": {"effect": .5, "stories": 9}}
    stories = [dict(id="a", title="One thing", category="AI", source="Other"), dict(id="b", title="Two thing", category="AI", source="Good")]
    assert [r["id"] for r in outside.rank_for_social(stories, model)] == ["b", "a"]
    posts = [dict(title="Post", category="AI", source="Other", rel=3.0), dict(title="Post", category="AI", source="Good", rel=.1)] * 150
    assert [r["id"] for r in outside.rank_for_social(stories, model, posts)] == ["a", "b"]
    assert outside.rank_for_social(stories, None)


def test_our_own_posts_count_as_evidence_film_by_film(pool):  # noqa: F811
    from pipeline.social import store
    news, desk = pool[0], pool[1]
    store.migrate(desk)
    ids = [r["id"] for r in news.execute("SELECT id FROM articles ORDER BY id LIMIT 6")]
    def post(platform, n, chapters, views):
        desk.execute("INSERT INTO social_posts (issue,platform,kind,story,token,text,link,target,media,features,status,scheduled_at,posted_at,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (DAY, platform, "roundup", f"v{n}", f"{platform}{n}", "t", "l", "x", json.dumps({"chapters": [{"id": i} for i in chapters]}), "{}", "posted", "2026-12-30T00:00:00Z", "2026-12-30T00:00:00Z", "2026-12-30T00:00:00Z"))
        pid = desk.execute("SELECT last_insert_rowid()").fetchone()[0]
        desk.execute("INSERT INTO social_metrics VALUES (?,?,?,?,?,?,'{}')", (pid, "2026-12-30T01:00:00Z", views, 0, 0, 0))
    for n, (chapters, views) in enumerate(((ids[:2], 9000), (ids[2:4], 1000), (ids[4:], 1000))):
        post("youtube", n, chapters, views)
        post("discord", n, chapters, 0)                         # a network that gives no numbers back says nothing
    known = lambda issue, uid: {f"id:{uid}": 1.0}
    rows = outside.post_rows(desk, NOW.date(), known)
    assert len(rows) == 6 and {r["issue"] for r in rows} == {DAY}
    y = {next(iter(r["x"])): r["y"] for r in rows}
    assert y[f"id:{ids[0]}"] > 0 > y[f"id:{ids[2]}"] and abs(sum(r["y"] for r in rows)) < 1e-9       # against the other films, not against nothing
    assert abs(sum(r["w"] for r in rows) - 3 * T.POST_WEIGHT) < 1e-9
    assert outside.post_rows(desk, NOW.date(), lambda issue, uid: None) == []
    model = flow.refresh(news, NOW, facts=[], desk=desk)
    assert model["posts"] == 3 and model["stories"] == 0


def test_reader_facts_contract(pool):  # noqa: F811
    data = pytest.importorskip("pipeline.interest_data")
    assert data.story_facts(days=T.DAYS, now=NOW) == [] and flow.refresh(pool[0], NOW)["stories"] == 0


def test_features_know_topic_source_money_and_shape():
    from pipeline.funnel.brief import load_brief
    x = describe("Nvidia raises $5 billion for chips?", "Tech business", "Outlet", brief=load_brief(), freshness=1.0, outlets=4, velocity=9)
    assert x["cat:Business"] == 1 and x["src:Outlet"] == 1 and x["shape:money"] and x["shape:question"] and x["outlets"] > .5 and x["trend"] == 1
    assert any(k.startswith(("topic:", "name:")) for k in x)
