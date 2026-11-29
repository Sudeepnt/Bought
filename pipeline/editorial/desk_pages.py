"""The desk's pages for the editor file: the Finalized view's additions (Video toggles, export, import, the publish
gate), /admin/import (the report, previews and holds), /admin/library-requests, /admin/entities and /admin/context.
Everything from a feed or a paper file is escaped. The one script copies text to the clipboard (allowed by its hash)."""
from __future__ import annotations

import json
from html import escape as e

from .. import admin_pages as pages

COPY_JS = r"""
document.addEventListener("click",ev=>{const b=ev.target.closest("[data-copy]");if(!b)return;const t=document.getElementById(b.dataset.copy);if(!t)return;
navigator.clipboard.writeText(t.value||t.textContent).then(()=>{const o=b.textContent;b.textContent="Copied";setTimeout(()=>b.textContent=o,1500)}).catch(()=>{t.select&&t.select()})});
"""
STATUS = {"ready": ("ok", "ready"), "warning": ("warn", "warning"), "needs_fix": ("bad", "needs fix"), "held": ("warn", "held: rule-made text")}
CSS = """<style>.pill{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;font-weight:600}.pill.ok{background:#dcebe0;color:#1f5535}.pill.warn{background:#f5e9c9;color:#6a4d05}
.pill.bad{background:#f6dcd6;color:#7c2b1b}.reasons{margin:4px 0 0;padding-left:18px;font-size:13px}.reasons li.e{color:#7c2b1b}.reasons li.w{color:#6a4d05}
.prev{border-left:3px solid var(--rule);padding:4px 0 4px 12px;margin:8px 0}.prev b{font:600 17px Georgia,serif;display:block}.prev p{margin:4px 0;font-size:14px}.prev ul{margin:4px 0;padding-left:18px;font-size:14px}
textarea.copy{width:100%;min-height:150px;font:12px/1.5 ui-monospace,Menlo,monospace}.inline{display:inline}.inline button{font-size:12.5px;padding:4px 9px}
.thumbs{display:flex;flex-wrap:wrap;gap:10px}.thumbs figure{margin:0;width:200px;font-size:12px}.thumbs img{width:200px;height:130px;object-fit:cover;border-radius:6px;background:#ddd6c8;display:block}</style>"""


def form(path, label, date, cls="b", hidden=None, confirm=""):
    extra = "".join(f'<input type="hidden" name="{e(k)}" value="{e(str(v))}">' for k, v in (hidden or {}).items())
    click = f' onclick="return confirm({e(json.dumps(confirm), quote=True)})"' if confirm else ""
    return f'<form method="post" action="/admin{path}" class="inline"><input type="hidden" name="date" value="{e(date)}">{extra}<button class="{cls}"{click}>{e(label)}</button></form>'


def final_block(date, stage, stories, picks, limit, ed_state, gate, blockers, context, job, video_auto) -> tuple:
    """(notes above the buttons, the buttons, the story table) for the Finalized view."""
    rows = []
    for n, s in enumerate(stories, 1):
        on = s["id"] in picks
        toggle = ""
        if stage in ("finalized", "failed"):
            toggle = form("/video", "Video ✓" if on else "Video", date, "b" if on else "b g", {"id": s["id"], "on": "0" if on else "1"})
        elif on:
            toggle = '<span class="pill ok">Video</span>'
        ctx = context.get(s["id"])
        text = "–" if ctx is None else ("thin" if ctx["thin"] else f"{ctx['words']} words")
        rows.append(f'<tr><td class="n">{n}</td><td><a href="{pages.safe_link(s["link"])}" target="_blank" rel="noopener noreferrer">{e(s["title"])}</a></td>'
                    f'<td>{e(s["section"])}</td><td>{e(s["source"])}</td><td class="n">{e(text)}</td><td>{toggle}</td></tr>')
    table = ('<div class="card wrap"><table><tr><th class="n">#</th><th>Story</th><th>Section</th><th>Source</th><th class="n">Article text</th><th>Video</th></tr>'
             + ("".join(rows) or '<tr><td colspan="6" class="empty">No list for this date.</td></tr>') + "</table></div>")
    if stage not in ("finalized", "failed"):
        return "", "", table
    info = ""
    if not picks:
        info += ('<div class="note warn">No videos chosen for this issue.' + (" The setting video_auto is on, so the first stories will get videos." if video_auto else
                 " Tick Video on up to " + str(limit) + " stories, or publish without videos.") + "</div>")
    else:
        info += f'<div class="note ok">{len(picks)} of at most {limit} stories get a video.</div>'
    fetched = sum(1 for s in stories if s["id"] in context)
    if fetched < len(stories):
        info += f'<div class="note warn">Article text fetched for {fetched} of {len(stories)} stories. The briefing needs it. {"It is being fetched now." if job and job["kind"] == "context" else ""}</div>'
    if blockers:
        info += '<div class="note bad"><b>Export is blocked:</b><ul class="reasons">' + "".join(f"<li>{e(b)}</li>" for b in blockers) + "</ul></div>"
    status = ed_state["status"] if ed_state else "none"
    if status == "checked":
        info += f'<div class="note ok">Editor file imported. <a href="/admin/import?date={e(date)}">See the report</a>.</div>'
    elif status == "exported":
        info += f'<div class="note warn">Bundle exported. Give it to Claude, then <a href="/admin/import?date={e(date)}">import the paper file</a>.</div>'
    elif status == "skipped":
        info += '<div class="note warn">Publishing without the editor file: readers get the rule-made text.</div>'
    ok, why = gate
    info += f'<p class="sub">Publish: {e(why)}.</p>'
    buttons = form("/context-fetch", "Fetch article text", date, "b g")
    if not blockers:
        buttons += form("/export", "Export bundle", date, "b g", {"parts": 1}) + form("/export", "Export in 2 parts", date, "b g", {"parts": 2})
    buttons += f'<a class="b g" href="/admin/import?date={e(date)}">Import paper file</a>'
    if status != "skipped":
        buttons += form("/publish-without", "Publish without editor file", date, "b g", confirm="Publish with the rule-made text, without the editor's file?")
    if ed_state and ed_state["export_id"]:
        buttons += f'<a class="b g" href="/admin/editorial/file?date={e(date)}&name=zip">Download the last bundle</a>'
    return info, buttons, table


def _preview(ps: dict, bs: dict) -> str:
    if not ps:
        return ""
    gist = "".join(f"<li>{e(x)}</li>" for x in ps.get("gist") or [])
    body = "".join(f"<p>{e(x)}</p>" for x in ps.get("body") or [])
    quotes = "".join(f"<p>“{e(q['text'])}” — {e(q['speaker'])}</p>" for q in bs.get("quote_candidates", []) if q["id"] in (ps.get("quote_ids") or []))
    front = f" · front page: {ps['front']}" if ps.get("front") else ""
    return (f'<div class="prev"><small>{e(str(ps.get("section")))} · rank {e(str(ps.get("rank")))}{e(front)} · {e(ps.get("kick", ""))}</small><b>{e(ps.get("t", ""))}</b>'
            f'<p>{e(ps.get("dek", ""))}</p>{"<ul>" + gist + "</ul>" if gist else ""}{body}{quotes}{"<p><i>Why it matters:</i> " + e(ps["why"]) + "</p>" if ps.get("why") else ""}</div>')


def import_page(date, briefing, ed_state, report, holds, posters, message, error) -> str:
    form_html = (f'<form method="post" action="/admin/import" enctype="multipart/form-data" class="card"><input type="hidden" name="date" value="{e(date)}">'
                 '<label for="f">Paper file(s): paper.json, or several (parts, fix files). Stories are merged by id, the later file wins.</label>'
                 '<input id="f" type="file" name="file" accept=".json,application/json" multiple required>'
                 '<label><input type="checkbox" name="replace" value="1"> Start over (forget what was imported before)</label>'
                 '<div class="row" style="margin-top:10px"><button class="b">Check and import</button></div></form>')
    if not briefing:
        body = f'{pages.notes(message, error)}<h1>Import: {pages.day(date)}</h1><div class="note warn">Export the bundle first (Publish page), then import what the editor returns.</div>'
        return pages.shell("Import", "final", CSS + body, date)
    head = f'{pages.notes(message, error)}<div class="row" style="justify-content:space-between"><div><h1>Import: {pages.day(date)}</h1><p class="sub">{len(briefing["stories"])} stories in the briefing · <a href="/admin/final?date={e(date)}">back to Publish</a></p></div></div>'
    if not report:
        return pages.shell("Import", "final", CSS + head + form_html, date)
    by_id = {s["id"]: s for s in briefing["stories"]}
    paper = {s["id"]: s for s in (json.loads(ed_state["paper_json"]) if ed_state and ed_state["paper_json"] else {}).get("stories", []) if isinstance(s, dict)}
    counts = {}
    rows = []
    for s in briefing["stories"]:
        r = report["stories"].get(s["id"])
        status = "held" if s["id"] in holds else (r["status"] if r else "needs_fix")
        counts[status] = counts.get(status, 0) + 1
        cls, label = STATUS[status]
        reasons = "".join(f'<li class="e">{e(x)}</li>' for x in (r or {}).get("errors", ["not in the file: the rule-made text will be used"]))
        reasons += "".join(f'<li class="w">{e(x)}</li>' for x in (r or {}).get("warnings", []))
        reasons += "".join(f"<li>{e(x)}</li>" for x in (r or {}).get("fixes", []))
        held = s["id"] in holds
        hold = form("/import/hold", "Release" if held else "Hold", date, "b g", {"id": s["id"], "on": "0" if held else "1"}) if r else ""
        poster = posters.get(s["id"], "")
        vid = f' · video ~{report.get("seconds", {}).get(s["id"], 0):g} s' if s["id"] in report.get("seconds", {}) else (" · Video (no plan)" if s.get("video") else "")
        rows.append(f'<div class="story"><div><h3>{e((paper.get(s["id"]) or {}).get("t") or s["title_original"])}</h3>'
                    f'<div class="meta"><span class="pill {cls}">{e(label)}</span> {e(s["source"]["name"])}{e(vid)}</div>'
                    f'{"<ul class=reasons>" + reasons + "</ul>" if reasons else ""}{_preview(paper.get(s["id"]), s)}{poster}</div><div class="acts">{hold}</div></div>')
    issue = report.get("issue", {})
    top = ""
    if issue.get("errors"):
        top += '<div class="note bad"><b>The paper as a whole:</b><ul class="reasons">' + "".join(f"<li>{e(x)}</li>" for x in issue["errors"]) + "</ul>The editor's placement is not used until this is fixed (today's rules place the stories); their text still is, story by story.</div>"
    th = report.get("themes", {})
    summary = " · ".join(f"{n} {STATUS[k][1]}" for k, n in counts.items())
    top += f'<div class="note {"ok" if report.get("ok") else "warn"}">{e(summary)}. Videos: {th.get("videos", 0)}, new theme recipes {th.get("new", 0)}, presets {th.get("preset", 0)} ({int(th.get("share", 0) * 100)}%).</div>'
    from . import check as ck
    fix = ck.fix_request(report)
    fixbox = (f'<div class="card"><h2>Copy fix request</h2><p class="sub">Paste this into the chat with the editor (with DAILY-PROMPT.txt), then import the file it returns. Only the listed stories change.</p>'
              f'<textarea class="copy" id="fixreq" readonly>{e(fix)}</textarea><div class="row"><button type="button" class="b g" data-copy="fixreq">Copy</button></div></div>') if fix != "Nothing to fix." else ""
    body = head + top + fixbox + form_html + f'<div class="card"><h2>Stories</h2>{"".join(rows)}</div>'
    return pages.shell("Import", "final", CSS + body + f"<script>{COPY_JS}</script>", date)


def library_requests_page(requests: list, prompt: str) -> str:
    rows = "".join(f'<tr><td>{e(r["date"])}</td><td>{e(r.get("type", ""))}</td><td>{e(r.get("name", ""))}</td><td>{e(r.get("why", ""))}</td><td>{e(", ".join(r.get("used_by", [])))}</td><td>{e(r.get("used_instead", ""))}</td></tr>' for r in requests)
    body = (f'<h1>Library requests</h1><p class="sub">What the editor needed and the library lacked, from every imported paper file, newest first.</p>'
            f'<div class="card"><h2>Copy build prompt</h2><textarea class="copy" id="buildprompt" readonly>{e(prompt)}</textarea><div class="row"><button type="button" class="b g" data-copy="buildprompt">Copy</button></div></div>'
            f'<div class="card wrap"><table><tr><th>Date</th><th>Type</th><th>Name</th><th>Why</th><th>Used by</th><th>Used instead</th></tr>{rows or "<tr><td colspan=6 class=empty>Nothing requested yet.</td></tr>"}</table></div>')
    return pages.shell("Library requests", "explainers", CSS + body + f"<script>{COPY_JS}</script>")


def build_prompt(requests: list) -> str:
    if not requests:
        return "Nothing to build yet."
    lines = ["Add these to Bought's explainer library (pipeline/explainer/library/), following pipeline/explainer/README.md. Drawings are line art "
             "with named parts and anchors, coloured only by the theme's tokens; library images need an `about` sentence and a CC0 / CC BY / CC BY-SA or own licence; "
             "portraits use `python -m pipeline explainer portrait add` with a public-domain or CC photo. Add tests and samples as for the existing items.", ""]
    seen = set()
    for r in requests:
        key = (r.get("type"), (r.get("name") or "").lower())
        if key in seen:
            continue
        seen.add(key)
        lines.append(f"- {r.get('type')}: {r.get('name')} — {r.get('why')} (asked {r['date']}, used {r.get('used_instead') or 'nothing'} instead)")
    return "\n".join(lines)


def _options(current: str) -> str:
    return "".join(f'<option{" selected" if current == k else ""}>{k}</option>' for k in ("person", "company", "place"))


def entities_page(rows: list, message: str, error: str) -> str:
    items = "".join(
        f'<tr><td>{e(r["name"])}</td><td>{e(r["kind"])}</td><td class="n">{r["seen"]}</td><td>{e(r["last_seen"] or "")}</td>'
        f'<td><form method="post" action="/admin/entity-note" class="row"><input type="hidden" name="name" value="{e(r["name"])}">'
        f'<select name="kind">{_options(r["kind"])}</select>'
        f'<input type="text" name="note" value="{e(r["note"])}" placeholder="One line: who or what this is" maxlength="200"><button class="b g">Save</button></form></td></tr>' for r in rows)
    body = (f'{pages.notes(message, error)}<h1>People and companies</h1><p class="sub">Names found in stories, most seen first. The note goes into the briefing whenever the name appears, so the editor knows who they are.</p>'
            f'<div class="card wrap"><table><tr><th>Name</th><th>Kind</th><th class="n">Stories</th><th>Last seen</th><th>Note</th></tr>{items or "<tr><td colspan=5 class=empty>No names yet: they are found when article text is fetched.</td></tr>"}</table></div>')
    return pages.shell("People and companies", "explainers", CSS + body)


def context_page(date, stories, message, error) -> str:
    """The final list's pictures, with the owner's "I have the right to use this" for each."""
    cards = []
    for s in stories:
        figs = "".join(
            f'<figure><img src="/admin/editorial/thumb?id={e(i["id"])}" alt="" loading="lazy"><div><b>{e(i["id"])}</b> · {i["w"] or "?"}×{i["h"] or "?"} · '
            f'<span class="pill {"ok" if i["license_status"] != "unknown" else "warn"}">{e(i["license_status"])}</span></div><div>{e(i["alt"] or i["caption"] or "")[:90]}</div>'
            + (form("/image-clear", "I have the right to use this" if i["license_status"] == "unknown" else "Take back", date, "b g", {"id": i["id"], "on": "1" if i["license_status"] == "unknown" else "0"}) if i["license_status"] != "free" else "")
            + "</figure>" for i in s["images"])
        cards.append(f'<div class="card"><h2>{e(s["title"])}</h2><p class="sub">{e(s["source"])} · {e(s["text"])}</p><div class="thumbs">{figs or "<p class=empty>No pictures.</p>"}</div></div>')
    body = (f'{pages.notes(message, error)}<h1>Pictures and article text: {pages.day(date)}</h1><p class="sub">A story\'s own picture can be used in a video only when its source is '
            f'licensed (free) or you have cleared it here, and the setting explainer_source_images is on. <a href="/admin/final?date={e(date)}">Back to Publish</a></p>' + "".join(cards))
    return pages.shell("Pictures", "final", CSS + body, date)


def recipes_section(rows: list, posters_html: str) -> str:
    if not rows:
        return '<h2>Recipe themes</h2><p class="sub">None used yet. Each editor video brings a new one.</p>'
    dates = "".join(f'<tr><td>{e(r["name"])}</td><td>{e(r["dates"])}</td><td><code>{e(r["hash"][:12])}</code></td></tr>' for r in rows)
    return f'<h2>Recipe themes ({len(rows)})</h2><div class="wrap"><table><tr><th>Name</th><th>Used on</th><th>Recipe</th></tr>{dates}</table></div>{posters_html}'
