"""The editor file (pipeline/editorial/): the context store, the bundle, the checks, the import, applying it to the paper,
and the theme kit. One full run at the end: finalize -> import -> cut -> voice -> render -> R2 stand-in -> the paper plays it."""
import colorsys
import re
import io
import json
import os
import random
import shutil
import subprocess
import sys
import zipfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline import db, desk as dk
from pipeline.config import load_config
from pipeline.editorial import briefing as bf, check, paper as ep, store
from pipeline.funnel import issue as fi, publish as fp

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIX = HERE / "fixtures" / "editorial"
CFG = load_config()
STORIES = json.loads((FIX / "stories.json").read_text())
DATE = "2026-11-26"
SECTION = {"Technology": "technology", "AI": "ai", "Tech business": "business", "Founders & startups": "founders", "Product launches": "launches", "Tech geopolitics": "geopolitics"}
_CAT = {}


def catalogue():
    if "c" not in _CAT:
        _CAT["c"] = bf.catalogue(CFG)
    return json.loads(json.dumps(_CAT["c"]))


def png(seed=0, w=640, h=400) -> bytes:
    from PIL import Image, ImageDraw
    rng = random.Random(seed)
    im = Image.new("RGB", (w, h), (rng.randrange(256), rng.randrange(256), rng.randrange(256)))
    d = ImageDraw.Draw(im)
    for _ in range(14):                                       # a different picture for every seed
        x, y = rng.randrange(w), rng.randrange(h)
        d.rectangle([x, y, x + rng.randrange(40, 260), y + rng.randrange(30, 200)], fill=(rng.randrange(256), rng.randrange(256), rng.randrange(256)))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def page_html(s: dict, url: str) -> bytes:
    figs = "".join(f'<figure><img src="/img/{s["key"]}-{n}.jpg" alt="{im["alt"]}" width="{im["w"]}" height="{im["h"]}"><figcaption>{im["caption"]}</figcaption></figure>'
                   for n, im in enumerate(s["images"]))
    og = f'<meta property="og:image" content="/img/{s["key"]}-og.jpg"><meta property="og:image:alt" content="{s["images"][0]["alt"]}">' if s["images"] else ""
    paras = "".join(f"<p>{p}</p>" for p in s["paras"])
    return f'<html><head>{og}</head><body><nav><p>Subscribe to our newsletter for the latest news every morning</p></nav><article>{paras}{figs}</article></body></html>'.encode()


class Fetcher:
    def __init__(self, pages):
        self.pages = pages

    def page(self, url):
        return self.pages.get(url)


@pytest.fixture
def world(tmp_path, monkeypatch):
    for k, sub in (("BOUGHT_DATA", "data"), ("BOUGHT_PUBLIC", "public"), ("BOUGHT_OUT", "out")):
        monkeypatch.setenv(k, str(tmp_path / sub))
    (tmp_path / "public" / "js").mkdir(parents=True)
    shutil.copy(ROOT / "public" / "styles.css", tmp_path / "public" / "styles.css")
    shutil.copy(ROOT / "public" / "js" / "data.template.js", tmp_path / "public" / "js" / "data.template.js")
    news = db.connect(tmp_path / "data" / "news.db")
    desk = dk.connect(tmp_path / "data" / "desk.db")
    return SimpleNamespace(tmp=tmp_path, news=news, desk=desk, pages={})


def add_stories(w, copies=1, only=None) -> list:
    ids = []
    for c in range(copies):
        for s in STORIES:
            if only and s["key"] not in only:
                continue
            aid = f"{s['key']}{c:02d}"
            url = f"https://news.test/{aid}"
            title = s["title"] if c == 0 else f"{s['title']} (update {c})"
            w.news.execute("INSERT INTO articles (id, canonical_url, source, category, source_weight, title, summary, image_url, image_credit, published_at, fetched_at, status) "
                           "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (aid, url, s["source"], s["category"], 5, title, s["summary"], None, None, "2026-11-25T08:00:00Z", "2026-11-25T09:00:00Z", "new"))
            w.pages[url] = page_html(s, url)
            ids.append(aid)
    return ids


def fill(w, ids, free=()):
    sources = [SimpleNamespace(name=s["source"], image_rights="free" if s["source"] in free else "use") for s in STORIES]
    return store.ensure_context(w.news, Fetcher(w.pages), ids, sources, DATE, download=lambda u: png(sum(map(ord, u))))


def finalize(w, ids, videos=()):
    dk.set_issue(w.desk, DATE, state="finalized", list=json.dumps(ids))
    for v in videos:
        ep.set_pick(w.desk, DATE, v, True, CFG.funnel_video_count)


def make(w, ids, videos=(), part=(1, 1)):
    return bf.build(w.news, CFG, DATE, ids, set(videos), part, cat=catalogue())

# ---------------------------------------------------------------- the stand-in editor (writes a schema-valid file from any briefing)


def _hex(h, s, l):
    r, g, b = colorsys.hls_to_rgb(h % 1, l, s)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def py_recipe(rng, name, kit, against):
    opts = kit["options"]
    for _ in range(2000):
        h, dark = rng.random(), rng.random() < 0.6
        p = ({"bg": _hex(h, .4, .09), "ink": _hex(h, .2, .92), "mute": _hex(h, .15, .68), "line": _hex(h, .35, .62), "accent": _hex(h + .4, .85, .62), "accent2": _hex(h + .7, .6, .6)} if dark else
             {"bg": _hex(h, .4, .95), "ink": _hex(h, .25, .14), "mute": _hex(h, .12, .4), "line": _hex(h, .35, .3), "accent": _hex(h + .4, .75, .36), "accent2": _hex(h + .7, .55, .42)})
        if check.palette_errors(p):
            continue
        r = {"name": name, "palette": p, **{k: rng.choice(opts[k]) for k in check.NOVELTY}, "layout": {q: rng.choice(opts["layout"][q]) for q in ("9x16", "16x9")}}
        f = check.recipe_fields(r)
        if all(check.differences(f, x) >= 4 for x in against):
            return r
    raise AssertionError("no distinct recipe found")


def balance(b, rng):
    """Front page, then sections inside their ranges (the editor's job, done by plain rules here)."""
    ids = [s["id"] for s in b["stories"]]
    front = {ids[0]: "lead", **{i: "top" for i in ids[1:4]}}
    ranges = {x["id"]: (x["min"], x["max"]) for x in b["paper_layout"]["sections"]}
    sec = {s["id"]: SECTION.get({"Business": "Tech business", "Founders": "Founders & startups", "Launches": "Product launches", "Geopolitics": "Tech geopolitics"}.get(s["section_hint"], s["section_hint"]), "technology")
           for s in b["stories"] if s["id"] not in front}
    for _ in range(500):
        count = {k: sum(1 for v in sec.values() if v == k) for k in ranges}
        low = [k for k in ranges if count[k] < ranges[k][0]]
        high = [k for k in ranges if count[k] > ranges[k][1]]
        if not low and not high:
            break
        src = high[0] if high else max((k for k in ranges if count[k] > ranges[k][0]), key=lambda k: count[k] - ranges[k][0])
        dst = low[0] if low else min((k for k in ranges if count[k] < ranges[k][1]), key=lambda k: count[k])
        mover = next(i for i, v in sec.items() if v == src)
        sec[mover] = dst
    return front, sec


def standin(b, seed=0) -> dict:
    rng = random.Random(seed)
    cat = b["catalogue"]
    front, sec = balance(b, rng)
    ranks, stories, against = {}, [], [r["fields"] for r in b["history"]["recipes"]]
    for st in b["stories"]:
        sid = st["id"]
        f = front.get(sid)
        key = "top" if f == "top" else sec.get(sid, "lead")
        ranks[key] = ranks.get(key, 0) + 1
        quotes = [q["id"] for q in st["quote_candidates"]]
        video = None
        if st["video"]:
            recipe = py_recipe(rng, f"Stand-in {seed} {sid}", cat["theme_kit"], against)
            against.append(check.recipe_fields(recipe))
            scenes = [{"kind": "explain2d", "template": "kinetic_type", "data": {"lines": [{"text": "What changed", "size": "xl"}, {"text": "and why", "size": "md"}]},
                       "narration": "Here is the short version of this story.", "priority": "essential"},
                      {"kind": "explain2d", "template": "checklist", "data": {"items": ["The first point", "The second point"]}, "narration": "Here is what to know.", "priority": "essential"}]
            if quotes:
                scenes.append({"kind": "quote", "quote_id": quotes[0], "narration": "This is how the source put it.", "priority": "optional"})
            if cat["library_images"]:
                scenes.append({"kind": "image", "source": "library", "id": cat["library_images"][0]["id"], "motion": "push_in", "caption": "A picture from our library", "narration": "Here is what it looks like.", "priority": "optional"})
            if len(scenes) < 3:                                   # no quote and no library picture: a drawing instead
                scenes.append({"kind": "explain2d", "template": "object", "data": {"object": "document"}, "narration": "Here is where it is written down.", "priority": "optional"})
            scenes.append({"kind": "end_card"})
            video = {"theme": {"recipe": recipe}, "music": rng.choice(cat["music"]), "scenes": scenes}
        stories.append({"id": sid, "section": sec.get(sid, "technology") if not f else SECTION.get(next((k for k, v in SECTION.items() if v == "technology"), "Technology")),
                        "front": f, "rank": ranks[key], "kick": "NEWS", "t": "A closer look at this story for our readers", "dek": "Here is what happened and why it matters.",
                        "gist": ["The main facts come from the source."], "body": ["We will follow this story as it develops."], "why": "It shows how the industry keeps changing.",
                        "quote_ids": quotes[:1], "card_image": {"use": "source", "id": st["images"][0]["id"]} if st["images"] else {"use": "none"}, "video": video})
    return {"format": check.PAPER, "date": b["date"], "briefing_sha": b["sha"], "stories": stories, "library_requests": [], "notes_for_editor": []}

# ---------------------------------------------------------------- the context store


def test_migrations_run_twice_and_article_pages_are_read(world):
    store.migrate(world.news)
    store.migrate(world.news)
    ids = add_stories(world, only=("outage", "chips", "funding"))
    got = fill(world, ids)
    assert got["pages"] == 3 and got["images"] >= 3
    ctx = world.news.execute("SELECT * FROM story_context WHERE article_id='outage00'").fetchone()
    assert ctx["words"] > 60 and "7 hours and 52 minutes" in ctx["excerpt"] and "newsletter" not in ctx["excerpt"]      # article text, no menu
    imgs = [dict(r) for r in world.news.execute("SELECT * FROM story_images WHERE article_id='outage00' ORDER BY id")]
    assert any(i["alt"] == "Rows of servers in a data hall" for i in imgs)
    fig = next(i for i in imgs if i["caption"])
    assert fig["credit"] == "Jane Doe / Example News" and fig["w"] and fig["h"] and len(fig["fingerprint"]) == 16 and Path(fig["thumb_path"]).exists()
    f = world.news.execute("SELECT thin, words FROM story_context WHERE article_id='funding00'").fetchone()
    assert f["thin"] == int(f["words"] < store.THIN_WORDS) and f["words"] > 60                 # thin under 120 words, as the briefing says
    names = {r[0]: r[1] for r in world.news.execute("SELECT e.name, e.kind FROM story_entities s JOIN entities e ON e.name=s.name WHERE s.article_id='chips00'")}
    assert names.get("Lumen Labs") == "company" and names.get("Priya Raman") == "person"
    store.save_note(world.news, "Priya Raman", "Chief executive of Lumen Labs")
    assert fill(world, ids)["skipped"] == 3                                                     # done once, never fetched again


def test_a_free_source_is_free_and_the_owner_can_clear_a_picture(world):
    ids = add_stories(world, only=("outage", "launch"))
    fill(world, ids, free=("Example News",))
    st = {r["article_id"]: r["license_status"] for r in world.news.execute("SELECT article_id, license_status FROM story_images")}
    assert st["outage00"] == "free" and st["launch00"] == "unknown"
    pic = world.news.execute("SELECT id FROM story_images WHERE article_id='launch00'").fetchone()[0]
    store.clear_image(world.news, pic, True)
    assert world.news.execute("SELECT license_status FROM story_images WHERE id=?", (pic,)).fetchone()[0] == "cleared"


def test_a_page_robots_txt_forbids_is_never_read(world):
    import httpx
    from pipeline.ingest import LiveFetcher
    seen = []

    def handler(r):
        seen.append(r.url.path)
        if r.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        return httpx.Response(200, text="<article><p>" + "secret words " * 50 + "</p></article>")
    f = LiveFetcher(replace(CFG, user_agent="BoughtTest/1"), httpx.Client(transport=httpx.MockTransport(handler)))
    ids = add_stories(world, only=("outage",))
    store.ensure_context(world.news, f, ids, [], DATE)
    ctx = world.news.execute("SELECT * FROM story_context WHERE article_id=?", (ids[0],)).fetchone()
    assert seen == ["/robots.txt"] and ctx["words"] == 0 and ctx["thin"] == 1                 # marked thin; the page was not opened


def test_a_library_image_needs_a_sentence_and_a_free_licence(tmp_path):
    from pipeline.explainer import images
    pic = tmp_path / "p.png"
    pic.write_bytes(png())
    with pytest.raises(ValueError, match="about"):
        images.add(pic, "", "CC0", "https://x.test/p", out_dir=tmp_path / "lib")
    with pytest.raises(ValueError, match="not allowed"):
        images.add(pic, "Rows of servers in a data hall", "CC BY-NC 4.0", "https://x.test/p", "A", out_dir=tmp_path / "lib")
    with pytest.raises(ValueError, match="credit"):
        images.add(pic, "Rows of servers in a data hall", "CC BY 4.0", "https://x.test/p", out_dir=tmp_path / "lib")
    meta = images.add(pic, "Rows of servers in a data hall", "CC0", "https://x.test/p", tags=("datacenter",), out_dir=tmp_path / "lib")
    assert meta["id"] == "lib-rows-of-servers-in-a-data-hall" and (meta["w"], meta["h"]) == (640, 400) and images.all_images(tmp_path / "lib")[0]["about"].startswith("Rows")


def test_brand_colours_come_from_the_site_itself():
    b = store.brand(ROOT / "public")
    assert b["sections"]["AI"] == {"dark": "#9A8AF0", "light": "#6553C4"} and b["sections"]["Back page"] == {"dark": "#CDC8BE", "light": "#4A453E"}
    assert b["weekday"]["Thursday"] == "#5A4FA6" and b["site"]["dark"] == {"bg": "#292A2E", "ink": "#E8E4DC", "mute": "#9C978E"}
    assert store.front_colour(b, "2026-11-26") == "#5A4FA6"                                 # a Thursday

# ---------------------------------------------------------------- the bundle


def test_the_briefing_has_its_shape_and_the_bundle_checks_like_the_desk(world):
    ids = add_stories(world)
    fill(world, ids)
    b = make(world, ids, videos=ids[:3])
    schema = json.loads((ROOT / "pipeline" / "editorial" / "schemas" / "briefing.schema.json").read_text())
    assert check.validate(b, schema) == []
    assert b["sha"] == bf.sha_of(b) and len(b["stories"]) == 10 and sum(s["video"] for s in b["stories"]) == 3
    st = next(s for s in b["stories"] if s["id"] == "outage00")
    assert any(q["text"] == "Some services in the region may see elevated errors," or q["text"].startswith("Some services") for q in st["quote_candidates"])
    assert all(q["text"] in st["text_excerpt"] for q in st["quote_candidates"])            # word for word, by construction
    assert "7 hours and 52 minutes" in " ".join(st["facts"]["numbers"]) or "52 minutes" in " ".join(st["facts"]["numbers"])
    files = bf.bundle_files(b, world.news)
    assert {"briefing.json", "paper.schema.json", "check_paper.py", "FOR-CLAUDE.txt"} <= set(files) and len([f for f in files if f.startswith("contact-sheets/")]) == 3
    out = world.tmp / "bundle"
    out.mkdir()
    for name, data in files.items():
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_bytes(data)
    good = standin(b)
    bad = json.loads(json.dumps(good))
    bad["stories"][0]["t"] = st["paras"][0] if "paras" in st else "A power fault hit one zone of a large Northwind Cloud region on Tuesday morning"
    bad["stories"][1]["dek"] = "It cost $999 billion."
    for name, paper in (("good", good), ("bad", bad)):
        (out / f"{name}.json").write_text(json.dumps(paper))
        run = subprocess.run([sys.executable, "-I", str(out / "check_paper.py"), str(out / "briefing.json"), str(out / f"{name}.json")], capture_output=True, text=True, cwd=out)
        want = check.text_report(check.check(b, paper))
        assert run.stdout.strip() == want.strip(), run.stderr
        assert (run.returncode == 0) == (name == "good") and (want.startswith("OK") == (name == "good"))
    assert "7 or more words in a row" in want and "'999' is not in the source" in want


def test_export_is_blocked_with_a_plain_reason(world):
    ids = add_stories(world)
    finalize(world, ids, videos=ids[:2])
    with pytest.raises(ValueError, match="article text of 10 stories has not been fetched"):
        ep.export(world.desk, world.news, CFG, DATE)
    fill(world, ids)
    zpath, made = ep.export(world.desk, world.news, CFG, DATE)
    names = zipfile.ZipFile(zpath).namelist()
    assert "briefing.json" in names and "check_paper.py" in names and len(made) == 1
    zpath2, parts = ep.export(world.desk, world.news, CFG, DATE, parts=2)
    assert [len(p["stories"]) for p in parts] == [5, 5] and "part-2/briefing.json" in zipfile.ZipFile(zpath2).namelist()
    assert parts[0]["catalogue"] == parts[1]["catalogue"]                                    # the rest is repeated
    assert bf.blockers(world.news, replace(CFG, funnel_video_count=1), DATE, ids, set(ids[:2]))[0].startswith("2 stories are marked Video")


def test_no_videos_chosen_means_no_videos(world):
    ids = add_stories(world)
    finalize(world, ids)
    issue = {"prime": [{"id": i, "headline": "h"} for i in ids], "cards": [], "glance": []}
    issue = ep.apply_to_issue(world.desk, DATE, issue, CFG)
    assert issue["videos"] == []
    from pipeline.explainer import build as eb
    built, stats = eb.build(world.news, CFG, DATE, issue, world.tmp / "out", lambda *a: None, "now")
    assert built == {} and stats["passed"] == 0
    dk.save_settings(world.desk, {})
    world.desk.execute("INSERT OR REPLACE INTO settings VALUES ('video_auto', '1')")          # the old rule, only when switched on
    assert ep.video_ids(world.desk, DATE, CFG) == ids[:CFG.funnel_video_count]


def test_existing_ten_video_picks_are_capped_without_deleting_owner_choices(world):
    ids = add_stories(world)
    finalize(world, ids)
    ep.connect(world.desk)
    world.desk.executemany('INSERT INTO video_picks VALUES (?,?)', [(DATE, uid) for uid in ids])
    assert ep.video_ids(world.desk, DATE, CFG) == ids[:5]
    assert ep.picks(world.desk, DATE) == ids

# ---------------------------------------------------------------- the paper file: checks, normalising, merging


@pytest.fixture
def briefed(world):
    ids = add_stories(world)
    fill(world, ids, free=("Example News",))
    finalize(world, ids, videos=["outage00", "chips00", "launch00"])
    b = make(world, ids, videos=["outage00", "chips00", "launch00"])
    return world, ids, b


def test_the_stand_in_file_passes(briefed):
    w, ids, b = briefed
    r = check.check(b, standin(b))
    assert r["ok"], json.dumps({k: v["errors"] for k, v in r["stories"].items() if v["errors"]} | {"issue": r["issue"]["errors"]})
    assert r["themes"] == {"new": 3, "preset": 0, "videos": 3, "share": 0}


def _story(p, sid):
    return next(s for s in p["stories"] if s["id"] == sid)


MUTATIONS = {
    "unknown id": (lambda b, p: p["stories"].append(dict(p["stories"][0], id="nope")), "not in the briefing"),
    "missing story": (lambda b, p: p["stories"].pop(), "missing"),
    "two leads": (lambda b, p: _story(p, p["stories"][1]["id"]).update(front="lead"), "exactly 1 lead"),
    "section out of range": (lambda b, p: [s.update(section="ai") for s in p["stories"] if not s["front"]], "section"),
    "copied words": (lambda b, p: _story(p, "outage00").update(dek="Engineers restored power at 15:00, 7 hours and 52 minutes after the fault began"), "7 or more words in a row"),
    "wrong number": (lambda b, p: _story(p, "funding00").update(dek="It raised $46 million."), "'46' is not in the source"),
    "wrong day": (lambda b, p: _story(p, "funding00").update(dek="It happened on Friday."), "'Friday'"),
    "unknown template": (lambda b, p: _story(p, "outage00")["video"]["scenes"].insert(1, {"kind": "explain2d", "template": "hologram", "data": {}, "narration": "x", "priority": "optional"}), "template \"hologram\" is not allowed"),
    "unknown part": (lambda b, p: _story(p, "outage00")["video"]["scenes"].insert(1, {"kind": "explain2d", "template": "object", "data": {"object": "chip", "highlight": ["zoneB"]}, "narration": "Look here.", "priority": "optional"}), "has no part 'zoneB'"),
    "a link": (lambda b, p: _story(p, "outage00").update(why="Read more at https://example.com/x"), "plain text only"),
    "unlicensed picture in a video": (lambda b, p: _story(p, "launch00")["video"]["scenes"].insert(1, {"kind": "image", "source": "story", "id": next(s for s in b["stories"] if s["id"] == "launch00")["images"][0]["id"], "motion": "pan_left", "narration": "Here it is.", "priority": "optional"}), "not cleared for videos"),
    "source pictures switched off": (lambda b, p: _story(p, "outage00")["video"]["scenes"].insert(1, {"kind": "image", "source": "story", "id": next(s for s in b["stories"] if s["id"] == "outage00")["images"][0]["id"], "motion": "pan_left", "narration": "Here it is.", "priority": "optional"}), "source images in videos are switched off"),
    "dim palette": (lambda b, p: _story(p, "outage00")["video"]["theme"]["recipe"]["palette"].update(ink="#333333", bg="#2a2a2a"), "contrast"),
    "repeated look": (lambda b, p: _story(p, "chips00")["video"]["theme"].update(recipe=dict(_story(p, "outage00")["video"]["theme"]["recipe"], name="Another name")), "same as story outage00"),
    "name used before": (lambda b, p: _story(p, "chips00")["video"]["theme"]["recipe"].update(name=_story(p, "outage00")["video"]["theme"]["recipe"]["name"]), "was used before"),
    "preset in a small issue": (lambda b, p: _story(p, "chips00")["video"].update(theme={"preset": b["catalogue"]["presets"][0]["id"]}), "presets: at most 0"),
    "end card not last": (lambda b, p: _story(p, "outage00")["video"]["scenes"].append({"kind": "explain2d", "template": "kinetic_type", "data": {"lines": [{"text": "More", "size": "md"}, {"text": "after", "size": "md"}]}, "narration": "And one more thing.", "priority": "optional"}), "last scene must be end_card"),
    "too long text": (lambda b, p: _story(p, "outage00").update(t="A " * 80), "the most is 120"),
}


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_every_hard_error_is_caught(briefed, name):
    w, ids, b = briefed
    p = standin(b)
    change, expect = MUTATIONS[name]
    change(b, p)
    r = check.check(b, p)
    found = r["issue"]["errors"] + [e for s in r["stories"].values() for e in s["errors"]]
    assert not r["ok"] and any(expect in e for e in found), found
    if name not in ("missing story", "two leads", "section out of range"):                  # one bad story never blocks the others
        assert sum(1 for s in r["stories"].values() if s["status"] != "needs_fix") >= len(ids) - 2


def test_normalising_fixes_only_safe_things(briefed):
    w, ids, b = briefed
    p = standin(b)
    s = _story(p, "deal00")
    s["id"] = "DEAL00"
    s["dek"] = "  Here is <b>what</b>   happened\u00a0and why it matters. "
    s["section"] = "Business"
    for st in p["stories"]:
        if not st["front"]:
            st["rank"] *= 10                                                                  # gaps
    _story(p, "robots00")["video"] = _story(p, "outage00")["video"]                          # a video the owner did not choose
    long = _story(p, "chips00")["video"]
    long["scenes"][2:2] = [{"kind": "explain2d", "template": "checklist", "data": {"items": ["One more point", "And another"]}, "narration": "word " * 80, "priority": "optional"} for _ in range(3)]
    r = check.check(b, p)
    fixed = r["paper"]
    f = _story(fixed, "deal00")
    assert f["dek"] == "Here is what happened and why it matters." and f["section"] == "business"
    assert _story(fixed, "robots00")["video"] is None
    biz = sorted(st["rank"] for st in fixed["stories"] if st["section"] == "business" and not st["front"])
    assert biz == list(range(1, len(biz) + 1)) and biz                                       # gaps renumbered 1, 2, 3 …
    assert len(_story(fixed, "chips00")["video"]["scenes"]) < len(long["scenes"])            # optional scenes dropped to fit
    assert r["ok"], [e for s in r["stories"].values() for e in s["errors"]] + r["issue"]["errors"]
    assert any("owner did not choose a video" in x for x in r["fixes"])


def test_a_fix_file_replaces_only_its_stories(briefed):
    w, ids, b = briefed
    ep.export(w.desk, w.news, CFG, DATE)
    b = ep.full_briefing(w.desk, DATE)
    p = standin(b)
    _story(p, "funding00")["dek"] = "It raised $46 million."
    rep = ep.import_files(w.desk, DATE, [("paper.json", json.dumps(p).encode())])
    assert rep["stories"]["funding00"]["status"] == "needs_fix" and rep["stories"]["outage00"]["status"] != "needs_fix"
    assert ep.publish_ok(w.desk, DATE)[0]                                                    # the rest can go
    fix = {"format": check.PAPER, "date": DATE, "briefing_sha": b["sha"], "stories": [dict(_story(p, "funding00"), dek="It raised a Series B round.")], "library_requests": [], "notes_for_editor": []}
    rep = ep.import_files(w.desk, DATE, [("fix.json", json.dumps(fix).encode())])
    assert rep["ok"] and rep["stories"]["funding00"]["status"] != "needs_fix"
    kept = json.loads(ep.state(w.desk, DATE)["paper_json"])
    assert _story(kept, "outage00")["t"] == _story(p, "outage00")["t"] and _story(kept, "funding00")["dek"] == "It raised a Series B round."
    with pytest.raises(ValueError, match="another briefing"):
        ep.import_files(w.desk, DATE, [("old.json", json.dumps(dict(fix, briefing_sha="0" * 64)).encode())])


def test_the_editors_text_and_placement_reach_the_paper(briefed):
    w, ids, b = briefed
    ep.export(w.desk, w.news, CFG, DATE)
    b = ep.full_briefing(w.desk, DATE)
    p = standin(b)
    lead = next(s for s in p["stories"] if s["front"] == "lead")
    lead["t"] = "One zone lost power and the outage spread"
    ep.import_files(w.desk, DATE, [("paper.json", json.dumps(p).encode())])
    issue = {"prime": [dict(id=i, headline="h", summary="s", source="Example News", category="Technology", link="https://x.test") for i in reversed(ids)], "cards": [], "glance": []}
    issue = ep.apply_to_issue(w.desk, DATE, issue, CFG, news=w.news)
    assert issue["editor_layout"] and issue["videos"] == ["outage00", "chips00", "launch00"]
    laid = fp.lay_out(issue)
    assert laid[0][0]["id"] == lead["id"] and laid[0][1] == "lead" and [s for _, s in laid[1:4]] == ["top"] * 3
    entry = fp.story_entry(0, laid[0][0], "lead", None)
    assert entry["t"] == "One zone lost power and the outage spread" and entry["dek"] == lead["dek"]
    q = next(x for x in b["stories"] if x["id"] == lead["id"])["quote_candidates"]
    if q:
        assert any(x["text"] in para for para in entry["body"] for x in q[:1])               # inserted by code, word for word
    by_sec = [i["id"] for i, size in laid if i["editor"]["section"] == "Technology" and size not in ("lead", "top")]
    ranks = [i["editor"]["rank"] for i, size in laid if i["editor"]["section"] == "Technology" and size not in ("lead", "top")]
    assert ranks == sorted(ranks) and by_sec
    vids = [i for i in issue["prime"] if i.get("editor_video")]
    assert sorted(i["id"] for i in vids) == ["chips00", "launch00", "outage00"] and all(i["editor_video"]["plan"]["scenes"][-1] == {"template": "end_card"} for i in vids)
    assert next(i for i in vids if i["id"] == "outage00")["editor_video"]["plan"]["scenes"][0]["template"] == "kinetic_type"
    ep.set_hold(w.desk, DATE, lead["id"], True)                                              # held: the rule-made text, and the rules' placement
    held = ep.apply_to_issue(w.desk, DATE, {"prime": [dict(id=i, headline="h") for i in ids], "cards": [], "glance": []}, CFG)
    assert not held["editor_layout"] and not next(i for i in held["prime"] if i["id"] == lead["id"]).get("editor")


def test_without_a_paper_file_the_issue_is_what_it_was(tmp_path, small_paper_media_unit_test):
    from test_publish import item, explainer_files
    base = tmp_path / "out" / "issues" / "2026-11-05"
    explainer_files(base)
    feed = {"generated_at": "2026-11-05T06:52:43Z", "prime": [item(1, video=True, headline="Acme raises $20M for robots"), item(2, picture=True), item(3)], "cards": [], "glance": []}
    conn = SimpleNamespace(execute=lambda q, a=(): SimpleNamespace(fetchone=lambda: [0]))
    pages = []
    for extra in ({}, {"videos": [], "editor_layout": False}):
        (base / "feed.json").write_text(json.dumps({**feed, **extra}))
        pub = tmp_path / f"public{len(pages)}"
        fp.publish(SimpleNamespace(user_agent="t"), "2026-11-05", conn, 3, out_root=tmp_path / "out", public_root=pub, keep=lambda *a: True, build_share=False)
        pages.append((pub / "issues/2026-11-05/issue.json").read_bytes())
    assert pages[0] == pages[1]

# ---------------------------------------------------------------- zero failures by construction


def test_a_hundred_random_briefings_all_pass(world):
    ids = add_stories(world, copies=5)
    fill(world, ids)
    rng = random.Random(7)
    hist = store.history(world.news, DATE)
    cat = catalogue()
    failures = []
    for n in range(100):
        k = rng.randint(8, 50)
        chosen = rng.sample(ids, k)
        videos = set(rng.sample(chosen, rng.randint(0, min(10, k))))
        for img in world.news.execute("SELECT id FROM story_images").fetchall():
            world.news.execute("UPDATE story_images SET license_status=? WHERE id=?", (rng.choice(["unknown", "free", "cleared"]), img[0]))
        b = bf.build(world.news, CFG, DATE, chosen, videos, cat=cat, hist=hist)
        r = check.check(b, standin(b, seed=n))
        if not r["ok"]:
            failures.append((n, r["issue"]["errors"][:2], [e for s in r["stories"].values() for e in s["errors"]][:3]))
    assert not failures, failures[:3]

# ---------------------------------------------------------------- themes


def test_novelty_contrast_and_presets(briefed):
    w, ids, b = briefed
    kit = b["catalogue"]["theme_kit"]
    rng = random.Random(3)
    base = py_recipe(rng, "Base", kit, [])
    near = dict(base, name="Near", frame=next(x for x in kit["options"]["frame"] if x != base["frame"]))
    errs, _ = check.check_recipe(near, "x", [{"date": "2026-11-20", "name": "Base", "hash": check.recipe_hash(base), "fields": check.recipe_fields(base)}], [], set())
    assert any("too close" in e for e in errs)
    far = py_recipe(rng, "Far", kit, [check.recipe_fields(base)])
    assert check.check_recipe(far, "x", [{"date": "2026-11-20", "name": "Base", "hash": check.recipe_hash(base), "fields": check.recipe_fields(base)}], [], set())[0] == []
    same = dict(base, name="Renamed")
    assert any("exactly" in e for e in check.check_recipe(same, "x", [{"date": "2026-11-20", "name": "Base", "hash": check.recipe_hash(base), "fields": check.recipe_fields(base)}], [], set())[0])
    assert check.palette_errors({"bg": "#ffffff", "ink": "#777777", "mute": "#999999", "line": "#000000", "accent": "#ff0000", "accent2": "#0000ff"})
    assert check.palette_errors({"bg": "#101010", "ink": "#f0f0f0", "mute": "#a0a0a0", "line": "#1a1a1a", "accent": "#ffb547", "accent2": "#7fb8a4"}) == ["palette: line is too close to bg to be seen (luminance difference under 0.15)"]
    big = dict(b, stories=[dict(s, video=True) for s in b["stories"]] * 1)
    p = standin(big)
    for sid in [s["id"] for s in big["stories"]][:2]:
        _story(p, sid)["video"]["theme"] = {"preset": big["catalogue"]["presets"][0]["id"]}
    r = check.check(big, p)
    errs = [e for s in r["stories"].values() for e in s["errors"]]
    assert sum("presets: at most 1" in e for e in errs) == 1                                  # 10 videos: one preset allowed, the second refused


def test_the_recipe_hash_is_the_same_in_python_and_javascript():
    from pipeline.explainer import library
    recipe = py_recipe(random.Random(1), "Copper Night Ledger", catalogue()["theme_kit"], [])
    recipe["palette"]["bg"] = recipe["palette"]["bg"].upper()
    got = library.compile_recipe(recipe)
    assert got["hash"] == check.recipe_hash(recipe) and got["id"] == "r-" + check.recipe_hash(recipe)[:10]
    assert library.compile_recipe(dict(recipe, frame="velvet"))["problems"]


def _fuzz(tmp_path, n, seed):
    from PIL import Image, ImageStat
    cli = ROOT / "pipeline" / "explainer" / "cli.cjs"
    recipes = json.loads(subprocess.run(["node", str(cli), "kitrandom", str(n), str(seed)], capture_output=True, check=True).stdout)
    assert all(check.palette_errors(r["palette"]) == [] for r in recipes)
    (tmp_path / "r.json").write_text(json.dumps(recipes))
    bad = []
    for ratio in ("9x16", "16x9"):
        page = tmp_path / f"k-{ratio}.html"
        subprocess.run(["node", str(cli), "kitmatrix", str(tmp_path / "r.json"), ratio, str(page)], check=True, capture_output=True)
        out = json.loads(subprocess.run(["node", str(cli), "overflow", str(page), ratio], capture_output=True, check=True, timeout=600).stdout)
        bad += [dict(x, ratio=ratio, recipe=recipes[x["recipe"]]) for x in out]
        shots = json.loads(subprocess.run(["node", str(cli), "shots", str(page), str(tmp_path)], capture_output=True, check=True, timeout=600).stdout)
        assert len(shots) == n
        for s in shots:
            with Image.open(s) as im:
                assert ImageStat.Stat(im.convert("L")).stddev[0] > 8, f"blank poster {s}"
    assert not bad, bad[:3]


def test_twelve_random_recipes_never_overflow_and_draw_something(tmp_path):
    _fuzz(tmp_path, 12, 1)


@pytest.mark.skipif(not os.environ.get("BOUGHT_FUZZ"), reason="npm run test:fuzz")
def test_sixty_random_recipes(tmp_path):
    _fuzz(tmp_path, int(os.environ["BOUGHT_FUZZ"]), 5000)

# ---------------------------------------------------------------- one full run with a paper file


def test_one_full_run_with_a_paper_file(world, monkeypatch, small_paper_media_unit_test):
    """finalize -> context -> Video toggle -> export -> the editor's file -> import -> cut -> voice -> render (both ratios)
    -> R2 stand-in -> publish -> the paper plays the video, with the editor's headline and placement."""
    from functools import partial
    from http.server import ThreadingHTTPServer
    import threading
    from test_explainer import Bucket, _free_port, tone
    public = world.tmp / "public"
    shutil.rmtree(public)
    shutil.copytree(ROOT / "public", public, ignore=shutil.ignore_patterns("issues", "s", "share"))
    port = _free_port()
    monkeypatch.setenv("R2_PUBLIC_URL", f"http://127.0.0.1:{port}/r2")
    ids = add_stories(world, only=("outage", "chips", "funding", "earnings", "export", "launch", "robots", "model", "deal", "satellite"))
    fill(world, ids)
    finalize(world, ids, videos=["outage00"])
    ep.export(world.desk, world.news, CFG, DATE)
    b = ep.full_briefing(world.desk, DATE)
    paper = standin(b, seed=11)
    lead = next(s for s in paper["stories"] if s["front"] == "lead")
    lead["t"] = "One zone lost power, and the outage spread"
    report = ep.import_files(world.desk, DATE, [("paper.json", json.dumps(paper).encode())])
    assert report["ok"] and ep.publish_ok(world.desk, DATE)[0]
    sources = [SimpleNamespace(name=s["source"], image_rights="use") for s in STORIES]
    cfg = replace(CFG, slots={"prime": 10, "cards": 10, "glance": 4})
    issue = fi.cut_list(world.news, cfg, DATE, ids, __import__("datetime").datetime(2026, 11, 26, 5, tzinfo=__import__("datetime").timezone.utc), sources)
    issue = ep.apply_to_issue(world.desk, DATE, issue, cfg, news=world.news)
    fi.write_feed(issue, world.tmp / "out" / "issues" / DATE / "issue.json")
    stats = fi.build_issue(world.news, cfg, DATE, issue, world.tmp / "out", speak=tone)
    assert stats["passed"] == 1 and stats["rules_plans"] == 0, stats
    row = world.news.execute("SELECT * FROM explainers WHERE article_id='outage00'").fetchone()
    assert row["plan_source"] == "editor" and row["theme"] == next(s for s in paper["stories"] if s["id"] == "outage00")["video"]["theme"]["recipe"]["name"]
    assert world.news.execute("SELECT source FROM themes_used WHERE article_id='outage00'").fetchone()[0] == "new"   # never repeated later
    bucket = Bucket(public / "r2")
    fp.publish(cfg, DATE, world.news, 10, out_root=world.tmp / "out", public_root=public, keep=lambda *a: True, build_share=True, site=f"http://127.0.0.1:{port}", media=bucket)
    page = json.loads((public / "issues" / DATE / "issue.json").read_text())
    first = page["stories"][0]
    assert first["uid"] == lead["id"] and first["sz"] == "lead" and first["t"] == "One zone lost power, and the outage spread"
    vid = next(s for s in page["stories"] if s["uid"] == "outage00")
    assert vid["video"].split("?")[0].endswith("/explainers/outage00/16x9.mp4") and f"issues/{DATE}/explainers/outage00/16x9.mp4" in bucket.puts
    sys.path.insert(0, str(ROOT))
    from serve_local import RangeHandler
    srv = ThreadingHTTPServer(("127.0.0.1", port), partial(RangeHandler, directory=str(public)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        run = subprocess.run(["node", str(HERE / "fixtures" / "explainer" / "paper_plays.cjs"), f"http://127.0.0.1:{port}/", "outage00"], capture_output=True, timeout=120)
        assert run.returncode == 0, run.stderr.decode()[-1500:]
        got = json.loads(run.stdout)
    finally:
        srv.shutdown()
    assert got["played"] >= 0.5 and (got["width"], got["height"]) == (1920, 1080) and got["errors"] == []

# ---------------------------------------------------------------- the desk, over HTTP

from test_desk import D, env, web  # noqa: E402,F401  (pytest fixtures)


def _multipart(fields: dict, files: list) -> tuple:
    boundary = "----boughttest7MA4YWxkTrZu0gW"
    out = b""
    for k, v in fields.items():
        out += f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    for name, data in files:
        out += f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: application/json\r\n\r\n'.encode() + data + b"\r\n"
    return out + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def test_the_editor_file_on_the_desk_over_http(web):
    env = web.env
    (env.tmp / "public" / "js").mkdir(exist_ok=True)
    shutil.copy(ROOT / "public" / "styles.css", env.tmp / "public" / "styles.css")
    shutil.copy(ROOT / "public" / "js" / "data.template.js", env.tmp / "public" / "js" / "data.template.js")
    web.app.cfg = lambda: CFG
    cookie = web.login()
    assert web.call("POST", "/admin/finalize", "date=" + D, cookie=cookie).status == 303
    web.app.tick()
    ids = dk.final_list(env.desk, D)
    final = web.call("GET", "/admin/final?date=" + D, cookie=cookie).text
    assert "Export is blocked" in final and "has not been fetched yet" in final              # no article text yet: export waits
    for aid in ids:
        store.save_context(env.news, aid, f"https://x.test/{aid}", b"<article><p>" + b"The company said the new plan would start soon and change how it works. " * 4 + b"</p></article>")
    assert web.call("POST", "/admin/video", f"date={D}&id={ids[0]}&on=1", cookie=cookie).status == 303
    final = web.call("GET", "/admin/final?date=" + D, cookie=cookie).text
    assert f"1 of at most {CFG.funnel_video_count} stories get a video" in final and "Export bundle" in final and "Publish these" not in final
    r = web.call("POST", "/admin/export", f"date={D}&parts=1", cookie=cookie)
    assert r.status == 303 and "m=Exported" in r.headers["Location"]
    z = http_get_bytes(web, f"/admin/editorial/file?date={D}&name=zip", cookie)
    assert z[:2] == b"PK" and "check_paper.py" in zipfile.ZipFile(io.BytesIO(z)).namelist()
    b = ep.full_briefing(env.desk, D)
    paper = standin(b, seed=3)
    body, ctype = _multipart({"date": D}, [("paper.json", json.dumps(paper).encode())])
    r = web.call("POST", "/admin/import", body, cookie=cookie, ctype=ctype)
    assert r.status == 303 and "m=Checked" in r.headers["Location"], r.headers["Location"]
    page = web.call("GET", f"/admin/import?date={D}", cookie=cookie).text
    assert page.count('class="pill ok"') + page.count('class="pill warn"') >= len(ids) and "rps" in page          # statuses and the recipe poster
    assert paper["stories"][0]["t"] in page
    assert web.call("POST", "/admin/import/hold", f"date={D}&id={ids[1]}&on=1", cookie=cookie).status == 303
    assert "held: rule-made text" in web.call("GET", f"/admin/import?date={D}", cookie=cookie).text
    bad = json.loads(json.dumps(paper))
    bad["briefing_sha"] = "0" * 64
    body, ctype = _multipart({"date": D}, [("old.json", json.dumps(bad).encode())])
    assert "another+briefing" in web.call("POST", "/admin/import", body, cookie=cookie, ctype=ctype).headers["Location"].replace("%20", "+")
    for path in ("/admin/library-requests", "/admin/entities", f"/admin/context?date={D}"):
        assert web.call("GET", path, cookie=cookie).status == 200, path
    assert "Publish these" in web.call("GET", "/admin/final?date=" + D, cookie=cookie).text   # an imported file opens Publish
    assert web.call("POST", "/admin/publish", "date=" + D, cookie=cookie).status == 303
    assert dk.stage(env.desk, D) == "building"


def http_get_bytes(web, path, cookie):
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", web.port, timeout=10)
    c.request("GET", path, headers={"Cookie": cookie})
    r = c.getresponse()
    data = r.read()
    c.close()
    assert r.status == 200, (r.status, data[:200])
    return data
