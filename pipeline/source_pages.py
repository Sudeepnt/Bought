"""The desk's Sources page: where the news comes from, and the switch for X, the one source that costs money."""
from __future__ import annotations

from urllib.parse import urlsplit

from .admin_pages import e, notes, shell


def _site(url: str) -> str:
    """The site behind a feed address, or "" for a watch list's pattern, which has none of its own."""
    host = urlsplit(url).hostname or ""
    return "" if "{" in host else host.removeprefix("www.")


def x_card(x: dict) -> str:
    """x: on, accounts, budget, spent (adapters.x.spent), error. The key goes in once and is never shown back."""
    names = ", ".join("@" + a for a in x["accounts"])
    money = f'<label for="xb">Most to spend in a month (US$)</label><input id="xb" type="number" name="budget" min="1" max="10000" step="1" required style="max-width:140px" value="{e(x["budget"]) if x["on"] else ""}">'
    if x["on"]:
        s = x["spent"]
        inner = (f'<p><b>On.</b> Posts read today: {s["day_reads"]:,}. About ${s["month_usd"]:.2f} of ${float(x["budget"]):.2f} used this month.</p>'
                 + (f'<div class="note bad">The last read failed: {e(x["error"])}</div>' if x["error"] else "")
                 + f'<form method="post" action="/admin/sources/x"><input type="hidden" name="do" value="budget">{money} <button class="b g">Save</button></form>'
                 '<form method="post" action="/admin/sources/x" style="margin-top:12px"><input type="hidden" name="do" value="off"><button class="b g">Turn X off and remove the key</button></form>')
    else:
        inner = ('<p><b>Off.</b> X charges for reading: about half a US cent for each post. Reading stops when your limit is reached.</p>'
                 '<form method="post" action="/admin/sources/x"><input type="hidden" name="do" value="on"><label for="xk">Bearer token from the X developer console</label>'
                 f'<input id="xk" type="password" name="key" autocomplete="off" spellcheck="false" required style="max-width:420px">{money}<p style="margin:14px 0 0"><button class="b">Turn X on</button></p></form>')
    return f'<div class="card" id="x"><h2>X (Twitter)</h2>{inner}<p class="hint" style="margin-top:12px">Accounts read: {e(names)}. When one of them links to an article, that article joins All news.</p></div>'


def sources_page(rows: list, x: dict, message: str = "", error: str = "") -> str:
    """rows: [(source, [names of the feeds it reads one by one])], only sources that are switched on."""
    items = "".join(
        f'<tr><td><b>{e(s.name)}</b>{f"""<br><small style="color:var(--muted)">{e(", ".join(names))}</small>""" if names else ""}</td><td>{e(_site(s.url))}</td></tr>'
        for s, names in sorted(rows, key=lambda r: r[0].name.lower())) or '<tr><td colspan="2" class="empty">No source is switched on.</td></tr>'
    return shell("Sources", "sources", f"""{notes(message, error)}<h1>Sources</h1><p class="sub">The {len(rows)} places the news comes from.</p>
<div class="card wrap"><table><tr><th>Source</th><th>Site</th></tr>{items}</table></div>{x_card(x)}""")
