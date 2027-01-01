"""Admin, Algorithm: on what basis the paper is chosen, in plain words, with the real numbers (the owner, 1 January 2027).

Every number on the page is read from the code that uses it (engine/tuning.py, config, verify), so the page cannot say one
thing while the machine does another. It also lists what is measured today, the rules that can be changed from Admin, and
rules that could be added. No script: the page is text, two forms and the fact-check's findings.
"""
from __future__ import annotations

from datetime import datetime
from html import escape as e

from . import admin_pages as pages, desk as dk, verify
from .engine import flow, page as learned, tuning as T

WORDS = {"shares": "shared it", "comments": "opened the comments", "read": "time spent reading it", "copied": "copied from it", "likes": "liked it",
         "dwell": "time the card stayed on screen", "opens": "opened it", "source_clicks": "went to the original", "skipped": "scrolled past it"}
MEASURED = (
    ("Every story on the paper", "how many readers saw the card, scrolled past it, opened it, how long they read, shares, copies, likes, comments opened, clicks to the original", "Home, heat map; Reports"),
    ("The paper", "visitors, new visitors, visits, where they came from, country, device, hour, how far down they scrolled", "Home; Reports"),
    ("The newsletter", "emails sent, failed, unsubscribed, visits that came from the newsletter", "Settings, Emails; Reports"),
    ("Social posts", "posted, failed, and the views, likes, shares and replies a network gives back", "Social; Reports"),
    ("The news itself", "collected, kept, left out and why, checked pages, picked, spares, published", "Structure; Settings, All news; Reports"),
    ("The fact-check", "stories compared, stories a fact-checker has written about", "this page"),
    ("The machine", "collections run, jobs failed, last backup, disk", "Home; Reports"),
)
CAN_ADD = (
    ("Two sources for a big claim", "A story from a source with low trust is only picked when a second, independent source reports the same event."),
    ("A hard cap per source", "Never more than a fixed number of stories from one source in a paper. Today repeats only count for less."),
    ("Category order by interest", "Put the categories readers spend most time on higher in the paper. Today the order is fixed; only the sizes move."),
    ("Blocked words or names", "A list you keep: a headline with one of them is never picked."),
    ("Region balance", "A fewest number of stories from outside the United States in every paper."),
    ("Stricter freshness for the lead", "The first story must be younger than a set number of hours."),
)


def gather(desk, news, date: str, now: datetime, sources_on: int) -> dict:
    s = dk.get_settings(desk)
    try:
        last = verify.last_read(news)
        known = news.execute("SELECT COUNT(*) FROM factchecks").fetchone()[0]
        reads = [dict(r) for r in news.execute("SELECT source, found, error FROM factcheck_runs WHERE at = (SELECT MAX(at) FROM factcheck_runs) ORDER BY source")]
    except Exception:
        last, known, reads = None, 0, []
    return {"date": date, "now": now, "settings": s, "sources_on": sources_on, "feeds": verify.feeds(), "last": last, "known": known, "reads": reads,
            "record": verify.record(date), "learned": learned.section(desk), "model": flow.load_model() or {}}


def _card(title: str, inner: str, anchor: str = "") -> str:
    return f'<div class="card"{f" id={anchor}" if anchor else ""}><h2>{e(title)}</h2>{inner}</div>'


def _list(items) -> str:
    return '<ol class="rules">' + "".join(f"<li>{x}</li>" for x in items) + "</ol>"


def _table(head: tuple, rows: list) -> str:
    return ('<div class="wrap"><table class="stack"><tr>' + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr>"
            + "".join("<tr>" + "".join(f'<td data-l="{e(h)}">{c}</td>' for h, c in zip(head, r)) + "</tr>" for r in rows) + "</table></div>")


def page(d: dict, message: str = "", error: str = "") -> str:
    s, on = d["settings"], d["settings"]["engine_mode"] == "on"
    least = int(s["engine_min_per_category"])
    who = ("The algorithm picks the paper." if on else "The algorithm only watches. The paper is picked by the usual ranking.") + ' <a href="/admin/settings">Change it on Times</a>.'
    basis = _list((
        f"<b>Only known sources.</b> {d['sources_on']} sources are switched on, each checked by hand and given a trust level from 1 to 5. Nothing from anywhere else gets in.",
        "<b>Left out at the door.</b> A story is dropped when it is off our subjects, when it says the same as one we already have (about 7 of 10 headline words the same), or when it is older than the paper's 24 hours. The reason is kept with the story.",
        "<b>A score for every story.</b> Source trust × 2, plus freshness (0 to 5), plus trend (0 to 1: more outlets on the same event, and how fast it spreads).",
        f"<b>What readers liked before.</b> Up to {T.INTEREST_CAP:g} points more or less for topics, names and sources that did better or worse with our readers, and up to {T.EXPLORE_POINTS:g} for a kind of story we know nothing about yet. "
        "This part counts only as far as it has proven itself on past papers.",
        f"<b>The best {T.BUCKET}.</b> The {T.BUCKET} best go on, with {T.BUCKET_MIN} places kept for every category. Their original pages are opened: the date must be inside the 24 hours, there must be enough text, and it must not repeat an event already reported.",
        f"<b>{T.PICK} are picked.</b> Every category gets at least {least} and at most {T.MAX_PER_CATEGORY}. A category readers care about more grows, by one story a day at most. "
        f"After the first {T.FREE_SOURCE} from one source and the first {T.FREE_SUBJECT} on one subject, each further one counts a little less.",
        f"<b>{T.PAPER} for the paper, up to {T.PICK - T.PAPER} spares.</b> The first {T.FRONT} are the three films. A spare takes the place of a story of its own category when that story cannot be finished, before the paper is online.",
        "<b>No AI decides.</b> All of the above is rules and counting. AI only writes the text and makes the films afterwards.",
    ))
    weights = _table(("What a reader did", "How much it says"), [(e(WORDS.get(k, k)), f"{v:+g}") for k, v in sorted(T.WEIGHTS.items(), key=lambda kv: -kv[1])])
    learning = (f'<p class="hint">Each action is compared with what is normal for that place in the paper, so a story at the top gets no credit for being at the top. '
                f'It looks back {T.DAYS} days, and a paper {T.HALF_LIFE_DAYS:g} days old counts half. A topic, name or source is learned only from {T.MIN_STORIES} stories or more.</p>')
    measured = _table(("About", "What is measured", "Where you see it"), [(e(a), e(b), e(c)) for a, b, c in MEASURED])
    change = _list((
        'Who picks the stories, and the fewest stories per category: <a href="/admin/settings">Times</a> or <a href="/admin/structure">Structure</a>.',
        'Which sources are on, and how much each is trusted: <a href="/admin/sources">Sources</a>.',
        'A story you do not want: ignore it on <a href="/admin/news">All news</a>.',
        'The fact-check: the switch under <a href="#real">Is it real?</a>',
        "Every other number on this page lives in one file (pipeline/engine/tuning.py) and changes through a tested update, so a change is always written down.",
    ))
    add = _table(("A rule that can be added", "What it would do"), [(f"<b>{e(a)}</b>", e(b)) for a, b in CAN_ADD])
    # is it real?
    mode = s["verify_mode"]
    feeds = _table(("Fact-checker", "Covers", "Used"), [(e(f["name"]), e(f["region"]), "Yes" if f["enabled"] else "No: " + e(f["note"].removeprefix("OFF: "))) for f in d["feeds"]])
    read = ("It has not read them yet. It does so before each paper is picked." if not d["last"] else
            f'Last read {pages.utc(d["last"])}. {d["known"]:,} verdicts known.' + "".join(f' {e(r["source"])} did not answer.' for r in d["reads"] if r["error"]))
    rec = d["record"]
    if not rec:
        found = f'<p class="hint">No check has run for the paper of {e(d["date"])} yet.</p>'
    elif not rec.get("disputed"):
        found = f'<p class="note ok">{int(rec.get("checked") or 0):,} stories compared for the paper of {e(d["date"])}. No fact-checker has written about any of them.</p>'
    else:
        rows = [(e(x.get("title", "")) + f'<br><span class="hint">{e(x.get("source", ""))}</span>',
                 "<br>".join(f'{e(m.get("source", ""))}: <a href="{pages.safe_link(m.get("url", ""))}" target="_blank" rel="noopener noreferrer">{e(m.get("title", ""))}</a>' for m in x.get("matches") or []))
                for x in rec["disputed"] if isinstance(x, dict)]
        found = (f'<p class="note warn">{len(rows)} of {int(rec.get("checked") or 0):,} stories match something a fact-checker has published. '
                 + ("They are kept out of the paper." if rec.get("mode") == "on" else "They were only written down, because the check is watching.") + "</p>"
                 + _table(("Our story", "The fact-check"), rows))
    switch = (f'<form method="post" action="/admin/settings"><input type="hidden" name="back" value="algorithm"><label for="vm">A story a fact-checker has written about</label>'
              f'<select id="vm" name="verify_mode"><option value="watch"{" selected" if mode == "watch" else ""}>Only write it down (watching)</option>'
              f'<option value="on"{" selected" if mode == "on" else ""}>Keep it out of the paper</option></select><button class="b">Save</button></form>')
    real = (_list((
        "<b>The source is known.</b> Only sources on our checked list, each with a trust level.",
        "<b>The original page says so.</b> The page opens, carries a date inside the 24 hours and enough text. A headline alone is never enough.",
        "<b>It is not a repeat.</b> The same event is reported once.",
        "<b>No fact-checker disputes it.</b> The headlines of the fact-checkers below are read before each paper. A story whose headline says much the same as one of their verdicts is marked.",
    )) + '<p class="hint">This does not prove a story true. It proves a known source published it in full today and that no fact-checker we read has written about it. '
         "Matching headlines can also mark a story that is fine, so the check starts as watching: look at what it finds first.</p>"
         + feeds + f'<p class="hint">{read}</p>' + found + switch)
    body = f"""<h1>Algorithm</h1>{pages.notes(message, error)}
<p class="hint">On what basis Bought chooses its stories. Every number here is read from the running code. {who}</p>
{_card("On what basis a story is chosen", basis, "basis")}
{_card("What readers teach it", weights + learning, "readers")}
{d["learned"]}
{_card("Is it real?", real, "real")}
{_card("What is measured today", measured, "measured")}
{_card("Rules you can change now", change, "change")}
{_card("Rules that can be added", add + '<p class="hint">None of these is built. Say which one you want and it is added, tested and shown here.</p>', "add")}"""
    html = pages.shell("Algorithm", "algorithm", body, d["date"])
    return html.replace("</style>", ".rules{margin:0;padding-left:20px}.rules li{margin:0 0 9px;line-height:1.5}.card form{margin-top:12px}</style>", 1)
