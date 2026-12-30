"""The unattended production on the server: AI access, checks, resuming, the film studio, timings and the private run."""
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
from pipeline.production import access, align_words, editor as ed, films, panel, rehearsal, studio, switch, timing, worker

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
    assert r["overlaps"] == [dict(a="Writing articles (AI)", b="Rendering films", seconds=300)]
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


# ------------------------------------------------------------------ AI access

def program(path, body):
    path.write_text("#!/usr/bin/env python3\nimport json,os,sys\n" + body)
    path.chmod(0o755)
    return str(path)


def codex_env(tmp_path, body, **more):
    (tmp_path / "home/.codex").mkdir(parents=True, exist_ok=True)
    (tmp_path / "home/.codex/auth.json").write_text("{}")
    return dict(PATH=os.environ["PATH"], BOUGHT_EDITOR="codex", BOUGHT_EDITOR_BILLING="subscription", BOUGHT_EDITOR_HOME=str(tmp_path / "home"),
                BOUGHT_EDITOR_BIN=program(tmp_path / "codex", body), BOUGHT_SMTP_PASS="mail-secret", R2_SECRET_ACCESS_KEY="r2-secret", **more)


def test_nothing_runs_and_nothing_is_spent_without_the_owners_approval(tmp_path):
    ran = tmp_path / "ran"
    env = codex_env(tmp_path, f"open({str(ran)!r},'w')")
    usage = access.Usage(tmp_path / "u.json")
    for change, why in [(dict(BOUGHT_EDITOR=""), "not approved"), (dict(BOUGHT_EDITOR_BILLING=""), "subscription or api"),
                        (dict(BOUGHT_EDITOR_BILLING="api", CODEX_API_KEY="k"), "Paid AI use is not approved"),
                        (dict(BOUGHT_EDITOR_BILLING="api", BOUGHT_EDITOR_PAID_OK="yes"), "key is missing"),
                        (dict(BOUGHT_EDITOR_HOME=str(tmp_path / "nobody")), "not signed in"), (dict(BOUGHT_EDITOR_BIN="/none"), "not installed")]:
        with pytest.raises(access.AccessNeeded, match=why):
            access.ask("s", "p", {}, usage, {**env, **change})
    # A key left on the server for something else is no approval, and Claude needs a dollar limit.
    assert "not approved" in access.problem(dict(PATH=env["PATH"], ANTHROPIC_API_KEY="old"))
    claude = dict(PATH=env["PATH"], BOUGHT_EDITOR="claude", BOUGHT_EDITOR_BIN=env["BOUGHT_EDITOR_BIN"], BOUGHT_EDITOR_BILLING="api", BOUGHT_EDITOR_PAID_OK="yes", ANTHROPIC_API_KEY="k")
    assert "may cost" in access.problem(claude) and access.problem({**claude, "BOUGHT_EDITOR_MAX_USD": "5"}) is None
    assert not ran.exists() and usage.total()["calls"] == 0


def test_codex_gets_no_tools_and_none_of_the_servers_secrets(tmp_path):
    env = codex_env(tmp_path, """a=sys.argv
out=a[a.index('-o')+1]
json.dump(dict(args=a[1:],env=sorted(os.environ),files=os.listdir(a[a.index('-C')+1]),prompt=sys.stdin.read()),open(out,'w'))
print('noise'); print(json.dumps(dict(type='turn.completed',usage=dict(input_tokens=70,output_tokens=30))))""")
    usage = access.Usage(tmp_path / "u.json")
    got = access.ask("SYSTEM", "PROMPT", dict(type="object"), usage, env)
    args = got["args"]
    assert args[args.index("--sandbox") + 1] == "read-only" and args[args.index("--web-search") + 1] == "disabled" and "--no-subagents" in args
    assert {"shell_tool", "unified_exec", "apps", "browser_use"} <= {args[i + 1] for i, a in enumerate(args) if a == "--disable"}
    assert not {"BOUGHT_SMTP_PASS", "R2_SECRET_ACCESS_KEY"} & set(got["env"]) and got["files"] == [] and got["prompt"] == "SYSTEM\n\nPROMPT"
    assert usage.total() == dict(calls=1, input_tokens=70, output_tokens=30, usd=0.0)
    with pytest.raises(access.BudgetReached):
        access.ask("s", "p", {}, usage, {**env, "BOUGHT_EDITOR_MAX_TOKENS": "100"})


def test_claude_answers_through_its_schema_and_stops_at_the_dollar_limit(tmp_path):
    body = """a=sys.argv
print(json.dumps(dict(is_error=False,structured_output=dict(args=a[1:],key=os.environ.get('ANTHROPIC_API_KEY'),mail=os.environ.get('BOUGHT_SMTP_PASS')),total_cost_usd=2.5,usage=dict(input_tokens=5,cache_read_input_tokens=5,output_tokens=3))))"""
    env = dict(PATH=os.environ["PATH"], BOUGHT_EDITOR="claude", BOUGHT_EDITOR_BILLING="api", BOUGHT_EDITOR_PAID_OK="yes", BOUGHT_EDITOR_MAX_USD="4", ANTHROPIC_API_KEY="k",
               BOUGHT_SMTP_PASS="x", BOUGHT_EDITOR_HOME=str(tmp_path), BOUGHT_EDITOR_BIN=program(tmp_path / "claude", body))
    usage = access.Usage(tmp_path / "u.json")
    got = access.ask("S", "P", dict(type="object"), usage, env)
    assert got["args"][got["args"].index("--tools") + 1] == "" and got["key"] == "k" and got["mail"] is None
    assert got["args"][got["args"].index("--max-budget-usd") + 1] == "4.00"
    got = access.ask("S", "P", dict(type="object"), usage, env)
    assert got["args"][got["args"].index("--max-budget-usd") + 1] == "1.50" and usage.total()["input_tokens"] == 20
    with pytest.raises(access.BudgetReached, match=r"\$4"):
        access.ask("S", "P", dict(type="object"), usage, env)


@pytest.mark.parametrize("body", ["sys.exit(3)", "open(sys.argv[sys.argv.index('-o')+1],'w').write('hello')", "import time; time.sleep(30)"])
def test_a_client_that_fails_talks_nonsense_or_hangs_is_an_error_to_retry(tmp_path, body):
    with pytest.raises(access.EditorError):
        access.ask("s", "p", {}, access.Usage(tmp_path / "u.json"), codex_env(tmp_path, body, BOUGHT_EDITOR_TIMEOUT="2"))


# ------------------------------------------------------------------ what the AI may not get away with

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
    rows = ed.check_selection(dict(stories=[pick(n) for n in range(66)] + [pick(1), pick(2, id="invented")]), pool)
    assert len(rows) == 66


STORY = dict(id="a1", title="Acme sells 1,200 pumps", published="2026-12-30T05:00:00Z", text="Acme said it sold 1,200 pumps in March for $3.50 each. The company described twelve new shops that will open across the northern region before the end of summer.")


def article(**change):
    body = ["Acme says buyers took every pump it had in the spring, and the firm now wants to reach towns it has never served. " * 3,
            "The firm has not said who will run those places or how many people it will hire, and nobody else has confirmed the numbers. " * 3]
    return dict(dict(id="a1", title="Acme sells 1,200 pumps and plans new shops", subject="Acme", dek="Acme sold 1,200 pumps in March.", body=body,
                     why="Farmers in the north would no longer drive for hours to replace a broken pump.", geography="Global · Farming", figure="1,200", figure_context="Pumps Acme sold in March."), **change)


def test_a_true_article_passes_and_keeps_its_number():
    d = ed.check_article(article(), STORY)
    assert d["figure"] == dict(value="1,200", context="Pumps Acme sold in March.") and d["article"]["references"] == []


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
    assert ed.check_film(dict(stories=[row]), pair)[0]["country_words"] == {"DEU": ["germany"]}
    with pytest.raises(ed.Rejected, match="not in the article: 9"):
        ed.check_film(dict(stories=[dict(row, fact="9 new shops")]), pair)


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


def test_the_approved_renderer_receives_source_credit_and_map_view(tmp_path):
    world = tmp_path / "world.json"
    world.write_text(json.dumps([{"code": "JPN", "polygons": [[[[138, 34], [142, 38], [138, 34]]]]}]))
    story = dict(subject="Company", title="Company launches a new model", publisher="Original publisher",
                 source_date="2026-12-30T01:00:00Z", geography="Japan", local_image="/private/photo.jpg")
    rows = [dict(id="one", text="Company launches a product.", country=["JPN"], country_words={"JPN": ["japan"]},
                 fact="New model", caveat="Sales start in Japan")]
    chapter, = films.renderer_rows(rows, ["01-ion-earth"], {"one": story}, films.map_views(world))
    assert (chapter["headline"], chapter["location"], chapter["date"]) == (story["title"], "JAPAN", "2026-12-30")
    assert chapter["image_credit"] == ["ORIGINAL PUBLISHER · SOURCE IMAGE"]
    assert 138 <= chapter["focus"][0] <= 142 and chapter["focus"][1] == 36
    assert films.lines_of("geopolitics", rows)[0][1].startswith("Here's what happened in the last 24 hours")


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


# ------------------------------------------------------------------ a whole edition, with stand-ins for the AI and the media tools

class Standin:
    """Answers like an editor would, from the prompt alone. `faults` breaks chosen answers once."""

    def __init__(self):
        self.calls, self.faults, self.lock = [], {}, threading.Lock()

    def __call__(self, system, prompt, schema, usage, env):
        rows, _ = json.JSONDecoder().raw_decode(prompt[max(prompt.rfind(":\n["), prompt.rfind(":\n[")) + 2:])
        key = next(iter(schema["properties"]))
        fields = schema["properties"][key]["items"]["properties"]
        kind = "select" if "film" in fields else "review" if "same_event_as" in fields else "write" if "dek" in fields else "check" if "problems" in fields else "script"
        with self.lock:
            self.calls.append((kind, [r["id"] for r in rows]))
            usage.add(10, 1, 0)
            fault = self.faults.get(kind, [])
            if fault and isinstance(fault[0], Exception):
                raise fault.pop(0)
        if kind == "select":
            return dict(stories=[pick(n, id=r["id"]) for n, r in enumerate(rows)])
        if kind == "review":
            return dict(stories=[dict(id=r["id"], ok=r["id"] not in fault, problem="", same_event_as="") for r in rows])
        if kind == "write":
            return dict(articles=[self.article(r, r["id"] in fault) for r in rows])
        if kind == "check":
            return dict(articles=[dict(id=r["id"], ok=r["id"] not in fault, problems=[]) for r in rows])
        return dict(stories=[dict(id=r["id"], text=" ".join(["Local buyers can order it now and a second group follows later"] * 3), fact="One firm opens its doors",
                                  caveat="By its own count so far", countries=[], country_words=[]) for r in rows])

    def article(self, r, bad):
        name = r["headline"].split()[0]
        if bad:
            self.faults["write"].remove(r["id"])
        return dict(article(), id=r["id"], title=f"{name} opens a new line for local buyers", subject=name, dek=f"{name} has {name[1:]} units ready." + (" It cost 98765 dollars." if bad else ""),
                    figure=name[1:], figure_context=f"Units {name} has ready.")


@pytest.fixture
def newsroom(tmp_path, monkeypatch):
    for key, folder in [("BOUGHT_DATA", "data"), ("BOUGHT_OUT", "out"), ("BOUGHT_PUBLIC", "public")]:
        monkeypatch.setenv(key, str(tmp_path / folder))
    news, desk, now = db.connect(dk.data_dir() / "news.db"), dk.connect(), datetime.now(timezone.utc)
    dk.save_settings(desk, dict(publish_time="08:55", publish_zone="NZ-CHAT"))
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
    ai = Standin()
    go = lambda **kw: worker.run(day, **{**dict(ask=ai, access_problem=lambda env: None, cpu=lambda: None, say=lambda *a, **k: None), **kw})
    prep.run(day)
    return day, ai, made, go


def test_the_server_finishes_an_edition_and_keeps_every_gate(newsroom):
    day, ai, made, go = newsroom
    ai.faults = dict(review=["a002", "a041"], write=["a005"])
    state = go()
    assert state["status"] == "ready", state
    base = daily_release.root_for(day)
    plan = json.loads((base / "editorial-plan.json").read_text())
    ids = [s["id"] for s in plan["stories"]]
    assert len(set(ids)) == 50 and not {"a002", "a041"} & set(ids) and dk.final_list(dk.connect(), day) == ids
    assert "98765" not in json.dumps(plan) and len(plan["front_figures"]) == 5
    assert sorted(made) == sorted([("voice", f) for f in ed.FILMS] + [("film", f) for f in ed.FILMS] + [("listen", 50)])
    r = timing.report(timing.read(base))
    assert {"first_15_articles", "all_articles", "ready"} <= set(r["milestones"])
    assert {"scraping", "source_review", "writing", "narration", "rendering", "listen", "validation"} <= {s["group"] for s in r["stages"]}
    calls = len(ai.calls)
    assert go()["status"] == "ready" and len(ai.calls) == calls                      # nothing is made twice
    html = panel.card(day)
    assert "First 15 articles" in html and "Rendering films" in html and "Ready to release" in html


def test_a_killed_run_continues_where_it_stopped(newsroom):
    day, ai, made, go = newsroom

    class PowerCut(BaseException):
        pass

    def cut():
        if len(ai.calls) >= 20:
            raise PowerCut
    with pytest.raises(PowerCut):
        go(cpu=cut)
    done = list(ai.calls)
    assert go()["status"] == "ready"
    first = {(k, i) for k, ids in done for i in ids}
    again = [(k, i) for k, ids in ai.calls[len(done):] for i in ids if (k, i) in first]
    assert 20 <= len(done) < 30 and again == []
    assert made.count(("film", "business")) == 1


def test_without_ai_access_it_waits_says_so_and_spends_nothing(newsroom):
    day, ai, made, go = newsroom
    state = go(access_problem=lambda env: "AI access is not approved yet.")
    assert state["status"] == "needs_access" and "not approved" in state["detail"] and ai.calls == [] and made == []
    assert not daily_release.pending(day)


def test_without_the_studio_the_articles_and_listen_are_still_made(newsroom, monkeypatch):
    day, ai, made, go = newsroom
    def missing(self):
        raise studio.StudioMissing("The approved film studio is not installed on this server.")
    kept = worker.Edition.open_kit
    monkeypatch.setattr(worker.Edition, "open_kit", missing)
    state = go()
    assert state["status"] == "needs_access" and state["progress"]["articles"] == 50 and made == [("listen", 50)]
    calls = len(ai.calls)
    monkeypatch.setattr(worker.Edition, "open_kit", kept)
    assert go()["status"] == "ready" and len(ai.calls) == calls


def test_an_unwritable_story_gives_way_to_a_spare_and_a_sick_client_rests(newsroom):
    day, ai, made, go = newsroom
    ai.faults = dict(check=["a040"], write=[access.EditorError("overloaded")])
    assert go()["status"] == "ready"
    ids = dk.final_list(dk.connect(), day)
    assert "a040" not in ids and len(ids) == 50
    assert sum("a040" in ids for kind, ids in ai.calls if kind == "write") == worker.DRAFTS_BEFORE_SPARE


def test_a_low_cpu_allowance_holds_back_only_the_heavy_work(newsroom):
    day, ai, made, go = newsroom
    state = go(cpu=lambda: "the server's CPU allowance is low")
    assert state["status"] == "waiting" and state["progress"]["articles"] == 50 and made == []


def test_the_editor_may_not_exchange_a_list_the_owner_chose(newsroom):
    day, ai, made, go = newsroom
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
    day, ai, made, go = newsroom
    dk.set_issue(dk.connect(), day, held=1)
    assert go()["status"] == "held" and ai.calls == []


# ------------------------------------------------------------------ the private run and the switch

def test_the_private_copy_has_no_readers_no_keys_and_no_copy_of_the_edition(tmp_path, monkeypatch):
    for key, folder in [("BOUGHT_DATA", "data"), ("BOUGHT_OUT", "out"), ("BOUGHT_PUBLIC", "public")]:
        monkeypatch.setenv(key, str(tmp_path / folder))
    desk = dk.connect()
    db.connect(dk.data_dir() / "news.db")
    desk.execute("INSERT INTO subscribers (email,status,token,created_at) VALUES ('reader@example.test','confirmed','t','x')")
    from pipeline.social import store
    store.migrate(desk)
    desk.execute("INSERT INTO social_accounts (platform,access_token) VALUES ('x','test-only-social-credential')")
    ask = rehearsal.request(at_once=True)
    dk.set_issue(desk, ask["issue"], state="finalized", list="[]")
    dk.set_issue(desk, "2026-12-01", state="live", list='["old"]')
    films.write(dk.public_dir() / "issues/2026-12-01/issue.json", dict(stories=[]))
    home = rehearsal.make_copy(ask)
    copy = sqlite3.connect(home / "data/desk.db")
    assert copy.execute("SELECT COUNT(*) FROM subscribers").fetchone()[0] == 0 and [r[0] for r in copy.execute("SELECT date FROM issues")] == ["2026-12-01"]
    assert b"reader@example.test" not in (home / "data/desk.db").read_bytes()
    assert copy.execute("SELECT COUNT(*) FROM social_accounts").fetchone()[0] == 0
    assert b"test-only-social-credential" not in (home / "data/desk.db").read_bytes()
    assert desk.execute("SELECT COUNT(*) FROM subscribers").fetchone()[0] == 1
    env = rehearsal.private_env(home, dict(PATH="p", BOUGHT_SMTP_PASS="s", R2_SECRET_ACCESS_KEY="s", CRON_SECRET="s", BOUGHT_ADMIN_PASSWORD="s", BOUGHT_EDITOR="codex", CODEX_API_KEY="k"))
    assert set(env) == {"PATH", "BOUGHT_EDITOR", "CODEX_API_KEY", "BOUGHT_DATA", "BOUGHT_OUT", "BOUGHT_PUBLIC", "BOUGHT_REHEARSAL"}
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


def test_the_server_units_run_and_deploy_with_the_others():
    root = films.ROOT / "deploy"
    unit, setup, release = (root / "bought-production.service").read_text(), (root / "setup.sh").read_text(), (root / "release.sh").read_text()
    assert "pipeline.production tick" in unit and "User=bought" in unit and "CPUQuota=" in unit
    assert "deploy/bought-production.service deploy/bought-production.timer" in setup and setup.count("bought-production.timer") == 2
    assert release.count("bought-production.timer") == 1 and release.count("bought-production.service") == 1
