"""The one-time removal of the old per-story videos: everything of theirs goes, nothing else does."""
import json
from types import SimpleNamespace

import pytest

from pipeline import db, desk as dk, server, story_videos as sv

OLD, FILM = "2026-12-08", "2026-12-28"
PUB = "https://pub.example"


class Bucket:
    def __init__(self, keys, stuck=False):
        self.keys, self.stuck = set(keys), stuck

    def list(self, prefix=""):
        return [{"key": k, "size": 10} for k in sorted(self.keys) if k.startswith(prefix)]

    def delete(self, key):
        if not self.stuck:
            self.keys.discard(key)


def put(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def site(tmp_path, monkeypatch):
    for k, v in {"BOUGHT_DATA": "data", "BOUGHT_OUT": "out", "BOUGHT_PUBLIC": "public"}.items():
        monkeypatch.setenv(k, str(tmp_path / v))
    out, public = tmp_path / "out", tmp_path / "public"
    old = {"issue": OLD, "clips": [1], "podcast": {"audio_url": f"{PUB}/issues/{OLD}/media/podcast.mp3"}, "stories": [
        {"uid": "wide", "t": "Wide", "media": "auto", "len": 60, "share": True, "picture": None, "video": f"{PUB}/issues/{OLD}/explainers/wide/16x9.mp4?v=1", "poster": f"{PUB}/issues/{OLD}/explainers/wide/16x9.jpg", "cc": ["Hi"]},
        {"uid": "tall", "t": "Tall", "media": "pic", "len": 0, "share": False, "picture": "https://news.example/a.jpg", "reel": f"{PUB}/issues/{OLD}/explainers/tall/9x16.mp4", "reel_poster": f"{PUB}/issues/{OLD}/explainers/tall/9x16.jpg"},
        {"uid": "text", "t": "Text", "media": "pic", "len": 0, "share": False, "picture": "https://news.example/b.jpg"}]}
    film = {"issue": FILM, "clips": [], "videos": [{"video": f"issues/{FILM}/shot-1.mp4"}], "stories": [{"uid": "f", "t": "F", "media": "pic", "picture": "https://news.example/c.jpg"}]}
    put(public / "issues" / OLD / "issue.json", json.dumps(old))
    put(public / "issues" / OLD / "issue.json.br")
    put(public / "issues" / FILM / "issue.json", json.dumps(film))
    put(public / "issues" / FILM / "shot-1.mp4")
    put(public / "issues" / OLD / "explainers" / "wide" / "16x9.mp4")
    put(public / "s" / "wide" / "index.html", f'<meta property="og:title" content="Wide">\n  <meta property="og:video" content="{PUB}/issues/{OLD}/explainers/wide/16x9.mp4">\n  <a href="/">Open</a>')
    put(out / "issues" / OLD / "feed.json", json.dumps({"prime": [{"id": "wide", "video_url": "explainers/wide/16x9.mp4", "image_url": "explainers/wide/16x9.jpg", "headline": "Wide"}], "cards": [], "glance": []}))
    for rel in ("explainers/wide/16x9.mp4", "work/explainers/wide/mix.wav", f"ready-public/issues/{OLD}/explainers/wide/16x9.mp4", "media/podcast.mp3", f"ready-public/issues/{OLD}/issue.json"):
        put(out / "issues" / OLD / rel)
    put(out / "issues" / "2026-12-31" / "ready-public" / "issues" / "2026-12-31" / "shot-1.mp4")
    news = db.connect(tmp_path / "data" / "news.db")
    news.execute("CREATE TABLE explainers (issue TEXT)")
    news.commit()
    keys = {f"issues/{OLD}/explainers/wide/16x9.mp4", f"issues/{OLD}/explainers/tall/9x16.mp4", f"issues/{OLD}/media/podcast.mp3", f"issues/{FILM}/shot-1.mp4", "ads/explainers/x.mp4"}
    return SimpleNamespace(out=out, public=public, news=news, keys=keys, page=lambda d: json.loads((public / "issues" / d / "issue.json").read_text()))


def test_every_story_video_goes_and_nothing_else(site):
    before, bucket, desk = site.page(FILM), Bucket(site.keys), dk.connect()
    assert sv.wanted(desk, "2026-12-30T00:00:00Z")
    res = sv.run(desk, site.news, site.out, site.public, bucket, "2026-12-30T12:00:00Z")
    assert res == {"r2_files": 2, "r2_bytes": 20, "local_files": 4, "local_bytes": 4, "pages": 1}
    assert bucket.keys == {f"issues/{OLD}/media/podcast.mp3", f"issues/{FILM}/shot-1.mp4", "ads/explainers/x.mp4"}
    assert not list(site.out.rglob("explainers")) and not list(site.public.rglob("explainers"))
    assert (site.out / "issues" / OLD / "media/podcast.mp3").exists() and (site.public / "issues" / FILM / "shot-1.mp4").exists()
    assert (site.out / "issues/2026-12-31/ready-public/issues/2026-12-31/shot-1.mp4").exists()
    page = site.page(OLD)
    assert "explainers" not in json.dumps(page) and page["clips"] == [] and [s["t"] for s in page["stories"]] == ["Wide", "Tall", "Text"]
    assert [s["media"] for s in page["stories"]] == ["none", "pic", "pic"] and page["stories"][1]["picture"] == "https://news.example/a.jpg"
    assert [s.get("video_removed") for s in page["stories"]] == [True, True, None] and page["podcast"]
    assert site.page(FILM) == before and not (site.public / "issues" / OLD / "issue.json.br").exists()
    share = (site.public / "s/wide/index.html").read_text()
    assert "og:video" not in share and "og:title" in share and ">Open</a>" in share
    assert "explainers" not in (site.out / "issues" / OLD / "feed.json").read_text()
    assert not site.news.execute("SELECT 1 FROM sqlite_master WHERE name='explainers'").fetchone()
    assert not sv.wanted(desk, "2027-01-30T00:00:00Z")                      # once is enough
    assert sv.remove(site.out, site.public, bucket, site.news)["r2_files"] == 0


@pytest.mark.parametrize("media", [Bucket(["issues/2026-12-08/explainers/wide/16x9.mp4"], stuck=True), None])
def test_pages_stay_as_they_are_when_the_storage_was_not_emptied(site, media):
    before, desk = site.page(OLD), dk.connect()
    with pytest.raises(RuntimeError):
        sv.run(desk, site.news, site.out, site.public, media, "2026-12-30T12:00:00Z")
    assert site.page(OLD) == before and sv.wanted(desk, "2026-12-30T00:00:00Z")


def test_a_daily_film_kept_with_the_story_videos_stops_everything(site):
    page = {**site.page(FILM), "videos": [{"video": f"issues/{FILM}/explainers/film/1.mp4"}]}
    put(site.public / "issues" / FILM / "issue.json", json.dumps(page))
    bucket = Bucket(site.keys)
    with pytest.raises(RuntimeError, match="daily film"):
        sv.remove(site.out, site.public, bucket, site.news)
    assert bucket.keys == site.keys and (site.out / "issues" / OLD / "explainers").exists()


def test_the_clock_starts_it_once_and_waits_before_trying_again(site):
    from datetime import datetime, timedelta, timezone
    now = [datetime(2026, 12, 30, 12, tzinfo=timezone.utc)]
    started, end = [], [1]
    def runner(kind, issue, log):
        started.append(kind)
        return SimpleNamespace(poll=lambda: end[0])
    app = server.App(runner=runner, clock=lambda: now[0])
    app.busy, app.cfg, app.sources = (lambda: False), (lambda: SimpleNamespace(translate_languages=())), (lambda: [])
    app.tick()
    assert started == []                                                     # only the real server does this
    app.remove_videos = True
    for _ in range(3):
        app.tick()
    assert started == [sv.KIND]                                              # it failed: not again at once
    now[0] += timedelta(hours=3)
    app.tick()
    assert started == [sv.KIND] * 2
    app.tick()
    sv.run(app.desk(), site.news, site.out, site.public, Bucket(site.keys), dk.stamp(now[0]))
    now[0] += timedelta(hours=3)
    app.tick()
    assert started == [sv.KIND] * 2


def test_the_server_makes_no_new_story_videos(tmp_path):
    from pipeline.config import load_config
    from pipeline.funnel import issue as fi
    cfg, news = load_config(), db.connect(tmp_path / "news.db")
    assert cfg.funnel_video_count == 0
    item = {"id": "a", "headline": "H", "category": "AI"}
    fi.build_issue(news, cfg, FILM, {"prime": [item], "cards": [], "glance": [], "videos": ["a"]}, tmp_path)
    feed = json.loads(next(tmp_path.rglob("feed.json")).read_text())
    assert feed["prime"] == [item] and not list(tmp_path.rglob("explainers"))
    assert not news.execute("SELECT 1 FROM sqlite_master WHERE name='explainers'").fetchone()
