"""The engine's part of the admin's Reader interest page. Reads two small files; everything from a feed is escaped."""
from __future__ import annotations

from html import escape as e

from .. import desk as dk
from . import flow, tuning as T
from .features import words


def _learned(model: dict) -> tuple:
    rows = [(k, f["effect"]) for k, f in (model.get("features") or {}).items()
            if f["stories"] >= T.SHOW_STORIES and k.partition(":")[0] in ("cat", "topic", "name", "src")]
    more = [k for k, v in sorted(rows, key=lambda r: -r[1]) if v >= 0.3][:6]
    less = [k for k, v in sorted(rows, key=lambda r: r[1]) if v <= -0.3][:6]
    name = lambda ks: ", ".join(dict.fromkeys(e(words(k)) for k in ks))
    return name(more), name(less)


def _rows(items: list) -> str:
    return "".join(f'<tr><td>{e(s["title"])}<br><small>{e(s["category"])} · {e(s["source"])}</small></td><td>{e(s["why"])}</td></tr>' for s in items[:5])


def _count(items: list) -> dict:
    out = {}
    for s in items:
        out[s["category"]] = out.get(s["category"], 0) + 1
    return out


def section(desk) -> str:
    """HTML for one card. Read only."""
    model, how = flow.load_model() or {}, flow.mode(desk)
    status = ("<b>On.</b> The algorithm picks the stories." if how == "on" else "<b>Watching only.</b> It writes down what it would pick. The paper is still made the usual way.")
    out = f'<div class="card" id="engine"><h2>What the algorithm has learned</h2><p>{status}</p>'
    if not model.get("stories") and not model.get("posts"):
        out += ('<p class="hint">It has not learned from readers yet, because no stories have been counted on the front page so far. Until then it goes by '
                'source trust and freshness, keeps every category in the paper and avoids repeating one source or subject.</p>')
    else:
        more, less = _learned(model)
        out += (f'<p>From {model["stories"]:,} stories in {model["issues"]:,} issue{"s" if model["issues"] != 1 else ""}, seen {model["views"]:,} times. '
                f'{"It also learns from " + format(model["posts"], ",") + " of our own social posts that have numbers. " if model.get("posts") else ""}It keeps some papers aside and guesses what readers liked there. From how often that came true, reader interest now has {round(100 * model["trust"] * model.get("proven", 0))}% of its full say.</p>')
        out += f"<p><b>Readers do more with:</b> {more}</p>" if more else ""
        out += f"<p><b>Readers do less with:</b> {less}</p>" if less else ""
        out += "" if more or less else '<p class="hint">No clear favourites yet.</p>'
    last = next(iter(flow.latest_records()), None)
    r = flow.record(last) if last else None
    if r and r["mode"] == "shadow":
        picked, paper = {s["id"] for s in r["picked"]}, set(r["paper"])
        new = [s for s in r["picked"] if s["id"] not in paper]
        out += f'<h2>{e(dk.datetime.strptime(last, "%Y-%m-%d").strftime("%-d %B"))}: what it would have changed</h2><p>It would have kept {len(picked & paper)} of {len(paper)} stories.</p>'
        for title, items in (("It would have added", new), ("It would have left out", r["left_out"])):
            if items:
                out += f"<h3>{title}</h3><table>{_rows(items)}</table>"
        if r.get("unchecked"):
            out += f'<p class="hint">{r["unchecked"]} of its picks were never opened that day, so some might have failed the source check.</p>'
    elif r:
        out += (f'<h2>{e(dk.datetime.strptime(last, "%Y-%m-%d").strftime("%-d %B"))}: what it picked</h2><p>{len(r["picked"])} stories and {len(r["spares"])} spares, '
                f'from {r["usable"]:,} usable stories: the best {r["bucket"]:,} were checked first, and {r.get("passed", 0):,} passed the source checks.</p>'
                f'<p>{e(", ".join(f"{c} {n}" for c, n in _count(r["picked"]).items()))}</p><table>{_rows(r["picked"])}</table>')
    return out + "</div>"
