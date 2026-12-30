"""Carries one private edition from "50 checked reports" to "ready", in small saved steps.

The systemd timer starts it every few minutes. It looks at what is saved, starts everything that can start now, saves each
result under what it was made from, and leaves when nothing can move. Killing it at any moment costs at most the step in hand.

The text comes from Codex (handin.py). Two lanes run side by side: source pictures (network) and heavy programs (one at a time).
"""
from __future__ import annotations

import json
import os
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import daily_prepare, daily_release, db, desk as dk
from ..editorial.source_dates import STRICT_FROM
from . import editor as ed, films, studio, timing
from .films import key_of, load, write

POOL_LIMIT = 110
BACKOFF = (60, 180, 600, 1200, 1800)       # seconds after the 1st, 2nd ... failure of the same step
PASS_LIMIT = 11 * 3600


def now():
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class Step:
    lane: str               # net | cpu
    group: str              # a timing group
    name: str
    work: object
    uses: frozenset = frozenset()

    @property
    def id(self):
        return f"{self.group}: {self.name}"


class Edition:
    def __init__(self, date):
        self.date = date
        self.base = daily_release.root_for(date)
        self.dir = self.base / "production"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.log = timing.Log(self.base)
        self.inputs = load(self.base / "editorial-input.json")
        self.kit = None
        self.missing = {}                   # lane -> why it cannot run at all right now
        self.need, self.paper = {}, None    # the text Codex still has to hand in, and the paper so far
        self.progress = {}

    # ------------------------------------------------------------ what is known

    def refresh(self):
        self.inputs = load(self.base / "editorial-input.json")
        self.listed = self.inputs["ranked_ids"]
        self.chosen = load(self.base / "intake-selection.json") or {}
        self.by_engine = self.chosen.get("chosen_by") == "engine"                       # pipeline/engine picked the paper and its spares
        self.by_rules = self.by_engine or self.chosen.get("chosen_by") == "rules"       # software chose, so the editor may choose too
        self.source_review = load(self.base / "editorial-source-review.json") or {}
        gone = set(self.source_review.get("previously_rejected_ids", []))
        dated = (load(self.base / "candidate-check.json") or {}).get("dated_candidate_ids", []) if self.by_rules else []
        self.pool = [i for i in dict.fromkeys([*self.chosen.get("order", []), *self.listed, *dated]) if i not in gone or i in self.listed]
        self.dropped = {i: why for i, why in (load(self.dir / "dropped.json") or {}).items()}
        self.stories = self._stories(self.pool)

    def _stories(self, ids):
        news = db.connect(dk.data_dir() / "news.db")
        try:
            out = {}
            for uid in ids:
                row = news.execute("SELECT id,title,canonical_url,source,category,score FROM articles WHERE id=?", (uid,)).fetchone()
                screen = load(self.base / "source-screen" / f"{uid}.json") or {}
                saved = load(self.base / "source-evidence" / f"{uid}.json") or {}
                text = (screen.get("article") or {}).get("text") or saved.get("excerpt") or ""
                if not row or not text:
                    continue
                out[uid] = dict(id=uid, title=row["title"], url=row["canonical_url"], source=row["source"], category=row["category"], score=row["score"] or 0,
                                published=screen.get("published") or saved.get("source_published_at") or saved.get("reported_published_at"), text=text)
                out[uid]["key"] = key_of(row["title"], text)
            return out
        finally:
            news.close()

    def article_file(self, uid):
        return self.dir / "articles" / f"{uid}-{self.stories[uid]['key']}.json"

    def picture_file(self, uid):
        return self.dir / "pictures" / f"{uid}.json"

    def article(self, uid):
        """The accepted article, or None."""
        return load(self.article_file(uid))

    def rejected(self):
        return set(self.dropped) | {i for i in self.pool if i not in self.stories}

    def usable(self):
        bad = self.rejected()
        good = [i for i in self.pool if i not in bad]
        if self.by_engine:                                  # its own order and number: the next best takes the place of an unusable one
            return good[:ed.WANTED]
        return sorted(good, key=lambda i: -self.stories[i]["score"])[:POOL_LIMIT] if self.by_rules else good

    def selection_file(self):
        # An owner's list is sorted again when a report in it was replaced.
        return self.dir / ("selection.json" if self.by_rules else f"selection-{key_of(sorted(self.listed))}.json")

    def selection(self):
        saved = load(self.selection_file())
        return saved and [r for r in saved["stories"] if r["id"] in self.stories]

    # ------------------------------------------------------------ the next steps

    def steps(self):
        """Everything that can start now, most urgent first."""
        self.refresh()
        self.need, self.paper = {}, None
        dropped = self.rejected()
        if not self.by_rules and dropped & set(self.listed):
            return [Step("net", "source_checks", "replace unusable reports", self.replace_reports, frozenset({"list"}))]
        steps = []
        if self.by_rules and self.dropped and not self.more_file().is_file():
            steps.append(Step("net", "source_checks", "find more reports", self.more_reports, frozenset({"pool"})))
        try:
            rows = self.selection()
            if rows is None:
                raise ed.Rejected("the stories are not chosen yet")
            paper = ed.compose(rows, dropped, **self.engine_rules())
        except ed.Rejected as exc:
            self.need = dict(choice=str(exc))
            return steps
        self.paper = paper
        ids = paper["ranked_ids"]
        if ids != self.listed or self.source_review.get("publication_blocked"):
            self.want(paper)
            return [Step("net", "source_checks", "save the final list", lambda: self.save_list(ids), frozenset({"list"}))]
        return steps + self.make(paper)

    def want(self, paper):
        """What Codex still has to write. Returns the accepted articles and film scripts."""
        final = {i: a for i in paper["ranked_ids"] if (a := self.article(i))}
        scripts = {film: load(self.script_file(film, final, ids)) for film, ids in paper["films"].items() if all(i in final for i in ids)}
        self.need = {}
        if len(final) >= 15:
            self.log.milestone("first_15_articles")
        if len(final) == len(paper["ranked_ids"]):
            self.log.milestone("all_articles")
        else:
            self.need["articles"] = [i for i in paper["ranked_ids"] if i not in final]
        if open_films := [film for film, rows in scripts.items() if rows is None]:
            self.need["films"] = open_films
        return final, scripts

    def script_file(self, film, final, ids):
        return self.dir / "films" / film / f"script-{key_of([final[i] for i in ids])}.json"

    def make(self, paper):
        ids, steps = paper["ranked_ids"], []
        info = {i: dict(self.stories[i], section=paper["stories"][i]["section"]) for i in ids}
        final, scripts = self.want(paper)
        pictures = {i: load(self.picture_file(i)) for i in ids}
        for i in ids:
            if pictures[i] is None:
                steps.append(Step("net", "source_checks", f"picture {i}", lambda i=i: self.picture(info[i]), frozenset({f"picture:{i}"})))
        self.progress = dict(articles=len(final), stories=len(ids), films=0, listen=False)
        if any(p is None for p in pictures.values()):
            return steps
        plan = self.plan(paper, info, final, pictures)
        steps += self.film_steps(paper, plan, scripts)
        if len(final) == len(ids):
            listen = self.dir / "listen" / f"done-{self.listen_key(plan)}"
            self.progress["listen"] = listen.is_file()
            if not listen.is_file():
                steps.append(Step("cpu", "listen", "all stories", lambda: self.listen(plan, paper, listen), frozenset({"listen"})))
            elif self.progress["films"] == 3:
                steps.append(Step("cpu", "assembly", "paper", lambda: self.hand_over(paper, plan, final, scripts), frozenset({"list"})))
        return steps

    def film_steps(self, paper, plan, scripts):
        try:
            self.kit = self.kit or self.open_kit()
            self.missing.pop("studio", None)
        except (studio.StudioMissing, ValueError, OSError) as exc:
            self.missing["studio"] = str(exc)
            return []
        steps, stories = [], {s["id"]: s for s in plan["stories"]}
        for film in ed.FILMS:
            rows = scripts.get(film)
            if not rows:
                continue
            f = films.Film(self.dir / "films", film, *self.kit)
            uses = frozenset({f"film:{film}"})
            if f.finished(self.date, rows, stories):
                self.progress["films"] += 1
            elif f.unspoken(rows):
                steps.append(Step("cpu", "narration", film, lambda f=f, r=rows: f.speak(r), uses))
            elif f.untimed(rows):
                steps.append(Step("cpu", "captions", film, lambda f=f, r=rows: f.time_words(r), uses))
            else:
                steps.append(Step("cpu", "rendering", film, lambda f=f, r=rows: f.render(self.date, r, plan), uses))
        return steps

    def open_kit(self):
        root = studio.current()
        return root, studio.verify(root)

    # ------------------------------------------------------------ keeping Codex's text

    def drop(self, ids):
        """Reports whose source text cannot carry a story."""
        old = load(self.dir / "dropped.json") or {}
        write(self.dir / "dropped.json", {**old, **{i: "Codex found the source text unusable" for i in ids}})

    def first_choice(self):
        """The engine's paper as far as it is usable. Readers' interest chose it, so the editor may not leave one out without a reason."""
        return [i for i in self.usable() if i in set(self.chosen["ids"])] if self.by_engine else []

    def engine_rules(self):
        return dict(least=self.chosen["least"], spares=set(self.pool) - set(self.chosen["ids"])) if self.by_engine else {}

    def keep_choice(self, answer):
        pool = [self.stories[i] for i in self.usable()]
        rows = ed.check_selection(answer, pool, fixed=not self.by_rules, must=self.first_choice(), **self.engine_rules())
        write(self.selection_file(), dict(chosen_at=dk.stamp(now()), stories=rows))

    def keep_script(self, film, rows):
        if film not in ed.FILMS:
            raise ed.Rejected("There is no such film")
        ids = self.paper["films"][film] if self.paper else []
        final = {i: a for i in ids if (a := self.article(i))}
        if not ids or len(final) < len(ids):
            raise ed.Rejected("Hand in the choice and this film's ten articles first")
        write(self.script_file(film, final, ids), ed.check_film(rows, [(self.stories[i], final[i]) for i in ids]))

    def recent_titles(self, days=3):
        paths = sorted((p for p in (dk.public_dir() / "issues").glob("*/issue.json") if p.parent.name < self.date), reverse=True)[:days]
        return [s.get("t") for p in paths for s in json.loads(p.read_text()).get("stories", [])]

    # ------------------------------------------------------------ list, pictures, Listen, hand-over

    def more_file(self):
        return self.dir / f"more-{key_of(sorted(self.dropped))}.json"

    def more_reports(self):
        """Codex turned some reports down: look once more for others."""
        daily_prepare.widen_pool(self.date, now(), exclude=self.rejected())
        write(self.more_file(), dict(at=dk.stamp(now())))

    def replace_reports(self):
        """The same for a list the owner chose. Daily preparation replaces only the reports that failed."""
        bad = self.rejected() & set(self.listed)
        daily_prepare.flag_sources(self.date, bad, now(), "The source review found reports that cannot be used.")
        daily_prepare.run(self.date)
        if set(load(self.base / "editorial-input.json")["ranked_ids"]) & bad:
            raise RuntimeError("Waiting for replacement reports")

    def save_list(self, ids):
        daily_prepare.choose_selection(self.date, ids, now(), rejected=self.rejected())

    def picture(self, story):
        """The first usable picture of the source page. None is a valid answer: the story then runs as text."""
        from .. import imagelib, source_images
        from ..config import load_config
        seen = load(self.base / "source-evidence" / f"{story['id']}.json") or {}
        found = {}
        for image in (seen.get("images") or [])[:4]:
            if (image.get("w") or 9999) < imagelib.MIN_WIDTH or not str(image.get("url", "")).startswith("https://"):
                continue
            if any(x in image["url"].lower() for x in ("/logo", "favicon", "placeholder", "/badges/")):
                continue
            try:
                data = imagelib.download(image["url"], load_config().user_agent)
                kind, width, height = source_images.inspect(data)
            except Exception:                               # a publisher's broken picture is not our failure
                continue
            file = self.dir / "pictures" / f"{story['id']}.{imagelib.EXTENSIONS[kind]}"
            source_images.atomic(file, data)
            found = dict(image_url=image["url"], image_width=width, image_height=height, local_image=str(file), image_credit=image.get("credit") or story["source"])
            break
        write(self.picture_file(story["id"]), found)

    def plan(self, paper, info, final, pictures):
        """The paper as the publisher reads it. Stories still being written hold their place in the dated list of fifty."""
        given, stories = {s["id"]: s for s in self.inputs["stories"]}, []
        for i in paper["ranked_ids"]:
            s, d = info[i], final.get(i)
            row = dict(id=i, title=d["title"] if d else s["title"], source_url=given[i]["source_url"], publisher=given[i]["source"], section=s["section"],
                       source_date=given[i].get("source_published_at") or s["published"], evidence=given[i]["evidence"], image_credit=given[i]["source"])
            if d:
                row.update(subject=d["subject"], geography=d["geography"], article=d["article"], text=" ".join([d["article"]["dek"], *d["article"]["body"], d["article"]["why"]]))
            stories.append({**row, **{k: v for k, v in pictures[i].items() if v}})
        return dict(issue=self.date, edition_type="daily", language="en", stories=stories)

    def feed(self, plan, paper):
        from ..review_edition import feed_items
        items, _ = feed_items(plan["stories"], {i for f in paper["films"].values() for i in f}, self.date)
        return dict(generated_at=now().isoformat(), prime=items, cards=[], glance=[])

    def listen_key(self, plan):
        return key_of([[s["id"], s["title"], s["section"], s["publisher"], s["article"]] for s in plan["stories"]])

    def listen(self, plan, paper, done):
        """Read all fifty stories now, into the cache the assembly uses, while other work still runs."""
        from ..review_edition import build_listen
        _, meta = build_listen(plan["stories"], self.feed(plan, paper), done.parent, self.base / "grouped-public" / "podcast-cache")
        write(done, dict(duration_s=meta["duration_s"], chapters=len(meta["chapters"])))

    def hand_over(self, paper, plan, final, scripts):
        """Write editorial-plan.json and let the normal preparation assemble, validate and stage it."""
        stories = {s["id"]: s for s in plan["stories"]}
        episodes = []
        for film in ed.FILMS:
            done = films.Film(self.dir / "films", film, *self.kit).finished(self.date, scripts[film], stories)
            review = [dict(id=i, kind=paper["stories"][i]["kind"], source_url=stories[i]["source_url"], reason=paper["stories"][i]["reason"]) for i in paper["films"][film]]
            episodes.append(dict(title=ed.TITLES[film], bucket=film, video=done["video"], timeline=done["timeline"], selection_review=review,
                                 distinct_themes=min(5, len(self.kit[1]["themes"][film]))))
        plan = dict(plan, english_reviewed=True, reviewed_by=", ".join(sorted({a["reviewed_by"] for a in final.values()})),
                    episodes=episodes, intake_stats=self.inputs["intake_stats"],
                    front_figures=ed.front_figures([final[i] for i in paper["ranked_ids"]]), ranking_method="Editorial ranking of the scraped source pool")
        old = load(self.base / "editorial-plan.json")
        if old != plan:
            assembled = self.base / "grouped-public" / "issues"
            if assembled.exists():                          # built from an earlier plan: keep it aside, never mix the two
                assembled.rename(self.base / "grouped-public" / f"replaced-{now():%Y%m%dT%H%M%S%f}")
            write(self.base / "editorial-plan.json", plan)
        state = daily_prepare.run(self.date)
        if state["status"] not in ("ready", "live"):
            raise RuntimeError(f"Preparation answered {state['status']}: {state.get('detail', '')}"[:400])


# ---------------------------------------------------------------- running the steps

class Failures:
    """What failed, how often, and when to try again. Saved, so a restart keeps waiting instead of hammering."""

    def __init__(self, path):
        self.path = path

    def all(self):
        return load(self.path) or {}

    def waiting(self, name, t):
        row = self.all().get(name)
        return bool(row and row["again"] > t)

    def add(self, name, error, t):
        rows = self.all()
        count = rows.get(name, {}).get("count", 0) + 1
        rows[name] = dict(count=count, error=str(error)[:500], at=t, again=t + BACKOFF[min(count, len(BACKOFF)) - 1])
        write(self.path, rows)

    def clear(self, name):
        rows = self.all()
        if rows.pop(name, None):
            write(self.path, rows)


def cpu_wait(path="/var/lib/bought/cpu_state.json"):
    """Why heavy work must wait now, from the server's CPU guard, or None."""
    try:
        state = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None
    if state.get("window"):
        return "the busy reader hours"
    return "the server's CPU allowance is low" if state.get("level") == "STOP" else None


def run(date, *, cpu=cpu_wait, limit=PASS_LIMIT, patience=90, say=print):
    """Work on one edition until it is ready or nothing can move. Returns the saved state."""
    e = Edition(date)
    if not e.inputs or date < STRICT_FROM:
        return dict(issue=date, status="waiting", detail="Waiting for the collected and checked reports")
    lanes = dict(net=4, cpu=1)
    failures, started, asked = Failures(e.dir / "failures.json"), time.monotonic(), set()
    e.log.add("worker", "worker", unit=unit(), invocation=os.environ.get("INVOCATION_ID"))
    if not any(r["event"] == "queued" and r["name"] == "Codex" for r in timing.read(e.base)):
        e.log.add("queued", "source_review", "Codex")       # from here on the reports wait for Codex
    running, stop, open_ids = {}, None, set()

    def trouble():                                          # a failure counts only while its step is still to be done
        return {n: f for n, f in failures.all().items() if n in open_ids}

    def save(status, detail):
        state = dict(issue=date, status=status, detail=detail, checked_at=dk.stamp(now()), progress=e.progress, needed=e.need, missing=e.missing,
                     working_on=[s.id for s in running.values()],
                     problems=trouble(), unit=unit())
        write(e.dir / "state.json", state)
        return state

    def attempt(step):
        if step.group == "assembly":
            return step.work()                              # daily_prepare times its own stages
        with e.log.stage(step.group, step.name):
            step.work()

    with ThreadPoolExecutor(max_workers=sum(lanes.values())) as pool:
        while True:
            row = dk.issue_row(dk.connect(), date)
            held = bool(row and row["held"]) or dk.is_live_on_site(date)
            if daily_release.pending(date) or held:
                stop = "ready" if daily_release.pending(date) else "held"
            if not stop:
                steps = e.steps()
                open_ids = {*(s.id for s in steps), *(s.id for s in running.values())}
                e.missing.pop("cpu", None)
                if (why := cpu()) and any(s.lane == "cpu" for s in steps):
                    e.missing["cpu"] = why
                busy = {u for s in running.values() for u in s.uses}
                for step in steps:
                    if busy & step.uses:
                        continue
                    if step.id not in asked:
                        asked.add(step.id)
                        e.log.add("queued", step.group, step.name)
                    if step.lane in e.missing or failures.waiting(step.id, time.time()) or time.monotonic() - started > limit:
                        continue
                    if sum(s.lane == step.lane for s in running.values()) >= lanes[step.lane]:
                        continue
                    busy |= step.uses
                    running[pool.submit(attempt, step)] = step
                    say(f"{dk.stamp(now())} start: {step.id}", flush=True)
            if not running:
                soon = [f["again"] - time.time() for f in trouble().values() if f["again"] > time.time()]
                if not stop and soon and min(soon) <= patience and not e.missing and time.monotonic() - started < limit:
                    save("working", "Waiting a moment before trying a step again")
                    time.sleep(max(1, min(soon)))
                    continue
                break
            save("working", "; ".join(f"{timing.GROUPS[s.group]}: {s.name}" for s in running.values()))
            done, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                step, exc = running.pop(future), future.exception()
                if exc is None:
                    failures.clear(step.id)
                else:
                    failures.add(step.id, f"{type(exc).__name__}: {exc}", time.time())
                    say(f"{dk.stamp(now())} failed: {step.id}: {type(exc).__name__}: {str(exc)[:300]}", flush=True)
    if stop == "held":
        return save("held", "On hold or already live")
    if stop == "ready":
        return save("ready", "Complete and waiting for the release time")
    if e.missing:
        return save("needs_access" if "studio" in e.missing else "waiting", " ".join(filter(None, [*e.missing.values(), wanted(e.need)])))
    if e.need and not trouble():
        return save("needs_text", wanted(e.need))
    return save("retrying", "; ".join(f"{n}: {f['error']}" for n, f in trouble().items())[:500] or "Nothing to do")


def wanted(need):
    """What Codex still has to hand in, in one sentence."""
    parts = []
    if "choice" in need:
        parts.append(f"the choice of stories ({need['choice']})")
    if "articles" in need:
        parts.append(f"{len(need['articles'])} articles")
    if "films" in need:
        parts.append(f"the scripts of the {' and '.join(need['films'])} film{'s' if len(need['films']) > 1 else ''}")
    return f"Waiting for Codex: {', '.join(parts)}." if parts else ""


def unit():
    """The systemd unit this runs in: the proof that no desktop or chat started it."""
    try:
        text = Path("/proc/self/cgroup").read_text()
    except OSError:
        return None
    return next((part for part in text.strip().split("/")[::-1] if part.endswith(".service")), None)


def tidy(days=3):
    """Working copies of the studio are large. Drop those of editions that went live days ago; films, texts and records stay."""
    import shutil
    limit = (now() - timedelta(days=days)).date().isoformat()
    for folder in (dk.out_dir() / "issues").glob("*/production/films/*/*studio"):
        date = folder.parents[3].name
        if date < limit and dk.is_live_on_site(date) and folder.name in ("studio", "voice-studio"):
            shutil.rmtree(folder)
