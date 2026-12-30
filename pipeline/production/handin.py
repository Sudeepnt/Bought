"""Where Codex's text enters. The server collects the reports and makes everything else; Codex, in its own app, chooses and writes.

  python -m pipeline.production brief > brief.json          what is needed now, the rules, and the reports with their source texts
  python -m pipeline.production hand-in text.json           checks the text and saves what is good. "-" reads it from the input.

One JSON object, whole or in parts and in any number of calls. Each accepted part is saved at once:
  {"choice": [...], "unusable": [ids], "articles": [...], "films": {"geopolitics": [...], ...}, "reviewed_by": "Codex"}
Nothing here can publish. No AI runs on the server.
"""
from __future__ import annotations

import fcntl
import uuid

from .. import daily_release, desk as dk
from ..editorial.source_dates import STRICT_FROM
from . import editor as ed, timing, worker
from .films import write

PARTS = {"choice", "unusable", "articles", "films", "reviewed_by"}
CLOCKS = ("source_review", "writing", "film_scripts")


def opened(date):
    e = worker.Edition(date)
    if not e.inputs or date < STRICT_FROM:
        raise SystemExit(f"The reports for {date} are not collected yet.")
    e.steps()                                               # fills e.need, e.paper and e.stories from the saved files
    return e


def clocks(e):
    """Codex works elsewhere, so its time is measured here: from the brief to the choice, to the last article, to the last script."""
    rows = timing.read(e.base)
    ends = {r["run"] for r in rows if r["event"] == "done" and r.get("run")}
    going = {r["group"]: r["run"] for r in rows if r["event"] == "start" and r.get("outside") and r["run"] not in ends}
    wanted = dict(source_review="choice" in e.need, writing="articles" in e.need, film_scripts="films" in e.need)
    for group in CLOCKS:
        if wanted[group] and group not in going:
            e.log.add("start", group, "Codex", run=uuid.uuid4().hex[:10], outside=True)
        elif not wanted[group] and group in going:
            e.log.add("done", group, "Codex", run=going[group])


def brief(date):
    """Everything the writer needs for what is still missing."""
    e = opened(date)
    clocks(e)
    out = dict(issue=date, needed=e.need, rules=ed.RULES, fields=dict(choice=ed.CHOICE, articles=ed.ARTICLE, films=ed.LINE))
    show = lambda i: {k: e.stories[i][k] for k in ("id", "title", "source", "url", "category", "published", "text")}
    if "choice" in e.need:
        out.update(recent_titles=e.recent_titles(), reports=[show(i) for i in e.usable()])
        if e.by_engine:
            spare = e.engine_rules()["spares"]
            out["reports"] = [dict(r, spare=r["id"] in spare) for r in out["reports"]]
            out["note"] = (f"The algorithm chose these from what readers like. Return every report with spare false, or name it in unusable. Spares are used only "
                           f"where one of those is missing. Every section needs at least {e.chosen['least']} stories.")
        elif not e.by_rules:
            out["note"] = "The owner chose this list. Return every report in it, ranked and sorted into the films."
    else:
        out.update(films={film: [dict(id=i, article=e.article(i)) for i in ids] for film, ids in e.paper["films"].items() if film in e.need.get("films", [])},
                   reports=[dict(show(i), section=e.paper["stories"][i]["section"]) for i in e.need.get("articles", [])])
    return out


def hand_in(date, given):
    """Returns what was accepted, what was refused and why, and what is still needed."""
    if not isinstance(given, dict) or not set(given) <= PARTS or not given:
        raise SystemExit(f"The text must be one JSON object with some of: {', '.join(sorted(PARTS))}")
    e = opened(date)
    if daily_release.pending(date) or dk.is_live_on_site(date):
        raise SystemExit(f"{date} is already complete. Nothing was changed.")
    accepted, refused = [], {}
    with (e.dir / ".hand-in.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if given.get("unusable"):
            known = [i for i in given["unusable"] if i in e.stories]
            e.drop(known)
            accepted += [f"unusable {i}" for i in known]
            e.steps()
        if given.get("choice"):
            try:
                e.keep_choice(given["choice"])
                accepted.append("choice")
            except ed.Rejected as exc:
                refused["choice"] = str(exc)
            e.steps()
            clocks(e)
        by = str(given.get("reviewed_by") or "").strip()
        if given.get("articles") and not by:
            refused["articles"] = "reviewed_by is missing: say who compared these articles with their source texts"
        for row in given.get("articles") or [] if by else []:
            uid = row.get("id") if isinstance(row, dict) else None
            try:
                if uid not in e.stories:
                    raise ed.Rejected("This story is not among the collected reports")
                write(e.article_file(uid), dict(ed.check_article(row, e.stories[uid]), reviewed_by=by))
                accepted.append(uid)
            except ed.Rejected as exc:
                refused[str(uid)] = str(exc)
        e.steps()
        for film, rows in (given.get("films") or {}).items():
            try:
                e.keep_script(film, rows)
                accepted.append(f"{film} film")
            except ed.Rejected as exc:
                refused[f"{film} film"] = str(exc)
        e.steps()
        clocks(e)
    return dict(issue=date, accepted=accepted, refused=refused, needed=e.need)
