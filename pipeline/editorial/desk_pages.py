"""The desk's pages around the editor file: /admin/library-requests, /admin/entities and the recipe themes on Explainers.
Everything from a feed or a paper file is escaped. The one script copies text to the clipboard (allowed by its hash)."""
from __future__ import annotations

from html import escape as e

from .. import admin_pages as pages

COPY_JS = r"""
document.addEventListener("click",ev=>{const b=ev.target.closest("[data-copy]");if(!b)return;const t=document.getElementById(b.dataset.copy);if(!t)return;
navigator.clipboard.writeText(t.value||t.textContent).then(()=>{const o=b.textContent;b.textContent="Copied";setTimeout(()=>b.textContent=o,1500)}).catch(()=>{t.select&&t.select()})});
"""
CSS = """<style>textarea.copy{width:100%;min-height:150px;font:12px/1.5 ui-monospace,Menlo,monospace}</style>"""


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


def recipes_section(rows: list, posters_html: str) -> str:
    if not rows:
        return '<h2>Recipe themes</h2><p class="sub">None used yet. Each editor video brings a new one.</p>'
    dates = "".join(f'<tr><td>{e(r["name"])}</td><td>{e(r["dates"])}</td><td><code>{e(r["hash"][:12])}</code></td></tr>' for r in rows)
    return f'<h2>Recipe themes ({len(rows)})</h2><div class="wrap"><table><tr><th>Name</th><th>Used on</th><th>Recipe</th></tr>{dates}</table></div>{posters_html}'
