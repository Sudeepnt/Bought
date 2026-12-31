"""The unattended production on the server: the hand-in, checks, resuming, the film studio, timings and the private run."""
import io
import json
import os
import shutil
import sqlite3
import subprocess
import tarfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from pipeline import daily_prepare as prep, daily_release, db, desk as dk, roundup_selection
from pipeline.config import Config
from pipeline.production import align_words, editor as ed, films, handin, panel, rehearsal, studio, switch, timing, worker

T0 = datetime(2026, 12, 30, 7, 10, tzinfo=timezone.utc)
CATS = ["AI", "Technology", "Business", "Founders", "Launches", "Geopolitics"]


# ------------------------------------------------------------------ timings

def events(*rows):
    out = []
    for at, process, event, group, name, *rest in rows:
        out.append(dict(at=timing.iso(T0 + timedelta(minutes=at)), process=process, pid=10**9, event=event, group=group, name=name, **(dict(run=rest[0]) if rest else {})))
    return out


def test_timing_separates_work_from_queue_and_names_what_overlapped():
    r = timing.report(events(
        (0, "a", "start", "scraping", "collect", "1"), (10, "a", "done", "scraping", "collect", "1"),
        (10, "b", "queued", "writing", "one"), (12, "b", "start", "writing", "one", "2"), (30, "b", "done", "writing", "one", "2"),
        (20, "b", "queued", "rendering", "geo"), (25, "b", "start", "rendering", "geo", "3"), (55, "b", "done", "rendering", "geo", "3"),
        (30, "b", "milestone", "milestone", "all_articles")), T0 + timedelta(hours=2))
    stage = {s["group"]: s for s in r["stages"]}
    assert [stage[g]["active_s"] for g in ("scraping", "writing", "rendering")] == [600, 1080, 1800]
    assert stage["writing"]["queue_s"] == 120 and stage["rendering"]["queue_s"] == 300
    assert r["overlaps"] == [dict(a="Writing articles (Codex)", b="Rendering films", seconds=300)]
    assert r["elapsed_s"] == 3300 and r["idle_s"] == 120
    assert r["milestones"]["all_articles"].startswith("2026-12-30T07:40")


def test_a_killed_step_counts_until_its_last_sign_of_life_then_as_queue():
    r = timing.report(events((0, "a", "start", "rendering", "geo", "1"), (5, "a", "queued", "listen", "x"),
                             (30, "b", "start", "rendering", "geo", "2"), (40, "b", "done", "rendering", "geo", "2")), T0 + timedelta(hours=9))
    s = r["stages"][0]
    assert (s["active_s"], s["queue_s"], s["interrupted"], s["running"]) == (900, 1500, 1, False)


def test_encoding_inside_the_release_checks_is_not_counted_twice():
    r = timing.report(events((0, "a", "start", "validation", "v", "1"), (2, "a", "start", "encoding", "e", "2"), (9, "a", "done", "encoding", "e", "2"),
                             (10, "a", "done", "validation", "v", "1")), T0 + timedelta(hours=1))
    assert {s["group"]: s["active_s"] for s in r["stages"]} == dict(encoding=420, validation=180) and r["overlaps"] == [] and r["idle_s"] == 0


def test_a_torn_last_line_and_a_repeated_milestone_do_no_harm(tmp_path):
    log = timing.Log(tmp_path)
    log.milestone("ready")
    first = timing.read(tmp_path)[0]["at"]
    log.milestone("ready")
    with pytest.raises(ZeroDivisionError), log.stage("listen", "x"):
        1 / 0
    with (tmp_path / timing.NAME).open("a") as f:
        f.write('{"at": "2026')
    rows = timing.read(tmp_path)
    assert [r["event"] for r in rows] == ["milestone", "start", "failed"] and rows[0]["at"] == first


# ------------------------------------------------------------------ what the text may not get away with

def pick(n, **change):
    film = ("geopolitics", "technology", "business", "none")[min(3, n // 12)]
    return dict(dict(id=f"a{n:03}", section=CATS[n % 6], film=film, kind=ed.PRIMARY.get(film, "none"),
                     reason="The report names one company and says exactly what it did today."), **change)


def test_the_list_puts_film_stories_first_and_spares_replace_rejected_ones():
    rows = [pick(n) for n in range(66)]
    paper = ed.compose(rows, set())
    assert len(paper["ranked_ids"]) == 50 and set(paper["ranked_ids"][:30]) == {i for f in paper["films"].values() for i in f}
    again = ed.compose(rows, {"a000", "a040"})
    assert not {"a000", "a040"} & set(again["ranked_ids"]) and again["films"]["geopolitics"] == [f"a{n:03}" for n in range(1, 11)]
    videos = [dict(bucket=f, chapters=[dict(id=i) for i in ids], selection_review=[dict(id=i, kind=again["stories"][i]["kind"], source_url="https://x", reason=again["stories"][i]["reason"]) for i in ids])
              for f, ids in again["films"].items()]
    roundup_selection.require_selection("2026-12-31", videos, [dict(id=i, source_url="https://x") for i in again["ranked_ids"]])
    text = [again["stories"][i]["section"] for i in again["ranked_ids"][30:]]
    assert set(text) == set(CATS) and text.count(text[0]) > 1        # the lead story leaves another one in its section


def test_a_list_without_enough_fitting_stories_is_refused():
    with pytest.raises(ed.Rejected, match="business film"):
        ed.compose([pick(n) for n in range(66)], {f"a{n:03}" for n in range(24, 27)})
    with pytest.raises(ed.Rejected, match="Founders"):
        ed.compose([pick(n, **({"section": "AI"} if n % 6 == 3 else {})) for n in range(66)], set())
    pool = [dict(id=f"a{n:03}") for n in range(66)]
    assert len(ed.check_selection([pick(n) for n in range(66)], pool)) == 66
    for row, why in [(pick(1), "twice"), (pick(2, id="invented"), "not among"), (pick(65, section="Sports"), "section"), (dict(id="a065"), "section is missing"), ("a065", "needs an id"),
                     (pick(24, id="a065", kind="supporting_technology"), "does not fit"), (pick(0, id="a065", reason="Good story."), "8 words")]:
        with pytest.raises(ed.Rejected, match=why):
            ed.check_selection([pick(n) for n in range(65)] + [row], pool)


STORY = dict(id="a1", title="Acme sells 1,200 pumps", published="2026-12-30T05:00:00Z", text="Acme said it sold 1,200 pumps in March for $3.50 each. The company described twelve new shops that will open across the northern region before the end of summer.")


def article(**change):
    body = ["Acme says buyers took every pump it had in the spring, and the firm now wants to reach towns it has never served. " * 3,
            "The firm has not said who will run those places or how many people it will hire, and nobody else has confirmed the numbers. " * 3]
    return dict(dict(id="a1", title="Acme sells 1,200 pumps and plans new shops", subject="Acme", dek="Acme sold 1,200 pumps in March.", body=body,
                     why="Farmers in the north would no longer drive for hours to replace a broken pump.", geography="Global · Farming", figure="1,200", figure_context="Pumps Acme sold in March."), **change)


def test_a_true_article_passes_and_keeps_its_number():
    d = ed.check_article(article(), STORY)
    assert d["figure"] == dict(value="1,200", context="Pumps Acme sold in March.") and d["article"]["references"] == []


def test_article_and_film_cannot_infer_a_dollar_prefix_from_an_aggregator_or_geography():
    story = dict(STORY, title="Acme sells pumps for A$3.50", source="Australia")
    with pytest.raises(ed.Rejected, match="dollar label"):
        ed.check_article(article(dek="Acme priced its pumps at A$3.50."), story)
    with pytest.raises(ed.Rejected, match="dollar label"):
        ed.check_article(article(figure_context="Pumps costing US$3.50."), story)
    good = ed.check_article(article(dek="Acme priced its pumps at $3.50."), story)
    line = dict(id="a1", text="Acme wants to open new shops so farmers can buy a replacement pump nearby, saving them a long drive to the nearest town.",
                fact="A$3.50 per pump", caveat="Price according to the company")
    with pytest.raises(ed.Rejected, match="dollar label"):
        ed.check_film([line], [(story, good)])


@pytest.mark.parametrize("change,why", [
    (dict(dek="Acme sold 1,300 pumps in March."), "1300"), (dict(subject="Bolt"), "copied exactly"), (dict(body=["Short."]), "Full article"),
    (dict(why=" "), "Why it matters"), (dict(title="Акме sells pumps in many towns"), "plain English"), (dict(geography=""), "geography"),
    (dict(why="The company described twelve new shops that will open across the northern region before the end of summer."), "word for word")])
def test_an_article_with_an_invented_number_or_copied_text_is_sent_back(change, why):
    with pytest.raises(ed.Rejected, match=why):
        ed.check_article(article(**change), STORY)


def test_a_film_line_cannot_add_a_number_or_an_unknown_country():
    pair = [(STORY, ed.check_article(article(), STORY))]
    row = dict(id="a1", text="Acme sold 1,200 pumps in March and wants to open more shops in the north of Germany. Farmers there may soon replace a broken pump without a long drive.",
               fact="1,200 pumps sold in March", caveat="By the company's own count", countries=["deu", "XXX"], country_words=["germany", ""])
    assert ed.check_film([row], pair)[0]["country_words"] == {"DEU": ["germany"]}
    with pytest.raises(ed.Rejected, match="not in the article: 9"):
        ed.check_film([dict(row, fact="9 new shops")], pair)


# ------------------------------------------------------------------ narration and captions

def test_only_overlong_pauses_are_shortened():
    assert align_words.cuts([(0.0, 0.5), (2.0, 2.7), (4.0, 5.5), (9.6, 10.0)], 10.0) == [(0.0, 0.35), (4.15, 5.35), (9.75, 10.0)]
    assert align_words.silences([0, 0, 9, 9, 0], 0.5, 5) == [(0.0, 1.0), (2.0, 2.5)]


def test_captions_keep_the_script_and_only_borrow_the_times():
    heard = [("Sangricks", 0.1, 0.5), ("raised", 0.6, 0.9), ("36", 1.0, 1.4), ("million", 1.5, 1.9), ("dollars.", 2.0, 2.4)]
    words, share, longest = align_words.match("Sangrix raised 36 million dollars.", heard, 2.6)
    assert [w["word"] for w in words] == ["Sangrix", "raised", "36", "million", "dollars."]
    assert words[0]["end"] == 0.6 and words[2]["start"] == 1.0 and share == 0.8 and longest == 1
    assert align_words.match("Entirely other words here", heard, 2.6)[1:] == (0.0, 4)


# ------------------------------------------------------------------ the film studio

@pytest.fixture
def mac(tmp_path):
    root = tmp_path / "Users/me/Desktop/My films/studio"
    (root / "engine").mkdir(parents=True)
    (root / "engine/themes.json").write_text(json.dumps([dict(id=i, name=i) for i in ["ION", "ALLOY", "HOLO", "T1", "T2", "T3", "B2", "B3", "B4", "B6"]]))
    outside = tmp_path / "Users/me/Desktop/atlas.bin"
    outside.write_bytes(b"\x00\xff" * 50)
    (root / "render.cjs").write_text(f"const a='{outside}', here='{root}/engine';")
    (root / ".env").write_text("KEY=secret")
    (root / "node_modules").mkdir()
    (root / "node_modules/x.js").write_text("x")
    voice = tmp_path / "voice.wav"
    voice.write_bytes(b"RIFF" + b"\x01" * 200)
    def pack(version="v1"):
        out = tmp_path / f"{version}.tar.gz"
        studio.pack(root, out, version, ["node", "render.cjs", "{category}"], "final.mp4", ["python3", "voice.py", "{jobs}"], voice, [outside])
        return out
    return root, outside, pack


def test_the_studio_moves_once_checked_and_with_its_mac_paths_rewritten(mac, tmp_path):
    root, outside, pack = mac
    final, kit = studio.install(pack(), tmp_path / "server")
    assert kit["themes"] == dict(geopolitics=["ION", "ALLOY", "HOLO"], technology=["T1", "T2", "T3"], business=["B2", "B3", "B4"])   # B6 was turned down
    assert ".env" not in kit["files"] and not any("node_modules" in n for n in kit["files"])
    assert studio.current(tmp_path / "server") == final.resolve() and studio.verify(final)
    work = studio.workspace(final, kit, tmp_path / "film")
    text = (work / "render.cjs").read_text()
    assert "Desktop" not in text and f"here='{work}/engine'" in text
    assert Path(text.split("'")[1]).read_bytes() == outside.read_bytes()
    (work / "render.cjs").write_text("changed by a film")                          # a film cannot change the approved version
    assert studio.verify(final)


def test_a_changed_or_unsafe_studio_is_refused(mac, tmp_path):
    root, _, pack = mac
    final, _ = studio.install(pack(), tmp_path / "server")
    (root / "render.cjs").write_text("other")
    with pytest.raises(ValueError, match="new version"):
        studio.install(pack(), tmp_path / "server")
    assert studio.install(pack("v2"), tmp_path / "server")[1]["version"] == "v2" and (final / "render.cjs").exists()
    (final / "render.cjs").chmod(0o644)
    (final / "render.cjs").write_text("tampered")
    with pytest.raises(ValueError, match="changed: render.cjs"):
        studio.verify(final)
    evil = tmp_path / "evil.tar.gz"
    with tarfile.open(evil, "w:gz") as tar:
        info = tarfile.TarInfo("../../escape")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(ValueError, match="unsafe path"):
        studio.install(evil, tmp_path / "server")
    with pytest.raises(studio.StudioMissing):
        studio.current(tmp_path / "nowhere")


def test_the_port_replaces_mac_chromium_metal_and_the_apple_encoder(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    fake = tmp_path / "node_modules/playwright-core"
    fake.mkdir(parents=True)
    (fake / "index.js").write_text("exports.chromium = { launch: async (o) => o };")
    (tmp_path / "r.cjs").write_text("""
const { chromium } = require('playwright'), cp = require('child_process');
chromium.launch({ executablePath: '/Users/me/Chromium.app/Contents/MacOS/Chromium', channel: 'chrome', headless: false, args: ['--use-angle=metal', '--hide-scrollbars'] }).then((o) => {
  const e = cp.spawnSync('/opt/homebrew/bin/echo', ['-c:v', 'h264_videotoolbox'], { encoding: 'utf8' });
  console.log(JSON.stringify({ o, e: e.stdout.trim() })); });""")
    port = films.ROOT / "pipeline/production/linux_port.cjs"
    out = subprocess.run(["node", "--require", port, "r.cjs"], cwd=tmp_path, capture_output=True, text=True, check=True, env=dict(PATH=os.environ["PATH"])).stdout
    got = json.loads(out)
    assert got["o"]["headless"] is True and "executablePath" not in got["o"] and "channel" not in got["o"]
    assert "--use-angle=metal" not in got["o"]["args"] and {"--hide-scrollbars", "--use-angle=swiftshader"} <= set(got["o"]["args"])
    assert got["e"] == "-c:v libx264 -preset veryfast -crf 16"


def movie(path, picture, seconds=1, sound=True, size="1440x2560"):
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{picture}s={size}:r=24:d={seconds}"]
    if sound:
        cmd += ["-f", "lavfi", "-i", f"sine=r=48000:d={seconds}", "-c:a", "aac"]
    subprocess.run(cmd + ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_a_blank_silent_small_or_short_film_is_refused(tmp_path):
    films.check_film(movie(tmp_path / "ok.mp4", "testsrc2="), 1)
    for name, args, seconds, why in [("blank", dict(picture="color=black:"), 1, "blank"), ("silent", dict(picture="testsrc2=", sound=False), 1, "sound"),
                                     ("small", dict(picture="testsrc2=", size="720x1280"), 1, "1440x2560"), ("short", dict(picture="testsrc2="), 3, "lasts|sync")]:
        with pytest.raises(ValueError, match=why):
            films.check_film(movie(tmp_path / f"{name}.mp4", **args), seconds)


# ------------------------------------------------------------------ a whole edition: Codex's text, and stand-ins for the media tools

class Codex:
    """Answers a brief like Codex would, from the brief alone."""

    def __init__(self, day):
        self.day, self.wrote = day, []

    def choose(self):
        reports = handin.brief(self.day)["reports"]
        return handin.hand_in(self.day, dict(choice=[pick(n, id=r["id"]) for n, r in enumerate(reports[:66])]))

    def articles(self, ids=None, **change):
        reports = handin.brief(self.day)["reports"]
        rows = [dict(self.article(r), **change) for r in reports if ids is None or r["id"] in ids]
        self.wrote += [r["id"] for r in rows]
        return handin.hand_in(self.day, dict(articles=rows, reviewed_by="Codex"))

    def scripts(self):
        films_ = handin.brief(self.day)["films"]
        return handin.hand_in(self.day, dict(films={film: [self.line(r["id"]) for r in rows] for film, rows in films_.items()}))

    def everything(self):
        assert self.choose()["accepted"] == ["choice"]
        self.articles()
        assert self.scripts()["needed"] == {}

    def article(self, r):
        name = r["title"].split()[0]
        return dict(article(), id=r["id"], title=f"{name} opens a new line for local buyers", subject=name, dek=f"{name} has {name[1:]} units ready.",
                    figure=name[1:], figure_context=f"Units {name} has ready.")

    def line(self, uid):
        return dict(id=uid, text=" ".join(["Local buyers can order it now and a second group follows later"] * 3), fact="One firm opens its doors", caveat="By its own count so far")


@pytest.fixture
def newsroom(tmp_path, monkeypatch, request):
    for key, folder in [("BOUGHT_DATA", "data"), ("BOUGHT_OUT", "out"), ("BOUGHT_PUBLIC", "public")]:
        monkeypatch.setenv(key, str(tmp_path / folder))
    news, desk, now = db.connect(dk.data_dir() / "news.db"), dk.connect(), datetime.now(timezone.utc)
    dk.save_settings(desk, dict(publish_time="08:55", publish_zone="NZ-CHAT", engine_mode=getattr(request, "param", "shadow")))
    films.write(switch.path(), dict(on=True))                 # this server makes the edition
    monkeypatch.setattr(prep.engine.flow if hasattr(prep.engine, "flow") else prep.engine, "usable_picture", lambda *a, **k: True)
    published = (now - timedelta(minutes=30)).isoformat()
    for n in range(90):
        news.execute("INSERT INTO articles (id,canonical_url,source,category,source_weight,title,summary,published_at,fetched_at,score) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (f"a{n:03}", f"https://source.test/report/{n}", "Source", CATS[n % 6], 5, f"F{100 + n} announces something new", "Summary.", published, published, 200 - n))

    class Fetcher:
        def __init__(self, cfg): pass
        def close(self): pass
        def page(self, url, max_bytes=0):
            n = 100 + int(url.rsplit("/", 1)[1])
            return (f'<meta property="article:published_time" content="{published}"><article><p>' + " ".join(f"F{n} x{n}q{i} has {n} units ready w{n * 7 + i}z." for i in range(40)) + "</p></article>").encode()

    monkeypatch.setattr(prep, "load_config", lambda: Config())
    monkeypatch.setattr(prep.sourcelist, "effective", lambda desk: [])
    monkeypatch.setattr(prep.funnel, "intake", lambda *a, **k: {"ingest": {"Source": {"seen": 90, "new": 90, "error": None}}})
    monkeypatch.setattr(prep, "LiveFetcher", Fetcher)
    monkeypatch.setattr(prep.source_pool.report_overlap.EventCheck, "match", lambda self, a, b: None)
    kit = dict(version="v1", voice=["v"], files={"voice/reference.wav": "x"}, themes=dict(geopolitics=list("ABCDE"), technology=list("FGHIJ"), business=list("KLMNO")))
    monkeypatch.setattr(worker.Edition, "open_kit", lambda self: (tmp_path, kit))
    made = []

    def speak(self, rows):
        made.append(("voice", self.film))
        for _, _, raw, _, _ in self.unspoken(rows):
            films.write(raw, 1)

    def time_words(self, rows):
        for _, text, _, _, out in self.untimed(rows):
            films.write(out, dict(status="passed", script=text))

    def render(self, issue, rows, plan):
        made.append(("film", self.film))
        assert len(plan["stories"]) == 50
        stories = {s["id"]: s for s in plan["stories"]}
        key, chunks = self.key(issue, rows, stories), [dict(slug="intro")] + [dict(id=r["id"], title=stories[r["id"]]["title"], world_id=w) for r, w in zip(rows, self.worlds(issue))]
        films.write(self.dir / "t.json", dict(duration=1, chunks=chunks))
        films.write(self.dir / "v.mp4", 1)
        films.write(self.dir / "film.json", dict(key=key, video=str(self.dir / "v.mp4"), timeline=str(self.dir / "t.json")))

    for name, fn in (("speak", speak), ("time_words", time_words), ("render", render)):
        monkeypatch.setattr(films.Film, name, fn)
    from pipeline import review_edition
    monkeypatch.setattr(review_edition, "build_listen", lambda stories, feed, dest, cache: made.append(("listen", len(stories))) or (None, dict(duration_s=1, chapters=stories)))

    def build(plan, grouped):
        review_edition.validate(json.loads(Path(plan).read_text()))
        films.write(grouped / "issues" / day / "issue.json", dict(issue=day))

    def stage(date, *, grouped_root):
        films.write(daily_release.root_for(date) / "edition-ready.json", dict(issue=date, state="ready"))
    monkeypatch.setattr(review_edition, "build", build)
    monkeypatch.setattr(prep.daily_release, "prepare", stage)
    day = prep.target_date(now, dk.get_settings(desk))
    if day < "2026-12-31":                                                            # before the strict dates began
        monkeypatch.setattr(prep, "STRICT_FROM", day)
        monkeypatch.setattr(worker, "STRICT_FROM", day)
        monkeypatch.setattr(prep.source_pool, "in_window", lambda *a: True)
    monkeypatch.setattr(worker, "BACKOFF", (0.01, 0.02))
    monkeypatch.setattr(prep, "print", lambda *a, **k: None, raising=False)
    go = lambda **kw: worker.run(day, **{**dict(cpu=lambda: None, say=lambda *a, **k: None), **kw})
    prep.run(day)
    return day, Codex(day), made, go


def test_the_server_waits_for_the_text_then_finishes_and_keeps_every_gate(newsroom):
    day, codex, made, go = newsroom
    state = go()
    assert state["status"] == "needs_text" and "choice of stories" in state["detail"] and made == []
    codex.choose()
    assert "50 articles" in go()["detail"]
    codex.articles()
    state = go()                                                                      # Listen does not wait for the film scripts
    assert "geopolitics and technology and business films" in state["detail"] and made == [("listen", 50)]
    assert not daily_release.pending(day)
    codex.scripts()
    assert go()["status"] == "ready"
    base = daily_release.root_for(day)
    plan = json.loads((base / "editorial-plan.json").read_text())
    ids = [s["id"] for s in plan["stories"]]
    assert len(set(ids)) == 50 and dk.final_list(dk.connect(), day) == ids and len(plan["front_figures"]) == 5 and plan["reviewed_by"] == "Codex"
    assert sorted(made) == sorted([("voice", f) for f in ed.FILMS] + [("film", f) for f in ed.FILMS] + [("listen", 50)])
    r = timing.report(timing.read(base))
    assert {"first_15_articles", "all_articles", "ready"} <= set(r["milestones"])
    stages = {s["group"]: s for s in r["stages"]}
    assert {"scraping", "source_review", "writing", "film_scripts", "narration", "rendering", "listen", "validation"} <= set(stages)
    assert not any(s["running"] or s["interrupted"] for s in stages.values())
    assert go()["status"] == "ready" and len(made) == 7                               # nothing is made twice
    html = panel.card(day)
    assert "First 15 articles" in html and "Rendering films" in html and "Ready to release" in html
    with pytest.raises(SystemExit, match="already complete"):
        handin.hand_in(day, dict(unusable=[ids[0]]))


def test_text_may_come_in_one_go_or_in_parts_and_films_start_early(newsroom):
    day, codex, made, go = newsroom
    codex.choose()
    first = worker.Edition(day)
    first.steps()
    codex.articles(first.paper["films"]["business"])
    codex.scripts()
    state = go()
    assert made == [("voice", "business"), ("film", "business")] and state["progress"]["articles"] == 10
    codex.articles()
    codex.scripts()
    assert go()["status"] == "ready" and len(codex.wrote) == 50 and made.count(("film", "business")) == 1


def test_only_good_articles_are_taken_and_the_rest_come_back_with_the_reason(newsroom):
    day, codex, made, go = newsroom
    codex.choose()
    ids = handin.brief(day)["needed"]["articles"]
    got = codex.articles(ids[:2], dek="It cost 98765 dollars.")
    assert got["accepted"] == [] and "98765" in got["refused"][ids[0]] and len(got["needed"]["articles"]) == 50
    row = codex.article(next(r for r in handin.brief(day)["reports"] if r["id"] == ids[0]))
    assert "reviewed_by" in handin.hand_in(day, dict(articles=[row]))["refused"]["articles"]
    got = handin.hand_in(day, dict(articles=[row, dict(id="nobody"), "x", dict(row, id=ids[1], body="text")], reviewed_by="Codex"))
    assert got["accepted"] == [ids[0]] and len(got["refused"]) == 3
    assert "first" in handin.hand_in(day, dict(films=dict(business=[])))["refused"]["business film"]
    with pytest.raises(SystemExit, match="one JSON object"):
        handin.hand_in(day, dict(article=[]))


def test_an_unusable_report_gives_way_to_a_spare(newsroom):
    day, codex, made, go = newsroom
    codex.choose()
    go()
    bad = handin.brief(day)["needed"]["articles"][0]
    assert bad not in handin.hand_in(day, dict(unusable=[bad]))["needed"]["articles"]
    go()
    codex.articles()
    codex.scripts()
    assert go()["status"] == "ready"
    ids = dk.final_list(dk.connect(), day)
    assert bad not in ids and len(set(ids)) == 50


def test_a_killed_run_continues_where_it_stopped(newsroom, monkeypatch):
    day, codex, made, go = newsroom
    codex.everything()

    class PowerCut(BaseException):
        pass

    def cut():
        if ("film", "geopolitics") in made:
            raise PowerCut
    with pytest.raises(PowerCut):
        go(cpu=cut)
    assert len(made) < 7
    assert go()["status"] == "ready" and len(made) == len(set(made)) == 7


def test_without_the_studio_listen_is_still_made(newsroom, monkeypatch):
    day, codex, made, go = newsroom
    def missing(self):
        raise studio.StudioMissing("The approved film studio is not installed on this server.")
    kept = worker.Edition.open_kit
    monkeypatch.setattr(worker.Edition, "open_kit", missing)
    codex.everything()
    state = go()
    assert state["status"] == "needs_access" and "studio is not installed" in state["detail"] and made == [("listen", 50)]
    monkeypatch.setattr(worker.Edition, "open_kit", kept)
    assert go()["status"] == "ready"


def test_a_low_cpu_allowance_holds_back_only_the_heavy_work(newsroom):
    day, codex, made, go = newsroom
    codex.everything()
    state = go(cpu=lambda: "the server's CPU allowance is low")
    assert state["status"] == "waiting" and state["progress"]["articles"] == 50 and made == []


def test_codex_may_not_exchange_a_list_the_owner_chose(newsroom):
    day, codex, made, go = newsroom
    base, was = daily_release.root_for(day), dk.final_list(dk.connect(), day)
    (base / "intake-selection.json").unlink()
    outsider = [i for i in json.loads((base / "candidate-check.json").read_text())["dated_candidate_ids"] if i not in was][0]
    now = datetime.now(timezone.utc)
    with pytest.raises(ValueError, match="owner chose"):
        prep.choose_selection(day, was[:49] + [outsider], now)
    with pytest.raises(ValueError, match="at least 50"):
        prep.choose_selection(day, was[:49], now)
    assert prep.choose_selection(day, was[::-1], now) and dk.final_list(dk.connect(), day) == was[::-1]


def test_an_owner_hold_stops_the_worker(newsroom):
    day, codex, made, go = newsroom
    dk.set_issue(dk.connect(), day, held=1)
    codex.everything()
    assert go()["status"] == "held" and made == []


# ------------------------------------------------------------------ the private run and the switch

def test_the_private_copy_has_no_readers_no_keys_and_no_copy_of_the_edition(tmp_path, monkeypatch):
    for key, folder in [("BOUGHT_DATA", "data"), ("BOUGHT_OUT", "out"), ("BOUGHT_PUBLIC", "public")]:
        monkeypatch.setenv(key, str(tmp_path / folder))
    desk = dk.connect()
    db.connect(dk.data_dir() / "news.db")
    desk.execute("INSERT INTO subscribers (email,status,token,created_at) VALUES ('reader@example.test','confirmed','t','x')")
    ask = rehearsal.request(at_once=True)
    dk.set_issue(desk, ask["issue"], state="finalized", list="[]")
    dk.set_issue(desk, "2026-12-01", state="live", list='["old"]')
    films.write(dk.public_dir() / "issues/2026-12-01/issue.json", dict(stories=[]))
    home = rehearsal.make_copy(ask)
    copy = sqlite3.connect(home / "data/desk.db")
    assert copy.execute("SELECT COUNT(*) FROM subscribers").fetchone()[0] == 0 and [r[0] for r in copy.execute("SELECT date FROM issues")] == ["2026-12-01"]
    assert b"reader@example.test" not in (home / "data/desk.db").read_bytes()
    assert desk.execute("SELECT COUNT(*) FROM subscribers").fetchone()[0] == 1
    env = rehearsal.private_env(home, dict(PATH="p", BOUGHT_SMTP_PASS="s", R2_SECRET_ACCESS_KEY="s", CRON_SECRET="s", BOUGHT_ADMIN_PASSWORD="s", BOUGHT_FW_PYTHON="f", OPENAI_API_KEY="k"))
    assert set(env) == {"PATH", "BOUGHT_FW_PYTHON", "BOUGHT_DATA", "BOUGHT_OUT", "BOUGHT_PUBLIC", "BOUGHT_REHEARSAL"}
    assert env["BOUGHT_PUBLIC"] == str(home / "public")
    with pytest.raises(SystemExit, match="already going"):
        rehearsal.request()


def test_a_private_run_starts_at_the_real_hour():
    settings = {**dk.DEFAULTS, "publish_time": "08:55", "publish_zone": "NZ-CHAT"}
    assert rehearsal.next_start(datetime(2026, 12, 30, 14, tzinfo=timezone.utc), settings) == ("2027-01-01", datetime(2026, 12, 31, 7, 10, tzinfo=timezone.utc))
    assert rehearsal.next_start(datetime(2026, 12, 31, 7, 12, tzinfo=timezone.utc), settings)[0] == "2027-01-01"


@pytest.mark.parametrize("hours,passed,status", [(8, True, "passed"), (10, True, "late"), (2, False, "failed")])
def test_a_private_run_counts_only_when_complete_and_in_time(tmp_path, monkeypatch, hours, passed, status):
    monkeypatch.setenv("BOUGHT_DATA", str(tmp_path))
    now = datetime.now(timezone.utc)
    home = tmp_path / "home"
    films.write(home / "result.json", dict(passed=passed, wrong=[], at=dk.stamp(now), checks=dict(unit="bought-production.service")))
    (home / "copied").touch()
    films.write(rehearsal.request_file(), dict(id="r", issue="2026-12-31", status="running", start_at=dk.stamp(now - timedelta(hours=hours)), home=str(home)))
    monkeypatch.setattr(rehearsal.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0))
    assert rehearsal.advance()["status"] == status and (tmp_path / "rehearsal-passed.json").exists() == (status == "passed")
    assert rehearsal.advance() is None


def test_the_server_takes_over_only_after_a_passed_private_run(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_DATA", str(tmp_path))
    assert not switch.on()
    with pytest.raises(SystemExit, match="no full private run"):
        switch.turn_on()
    films.write(tmp_path / "rehearsal-passed.json", dict(id="x"))
    switch.turn_on()
    assert switch.on()
    switch.turn_off()
    assert not switch.on()


def test_verification_reads_the_files_not_the_status(tmp_path, monkeypatch):
    for key, folder in [("BOUGHT_DATA", "data"), ("BOUGHT_OUT", "out"), ("BOUGHT_PUBLIC", "public")]:
        monkeypatch.setenv(key, str(tmp_path / folder))
    base = daily_release.root_for("2026-12-31")
    films.write(base / "ready-public/issues/2026-12-31/issue.json", dict(stories=[], videos=[]))
    films.write(base / "edition-ready.json", dict(issue="2026-12-31", state="ready", files={"issues/2026-12-31/issue.json": "wrong"}))
    wrong = " ".join(rehearsal.verify("2026-12-31")[1])
    assert all(x in wrong for x in ("differ from the manifest", "fewer than 50", "three films", "server's own timer"))


@pytest.mark.parametrize("newsroom", ["on"], indirect=True)
def test_with_the_algorithm_on_codex_writes_its_choice_and_spares_only_fill_gaps(newsroom):
    day, codex, made, go = newsroom
    was = dk.final_list(dk.connect(), day)
    asked = handin.brief(day)
    spares = {r["id"] for r in asked["reports"] if r["spare"]}
    assert len(asked["reports"]) == 65 and len(spares) == 15 and [r["id"] for r in asked["reports"]][:50] == was and "at least 4" in asked["note"]
    rows = [pick(n, id=r["id"]) for n, r in enumerate(asked["reports"])]
    left_out = handin.hand_in(day, dict(choice=rows[1:]))["refused"]["choice"]
    assert was[0] in left_out and "algorithm" in left_out
    bad = was[7]
    got = handin.hand_in(day, dict(unusable=[bad]))
    again = handin.brief(day)["reports"]
    assert got["accepted"] == [f"unusable {bad}"] and len(again) == 65 and bad not in {r["id"] for r in again}      # the next best report moves up
    codex.everything()
    assert go()["status"] == "ready"
    paper = dk.final_list(dk.connect(), day)
    assert len(set(paper)) == 50 and bad not in paper and set(was) - {bad} <= set(paper) and len(set(paper) & spares) == 1


def test_every_section_keeps_its_minimum_when_the_algorithm_asks_for_it():
    rows = [pick(n, **({"section": "AI"} if n % 6 == 3 and n > 20 else {})) for n in range(66)]
    rows[45]["section"] = "Founders"
    count = lambda paper: sum(r["section"] == "Founders" for r in paper["stories"].values())
    assert count(ed.compose(rows, set())) == count(ed.compose(rows, set(), least=4)) == 4
    with pytest.raises(ed.Rejected, match="at least 6"):
        ed.compose(rows, set(), least=6)


def test_until_it_is_switched_on_the_paper_is_prepared_as_before(newsroom, monkeypatch):
    day = newsroom[0]
    base = daily_release.root_for(day)
    wide, marker = [json.loads((base / n).read_text()) for n in ("candidate-check.json", "intake-selection.json")]
    assert len(wide["dated_candidate_ids"]) > 50
    shutil.rmtree(base)
    desk = dk.connect()
    with desk:
        desk.execute("DELETE FROM issues WHERE date=?", (day,))
    switch.turn_off()
    monkeypatch.setattr(prep.source_pool, "BATCH", 25)
    state = prep.run(day)
    assert state["status"] == "awaiting_editorial" and "No server editorial/video worker" in state["detail"]
    assert dk.final_list(desk, day) == marker["ids"] and len(marker["ids"]) == 50, "the same fifty in the same order"
    assert len(json.loads((base / "candidate-check.json").read_text())["dated_candidate_ids"]) < len(wide["dated_candidate_ids"])


def test_the_server_units_run_and_deploy_with_the_others():
    root = films.ROOT / "deploy"
    unit, setup, release = (root / "bought-production.service").read_text(), (root / "setup.sh").read_text(), (root / "release.sh").read_text()
    assert "pipeline.production tick" in unit and "User=bought" in unit and "CPUQuota=" in unit
    assert "deploy/bought-production.service deploy/bought-production.timer" in setup and setup.count("bought-production.timer") == 2
    assert release.count("bought-production.timer") == 1 and release.count("bought-production.service") == 1
