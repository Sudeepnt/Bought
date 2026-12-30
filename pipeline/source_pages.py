"""The desk's Sources page: where the news comes from, and nothing else."""
from __future__ import annotations

from urllib.parse import urlsplit

from .admin_pages import e, shell


def _site(url: str) -> str:
    """The site behind a feed address, or "" for a watch list's pattern, which has none of its own."""
    host = urlsplit(url).hostname or ""
    return "" if "{" in host else host.removeprefix("www.")


def sources_page(rows: list) -> str:
    """rows: [(source, [names of the feeds it reads one by one])], only sources that are switched on."""
    items = "".join(
        f'<tr><td><b>{e(s.name)}</b>{f"""<br><small style="color:var(--muted)">{e(", ".join(names))}</small>""" if names else ""}</td><td>{e(_site(s.url))}</td></tr>'
        for s, names in sorted(rows, key=lambda r: r[0].name.lower())) or '<tr><td colspan="2" class="empty">No source is switched on.</td></tr>'
    return shell("Sources", "sources", f"""<h1>Sources</h1><p class="sub">The {len(rows)} places the news comes from.</p>
<div class="card wrap"><table><tr><th>Source</th><th>Site</th></tr>{items}</table></div>""")
