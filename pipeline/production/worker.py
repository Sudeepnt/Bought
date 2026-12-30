"""Carries one private edition from "50 checked reports" to "ready", in small saved steps.

The systemd timer starts it every few minutes. It looks at what is saved, starts everything that can start now, saves each
result under what it was made from, and leaves when nothing can move. Killing it at any moment costs at most the step in hand.

Three lanes run side by side: AI calls (network), source pictures (network) and heavy programs (one at a time).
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
from . import access, editor as ed, films, studio, timing
from .films import key_of, load, write

REVIEW_BATCH, WRITE_BATCH, DRAFTS_BEFORE_SPARE = 8, 5, 4
POOL_LIMIT = 110
BACKOFF = (60, 180, 600, 1200, 1800)       # seconds after the 1st, 2nd ... failure of the same step
PASS_LIMIT = 11 * 3600
AI_LANE = "AI client"


def now():
    return datetime.now(timezone.utc)


class Stuck(Exception):
    """A person has to decide something. The message says what."""


@dataclass(frozen=True)
class Step:
    lane: str               # ai | net | cpu
    group: str              # a timing group
    name: str
    work: object
    uses: frozenset = frozenset()

    @property
    def id(self):
        return f"{self.group}: {self.name}"


class Edition:
    def __init__(self, date, ask=access.ask, env=None):
        self.date, self.ask, self.env = date, ask, env
        self.base = daily_release.root_for(date)
        self.dir = self.base / "production"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.log = timing.Log(self.base)
        self.usage = access.Usage(self.dir / "ai-usage.json")
        self.inputs = load(self.base / "editorial-input.json")
        self.kit = None
        self.missing = {}                   # lane -> why it cannot run at all right now

    # ------------------------------------------------------------ what is known

    def refresh(self):
        self.inputs = load(self.base / "editorial-input.json")
        self.listed = self.inputs["ranked_ids"]
        self.by_rules = (load(self.base / "intake-selection.json") or {}).get("chosen_by") == "rules"
        self.source_review = load(self.base / "editorial-source-review.json") or {}
        gone = set(self.source_review.get("previously_rejected_ids", []))
        dated = (load(self.base / "candidate-check.json") or {}).get("dated_candidate_ids", []) if self.by_rules else []
        self.pool = [i for i in dict.fromkeys([*self.listed, *dated]) if i not in gone or i in self.listed]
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

    def review_file(self, uid):
        return self.dir / "reviews" / f"{uid}-{self.stories[uid]['key']}.json"

    def article_file(self, uid):
        return self.dir / "articles" / f"{uid}-{self.stories[uid]['key']}.json"

    def picture_file(self, uid):
        return self.dir / "pictures" / f"{uid}.json"

    def article(self, uid):
        return load(self.article_file(uid)) or dict(attempts=0, notes=[], draft=None, checked=False)

    def rejected(self):
        bad = {i for i in self.pool if i in self.stories and (load(self.review_file(i)) or {}).get("ok") is False}
        return bad | set(self.dropped) | {i for i in self.pool if i not in self.stories}

    def round(self):
        return (load(self.dir / "round.json") or {}).get("round", 1)

    def selection_file(self):
        # An owner's list is chosen again when a report in it was replaced; the rules' pool only when a round failed.
        tag = f"{self.round()}" if self.by_rules else f"{self.round()}-{key_of(sorted(self.listed))}"
        return self.dir / f"selection-{tag}.json"

    def selection(self):
        saved = load(self.selection_file())
        return saved and [r for r in saved["stories"] if r["id"] in self.stories]

    def composition(self, rows):
        return ed.compose(rows, self.rejected())

    # ------------------------------------------------------------ the next steps

    def steps(self):
        """Everything that can start now, most urgent first."""
        self.refresh()
        rows = self.selection()
        if rows is None:
            return [Step("ai", "source_review", "choose the stories", self.choose, frozenset({"list"}))]
        open_reviews = [r["id"] for r in rows if not self.review_file(r["id"]).is_file()]
        if open_reviews:
            batches = [open_reviews[i:i + REVIEW_BATCH] for i in range(0, len(open_reviews), REVIEW_BATCH)]
            return [Step("ai", "source_review", f"check sources from {b[0]}", lambda b=b: self.review(b), frozenset(f"review:{i}" for i in b)) for b in batches]
        try:
            paper = self.composition(rows)
        except ed.Rejected as exc:
            return [Step("net", "source_checks", "find more reports", lambda why=str(exc): self.next_round(why), frozenset({"list"}))]
        ids = paper["ranked_ids"]
        if ids != self.listed or self.source_review.get("publication_blocked"):
            return [Step("net", "source_checks", "save the final list", lambda: self.save_list(ids), frozenset({"list"}))]
        return self.make(paper)

    def make(self, paper):
        ids, steps = paper["ranked_ids"], []
        info = {i: dict(self.stories[i], section=paper["stories"][i]["section"]) for i in ids}
        state = {i: self.article(i) for i in ids}
        # Checking comes before more writing, so finished articles arrive steadily and the first film can start early.
        unchecked = [i for i in ids if state[i]["draft"] and not state[i]["checked"]]
        for b in (unchecked[i:i + WRITE_BATCH] for i in range(0, len(unchecked), WRITE_BATCH)):
            steps.append(Step("ai", "article_review", f"check articles from {b[0]}", lambda b=b: self.check([info[i] for i in b]), frozenset(f"article:{i}" for i in b)))
        final = {i: state[i]["draft"] for i in ids if state[i]["checked"]}
        scripts = {}
        for film in ed.FILMS:
            mine = paper["films"][film]
            if all(i in final for i in mine):
                file = self.dir / "films" / film / f"script-{key_of([final[i] for i in mine])}.json"
                scripts[film] = load(file)
                if scripts[film] is None:
                    steps.append(Step("ai", "film_scripts", f"{film} script", lambda f=film, m=mine, p=file: self.script(f, [(info[i], final[i]) for i in m], p), frozenset({f"script:{film}"})))
        unwritten = [i for i in ids if not state[i]["draft"]]
        for b in (unwritten[i:i + WRITE_BATCH] for i in range(0, len(unwritten), WRITE_BATCH)):
            steps.append(Step("ai", "writing", f"write articles from {b[0]}", lambda b=b: self.write_articles([info[i] for i in b]), frozenset(f"article:{i}" for i in b)))
        pictures = {i: load(self.picture_file(i)) for i in ids}
        for i in ids:
            if pictures[i] is None:
                steps.append(Step("net", "source_checks", f"picture {i}", lambda i=i: self.picture(info[i]), frozenset({f"picture:{i}"})))
        self.progress = dict(articles=len(final), stories=len(ids), films=0, listen=False)
        if len(final) >= 15:
            self.log.milestone("first_15_articles")
        if len(final) == len(ids):
            self.log.milestone("all_articles")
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

    # ------------------------------------------------------------ AI steps

    def question(self, prompt, schema, notes=None):
        if notes:
            prompt += f"\n\nYour last answer was not accepted: {notes}\nReturn a complete corrected answer."
        return self.ask(ed.SYSTEM, prompt, schema, self.usage, self.env)

    def with_notes(self, name, prompt, schema, check):
        """One question. If the answer breaks a rule, the rule goes along with the next try."""
        file = self.dir / "notes" / f"{key_of(name, prompt)}.json"
        answer = self.question(prompt, schema, (load(file) or {}).get("problem"))
        try:
            result = check(answer)
        except ed.Rejected as exc:
            write(file, dict(step=name, problem=str(exc)[:2000]))
            raise
        file.unlink(missing_ok=True)
        return result

    def choose(self):
        bad = self.rejected()
        pool = [s for i in self.pool if (s := self.stories.get(i)) and (i not in bad or not self.by_rules)]
        if self.by_rules:
            pool = sorted(pool, key=lambda s: -s["score"])[:POOL_LIMIT]
        elif len(pool) < len(self.listed):
            raise Stuck("A report on the chosen list has no saved source text. Replace it on the desk.")
        rows = self.with_notes("choose", ed.select_prompt(pool, self.recent_titles(), fixed=not self.by_rules), ed.SELECT_SCHEMA,
                               lambda a: ed.check_selection(a, pool, fixed=not self.by_rules))
        write(self.selection_file(), dict(chosen_at=dk.stamp(now()), stories=rows))

    def recent_titles(self, days=3):
        paths = sorted((p for p in (dk.public_dir() / "issues").glob("*/issue.json") if p.parent.name < self.date), reverse=True)[:days]
        return [s.get("t") for p in paths for s in json.loads(p.read_text()).get("stories", [])]

    def review(self, ids):
        batch = [self.stories[i] for i in ids]
        found = self.with_notes("review", ed.review_prompt(batch), ed.REVIEW_SCHEMA, lambda a: ed.check_review(a, batch))
        for i in ids:
            write(self.review_file(i), dict(found[i], checked_at=dk.stamp(now())))

    def write_articles(self, batch):
        notes = {s["id"]: self.article(s["id"])["notes"] for s in batch}
        answer = self.question(ed.write_prompt(batch, notes), ed.WRITE_SCHEMA)
        got, problems = {}, []
        for a in answer["articles"]:
            got.setdefault(a["id"], a)
        for s in batch:
            try:
                if s["id"] not in got:
                    raise ed.Rejected("The article is missing from the answer")
                self.keep_article(s["id"], draft=ed.check_article(got[s["id"]], s))
            except ed.Rejected as exc:
                problems.append(s["id"])
                self.send_back(s, [str(exc)])
        if len(problems) == len(batch):
            raise ed.Rejected("No article of this batch passed the checks")

    def keep_article(self, uid, **change):
        write(self.article_file(uid), dict(self.article(uid), **change))

    def send_back(self, story, notes):
        attempts = self.article(story["id"])["attempts"] + 1
        self.keep_article(story["id"], draft=None, checked=False, attempts=attempts, notes=notes)
        if attempts >= DRAFTS_BEFORE_SPARE and self.by_rules:
            # A report nobody can write correctly makes room for a spare one.
            dropped = load(self.dir / "dropped.json") or {}
            write(self.dir / "dropped.json", dict(dropped, **{story["id"]: "; ".join(notes)[:300]}))

    def check(self, batch):
        pairs = [(s, self.article(s["id"])["draft"]) for s in batch]
        found = self.with_notes("check", ed.check_prompt(pairs), ed.CHECK_SCHEMA, lambda a: ed.check_checked(a, [s["id"] for s in batch]))
        for s, _ in pairs:
            if found[s["id"]]["ok"]:
                self.keep_article(s["id"], checked=True, notes=[], finished_at=dk.stamp(now()))
            else:
                self.send_back(s, found[s["id"]]["problems"] or ["The article does not match its source"])

    def script(self, film, pairs, file):
        write(file, self.with_notes(f"film {film}", ed.film_prompt(film, pairs), ed.FILM_SCHEMA, lambda a: ed.check_film(a, pairs)))

    # ------------------------------------------------------------ list, pictures, Listen, hand-over

    def next_round(self, why):
        """The usable reports cannot fill the paper: replace what failed, look for more, and choose again."""
        if not self.by_rules:
            bad = self.rejected() & set(self.listed)
            if not bad:
                raise Stuck(f"The owner's list cannot make a complete paper: {why}.")
            daily_prepare.flag_sources(self.date, bad, now(), "The source review found reports that cannot be used.")
            daily_prepare.run(self.date)
            if set(load(self.base / "editorial-input.json")["ranked_ids"]) & bad:
                raise RuntimeError("Waiting for replacement reports")
            return
        daily_prepare.widen_pool(self.date, now(), exclude=self.rejected())
        write(self.dir / "round.json", dict(round=self.round() + 1, why=why))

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
        plan = dict(plan, english_reviewed=True, reviewed_by="Bought production worker: every article checked against its source text",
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


def run(date, *, ask=access.ask, env=None, access_problem=access.problem, cpu=cpu_wait, limit=PASS_LIMIT, patience=90, say=print):
    """Work on one edition until it is ready or nothing can move. Returns the saved state."""
    e = Edition(date, ask=ask, env=env)
    if not e.inputs or date < STRICT_FROM:
        return dict(issue=date, status="waiting", detail="Waiting for the collected and checked reports")
    lanes = dict(ai=int(os.environ.get("BOUGHT_EDITOR_PARALLEL") or 1), net=4, cpu=1)
    failures, started, asked = Failures(e.dir / "failures.json"), time.monotonic(), set()
    e.log.add("worker", "worker", unit=unit(), invocation=os.environ.get("INVOCATION_ID"))
    e.progress = {}
    running, stop, spent, open_ids = {}, None, None, {AI_LANE}

    def trouble():                                          # a failure counts only while its step is still to be done
        return {n: f for n, f in failures.all().items() if n in open_ids}

    def save(status, detail):
        state = dict(issue=date, status=status, detail=detail, checked_at=dk.stamp(now()), progress=e.progress, ai=e.usage.total(), missing=e.missing,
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
            blocked = {}
            if not stop:
                try:
                    steps = e.steps()
                    open_ids = {AI_LANE, *(s.id for s in steps), *(s.id for s in running.values())}
                except Stuck as exc:
                    steps, blocked = [], {"list": str(exc)}
                why_ai, why_cpu = access_problem(env) or spent, cpu()
                if not why_ai and failures.waiting(AI_LANE, time.time()):
                    why_ai = f"The AI client is not answering; trying again soon. {failures.all()[AI_LANE]['error']}"
                for lane, why in (("ai", why_ai), ("cpu", why_cpu)):
                    e.missing.pop(lane, None)
                    if why and any(s.lane == lane for s in steps):
                        e.missing[lane] = why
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
                    if step.lane == "ai":
                        failures.clear(AI_LANE)
                elif isinstance(exc, access.AccessNeeded):
                    pass                                    # nothing failed; the lane closes above
                elif isinstance(exc, access.BudgetReached):
                    spent = str(exc)
                elif isinstance(exc, access.EditorError):   # the client's trouble, not this step's: rest the whole lane
                    failures.add(AI_LANE, exc, time.time())
                    say(f"{dk.stamp(now())} AI client: {str(exc)[:300]}", flush=True)
                else:
                    failures.add(step.id, f"{type(exc).__name__}: {exc}", time.time())
                    say(f"{dk.stamp(now())} failed: {step.id}: {type(exc).__name__}: {str(exc)[:300]}", flush=True)
    if stop == "held":
        return save("held", "On hold or already live")
    if stop == "ready":
        return save("ready", "Complete and waiting for the release time")
    if blocked:
        return save("needs_you", blocked["list"])
    if e.missing:
        return save("needs_access" if "ai" in e.missing or "studio" in e.missing else "waiting", " ".join(e.missing.values()))
    return save("retrying", "; ".join(f"{n}: {f['error']}" for n, f in trouble().items())[:500] or "Nothing to do")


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
