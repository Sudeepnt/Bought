"""The desk's Reader interest page: which categories and stories readers stop at, open, read, talk about and share, and how
far down the paper they get. Numbers come from interest_data.py; a number nobody measured is a dash, never a zero."""
from __future__ import annotations

from collections import defaultdict
from html import escape as e

from . import charts as ch
from .charts import num
from .dash_pages import _tip_page, secs, table

CATEGORIES = ("AI", "Technology", "Business", "Founders", "Launches", "Geopolitics")      # the paper's own order
ENOUGH = 20                       # readers who saw a category's stories before its row is coloured and compared
ENOUGH_HERE = 5                   # the same for one place on the page
TOP = 5
RAMP = ("#cce3fd", "#b6d5f8", "#9dc8f7", "#84b9f3", "#6aabf1", "#519ced", "#338ced", "#2370cd")      # one hue, light to dark; dark text on all but the last

pct = lambda v: "–" if v is None else f"{v * 100:.0f}%" if v >= .0995 or v == 0 else f"{v * 100:.1f}%"
brief = lambda v: "–" if v is None else f"{v:.1f}s" if v < 9.95 else secs(round(v))

# column, how it is said, what the tooltip says it is
COLUMNS = (("stopped", "Stopped at it", pct, "of the readers it passed on screen stopped for a second or more"),
           ("looked", "Time on the card", brief, "on the card, per reader who saw it"),
           ("opened", "Opened", pct, "of the readers who saw it opened the story"),
           ("read", "Time inside", brief, "inside the story, per reader who opened it"),
           ("liked", "Liked", pct, "of the readers who saw it reacted or voted"),
           ("talked", "Opened comments", pct, "of the readers who saw it opened its comments"),
           ("shared", "Shared", pct, "of the readers who saw it shared it"),
           ("source", "Went to source", pct, "of the readers who saw it went on to the original article"))

CSS = """
.heat td,.heat th{text-align:center;padding:9px 6px;border-bottom:0;vertical-align:middle}.heat th{white-space:normal;vertical-align:bottom;line-height:1.25;min-width:74px}.heat td{font-variant-numeric:tabular-nums;border:2px solid var(--paper);border-radius:6px;white-space:nowrap}
.heat table{border-collapse:separate;border-spacing:0}.heat th:first-child,.heat td:first-child{text-align:left;position:sticky;left:0;background:var(--paper);font-weight:600;padding-left:2px;z-index:1}.heat td:first-child small{display:block;font-weight:400;font-size:11.5px;color:var(--muted)}
.heat td.few{color:var(--muted)}.heat td.dark{color:#fff}.heat td[data-tip]:hover{outline:2px solid var(--ink);outline-offset:-2px}
.scale{display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:12.5px;color:var(--muted);margin-top:10px}.scale span{display:inline-flex;gap:2px}.scale i{width:18px;height:10px;border-radius:2px}.say{margin:0 0 10px;font-size:14px}
@media (max-width:640px){.heat td,.heat th{font-size:13px}.heat th{font-size:11.5px;min-width:66px}}
"""


def _share(part, whole):
    return None if part is None or not whole else min(part / whole, 1.0)


def rates(facts: list[dict]) -> dict:
    """What readers did per reader who saw these stories. Only stories with a card, from issues where cards were counted."""
    on_page = [f for f in facts if f["tracked"] and f["has_card"]]
    total = lambda key, rows=on_page: sum(f[key] or 0 for f in rows)
    seen, tappable = total("seen"), [f for f in on_page if f["likes"] is not None]
    return {"stories": len(on_page), "seen": seen, "stopped": _share(seen, seen + total("skipped")), "looked": total("dwell_secs") / seen if seen else None,
            "opened": _share(total("seen_open"), seen), "read": total("read_secs") / total("timed") if total("timed") else None,
            "liked": _share(total("likes", tappable), total("seen", tappable)), "talked": _share(total("comments_opened"), seen),
            "shared": _share(total("shares"), seen), "source": _share(total("source_clicks"), seen)}


def by_category(facts: list[dict]) -> list[tuple[str, dict]]:
    groups = defaultdict(list)
    for f in facts:
        groups[f["category"] or "No category"].append(f)
    order = [c for c in CATEGORIES if c in groups] + sorted(c for c in groups if c not in CATEGORIES)
    return [(c, rates(groups[c])) for c in order]


def by_position(facts: list[dict]) -> list[tuple[int, int, float]]:
    """[(place in the paper, readers who saw the story there, average seconds on it)]"""
    seen, dwell = defaultdict(int), defaultdict(float)
    for f in facts:
        if f["tracked"] and f["position"]:
            seen[f["position"]] += f["seen"] or 0
            dwell[f["position"]] += f["dwell_secs"] or 0
    return [(p, seen[p], dwell[p] / seen[p] if seen[p] else 0.0) for p in range(1, max(seen, default=0) + 1)]


def heat(rows: list[tuple[str, dict]]) -> str:
    top = {key: max([r[key] or 0 for _, r in rows if r["seen"] >= ENOUGH], default=0) for key, *_ in COLUMNS}
    out = []
    for name, r in rows:
        cells = [f'<td>{e(name)}<small>{num(r["stories"])} {"story" if r["stories"] == 1 else "stories"}, seen {num(r["seen"])}×</small></td>']
        for key, _, say, means in COLUMNS:
            v = r[key]
            if v is None:
                cells.append(f'<td class="few" data-tip="{e(name)}: {"no story here had anything to tap" if key == "liked" and r["seen"] else "nothing measured yet"}">–</td>')
            elif r["seen"] < ENOUGH:
                cells.append(f'<td class="few" data-tip="{e(name)}: only {num(r["seen"])} readers so far, too few to compare">{say(v)}</td>')
            else:
                step = min(int(v / top[key] * len(RAMP)), len(RAMP) - 1) if top[key] else 0
                paint = f' style="background:{RAMP[step]}"' if v else ""
                cells.append(f'<td{" class=dark" if v and step == len(RAMP) - 1 else ""}{paint} data-tip="{e(name)}: {say(v)} {e(means)}">{say(v)}</td>')
        out.append(f"<tr>{''.join(cells)}</tr>")
    head = "".join(f"<th>{e(label)}</th>" for _, label, *_ in COLUMNS)
    scale = "".join(f'<i style="background:{c}"></i>' for c in RAMP)
    return (f'<div class="wrap heat"><table><tr><th>Category</th>{head}</tr>{"".join(out)}</table></div>'
            f'<div class="scale">less<span>{scale}</span>more, within each column. Grey numbers: fewer than {ENOUGH} readers so far.</div>')


def _depth(depth: list[tuple[int, int]]) -> str:
    if not depth or depth[0][1] < ENOUGH_HERE:
        return '<p class="empty">Too few readers so far.</p>'
    everyone = depth[0][1]
    half = next((p for p, n in depth if n < everyone / 2), None)
    said = f"Half of the readers have stopped before story {half}." if half else f"More than half of the readers get to story {depth[-1][0]}, the furthest anyone went."
    return f'<p class="say">{said}</p>' + ch.columns([(str(p), [n / everyone * 100]) for p, n in depth], [("Readers", ch.S1)],
        lambda k, v: f"Story {k}: {v[0]:.0f}% of readers get this far", "Percent of readers who get to each story, by its place in the paper", width=560)


def _places(places: list[tuple[int, int, float]]) -> str:
    known = [p for p in places if p[1] >= ENOUGH_HERE]
    if not known:
        return '<p class="empty">Too few readers so far.</p>'
    slow = sorted(known, key=lambda p: -p[2])[:3]
    return (f'<p class="say">Longest stops: {", ".join(f"story {p} ({brief(s)})" for p, _, s in slow)}.</p>'
            + ch.columns([(str(p), [s if n >= ENOUGH_HERE else 0]) for p, n, s in places], [("Seconds", ch.S2)],
                         lambda k, v: f"Story {k}: {brief(v[0])} on the card" if v[0] else f"Story {k}: too few readers", "Average seconds on each story's card, by its place in the paper", width=560))


def _top(facts: list[dict], key: str, head: str, say) -> str:
    rows = sorted((f for f in facts if f[key]), key=lambda f: (-f[key], f["issue"], f["title"]))[:TOP]
    return table(["Story", head], [[f'{e(f["title"])}<small>{e(f["category"])} · {e(ch.short_day(f["issue"]))}</small>', say(f)] for f in rows], numeric=(1,), story=0) if rows else ""


def _lists(facts: list[dict]) -> str:
    comments = defaultdict(int)
    for f in facts:
        comments[f["category"] or "No category"] += f["comments"] or 0
    said = sorted(((c, n) for c, n in comments.items() if n), key=lambda x: -x[1])
    lists = [("Most time inside", "reading time", _top(facts, "read_secs", "Total time", lambda f: secs(f["read_secs"]))),
             ("Most opened", "opens", _top(facts, "open_readers", "Readers", lambda f: num(f["open_readers"]))),
             ("Most shared", "shares", _top(facts, "shares", "Shares", lambda f: num(f["shares"]))),
             ("Most comments", "comments", _top(facts, "comments", "Comments", lambda f: num(f["comments"]))),
             ("Comments by category", "", ch.bars(said) if said else "")]
    shown = "".join(f'<div class="card"><h2>{title}</h2>{html}</div>' for title, _, html in lists if html)
    none = [what for _, what, html in lists if what and not html]
    missing = " or ".join([", ".join(none[:-1])] * (len(none) > 1) + none[-1:])
    return (f'<div class="two">{shown}</div>' if shown else "") + (f'<p class="empty">No {missing} yet.</p>' if none else "")


def page(facts: list[dict], depth: list[tuple[int, int]], days: int, since: str | None, date: str, extra: str = "") -> str:
    rng = "".join(f'<a href="/admin/interest?days={d}" class="{"on" if d == days else ""}">{d} days</a>' for d in (7, 30, 90))
    counted = {f["issue"] for f in facts if f["tracked"]}
    issues = {f["issue"] for f in facts}
    films = sum(1 for f in facts if f["tracked"] and not f["has_card"])
    if counted:
        grid = heat(by_category([f for f in facts if f["tracked"]]))
        if films:
            grid += f'<p class="hint" style="margin-top:8px">{num(films)} {"story" if films == 1 else "stories"} told only in a film {"has" if films == 1 else "have"} no card on the page, so {"it is" if films == 1 else "they are"} not in this grid. Opening {"it" if films == 1 else "them"} still counts in the lists below.</p>'
        where = f"""<div class="two"><div class="card"><h2>How far down readers get <small>% of readers, by the story's place in the paper</small></h2>{_depth(depth)}</div>
<div class="card"><h2>Where they slow down <small>seconds on the card, by place</small></h2>{_places(by_position(facts))}</div></div>"""
    else:
        grid = '<p class="empty">No numbers yet. What readers see, pass over and stop at is counted from the first issue published with this page live.</p>'
        where = ""
    told = f"{num(len(issues))} {'issue' if len(issues) == 1 else 'issues'}" + (f", {num(len(counted))} with full counts" if 0 < len(counted) < len(issues) else "")
    body = f"""<div class="row" style="justify-content:space-between;align-items:flex-end"><div><h1>Reader interest</h1><p class="sub">{told}{f" (since {e(ch.short_day(since))})" if since and counted else ""}. All readers together, nobody by name.</p></div><nav class="range" aria-label="Range" style="margin-bottom:14px">{rng}</nav></div>
<div class="card"><h2>What readers do, by category</h2>{grid}</div>
{where}
{_lists(facts)}
{extra}"""
    return _tip_page("Reader interest", "interest", body, date).replace("</style>", CSS + "</style>", 1)
