"""The production card in Admin: how far the paper is and what each stage took. Reads files only."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

from .. import daily_release, desk as dk
from . import timing
from .films import load

WORDS = dict(waiting="Waiting for the reports", working="Working", retrying="Trying a step again", needs_you="Needs your decision",
             needs_access="Something is missing", held="On hold", ready="Ready")
CSS = """<style>.pt{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}.pt th,.pt td{text-align:left;padding:6px 10px 6px 0;border-bottom:1px solid rgba(128,128,128,.25);vertical-align:middle}
.pt .n{text-align:right;white-space:nowrap}.pt .bar{width:44%;min-width:160px}.pt .bar i{position:relative;display:block;height:12px;border-radius:3px;background:rgba(128,128,128,.14)}
.pt .bar b{position:absolute;top:0;bottom:0;min-width:2px;border-radius:3px;background:#2a78d6}.pt .again{color:#d03b3b}@media(max-width:640px){.pt .bar{display:none}}</style>"""


def span(seconds):
    s = int(round(seconds))
    return f"{s // 3600}h {s % 3600 // 60:02d}m" if s >= 3600 else f"{s // 60}m {s % 60:02d}s" if s >= 60 else f"{s}s"


def recent(date):
    """The edition on the desk if it has timings, else the newest one that has."""
    root = dk.out_dir() / "issues"
    if (root / date / timing.NAME).exists():
        return date
    return max((p.parent.name for p in root.glob(f"*/{timing.NAME}")), default=None)


def table(base):
    r = timing.report(timing.read(base))
    if not r["stages"]:
        return ""
    ready = r["milestones"].get("ready")
    first = timing.parse(r["started_at"])
    total = max(1.0, r["elapsed_s"])
    place = lambda t: max(0.0, (timing.parse(t) - first).total_seconds()) / total * 100
    rows = []
    for s in r["stages"]:
        bars = "".join(f'<b style="left:{place(a):.2f}%;width:{max(0.0, place(b) - place(a)):.2f}%"></b>' for a, b in s["spans"])
        note = " · still going" if s["running"] else ""
        if s["failures"] or s["interrupted"]:
            note += f' · <span class="again">{s["failures"] + s["interrupted"]} tried again</span>'
        rows.append(f'<tr><td>{escape(s["label"])}{note}</td><td class="n">{span(s["active_s"])}</td><td class="n">{span(s["queue_s"]) if s["queue_s"] else "–"}</td>'
                    f'<td class="n">{s["start"][11:16]}–{s["end"][11:16]}</td><td class="bar"><i>{bars}</i></td></tr>')
    marks = []
    for key, label in (("first_15_articles", "First 15 articles"), ("all_articles", "All articles"), ("ready", "Ready to release")):
        if key in r["milestones"]:
            marks.append(f'{label}: <b>{r["milestones"][key][11:16]} UTC</b>, {span((timing.parse(r["milestones"][key]) - first).total_seconds())} after the start')
    due = dk.due_at(base.name, dk.get_settings(dk.connect())).astimezone(timezone.utc)
    if ready:
        spare = (due - timedelta(hours=3) - timing.parse(ready)).total_seconds()
        marks.append(f'{span(abs(spare))} {"before" if spare >= 0 else "after"} the ready-by time ({(due - timedelta(hours=3)):%H:%M} UTC)')
    together = "; ".join(f'{o["a"]} and {o["b"]}, {span(o["seconds"])}' for o in r["overlaps"][:5])
    return (f'<table class="pt"><tr><th>Stage</th><th class="n">Work</th><th class="n">Queue</th><th class="n">UTC</th><th class="bar"></th></tr>{"".join(rows)}</table>'
            f'<p class="sub" style="margin:14px 0 0">{"<br>".join(marks)}</p>'
            f'<p class="sub" style="margin:14px 0 0">In all {span(r["elapsed_s"])}, of which {span(r["idle_s"])} nothing was running.{" At the same time: " + escape(together) + "." if together else ""}</p>')


def private_run():
    ask = load(dk.data_dir() / "rehearsal.json")
    if not ask:
        return ""
    base = Path(ask["home"]) / "out/issues" / ask["issue"]
    state = load(base / "production/state.json") or {}
    result = load(Path(ask["home"]) / "result.json") or {}
    if ask["status"] == "running":
        started = timing.parse(ask["start_at"]) <= datetime.now(timezone.utc)
        line = f'{WORDS.get(state.get("status"), "Started")}. {state.get("detail", "")}' if started else f'Starts at {ask["start_at"][11:16]} UTC on {ask["start_at"][:10]}.'
    else:
        line = "Passed. Every part was made and checked on the server, in time." if ask["status"] == "passed" else \
            f'Complete and correct, but it took {span(ask["took_seconds"])}. An edition has nine hours.' if ask["status"] == "late" else "Failed. " + "; ".join(result.get("wrong", [ask.get("why", "")]))
    return f'<div class="card" style="margin-top:14px"><h2>Private test run <small>{escape(ask["issue"])}, never published</small></h2><p>{escape(line)}</p>{table(base) if base.exists() else ""}</div>'


def card(date):
    """Never lets a broken timing file take the dashboard down."""
    try:
        shown, out = recent(date), ""
        if shown:
            base = daily_release.root_for(shown)
            state = load(base / "production/state.json") or {}
            line = f'<p><b>{WORDS.get(state["status"], escape(state["status"]))}.</b> {escape(state.get("detail") or "")}</p>' if state and shown == date else ""
            out = f'<div class="card" style="margin-top:14px"><h2>How long the paper took <small>edition of {escape(shown)}</small></h2>{line}{table(base)}</div>'
        out += private_run()
        return CSS + out if out else ""
    except Exception as exc:
        print(f"production card: {type(exc).__name__}: {exc}", flush=True)
        return ""
