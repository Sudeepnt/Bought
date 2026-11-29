"""The desk's Sources, Signals and Tips pages. Everything from outside (titles, posts, tips, notes, errors) is escaped."""
from __future__ import annotations

import json

from .admin_pages import e, ist, notes, quote, safe_link, shell
from .config import LANES, ORIGINS, SOURCE_TYPES, WATCH_LISTS

EXTRA_CSS = """<style>
.srcs td{font-size:13.5px}.srcs td:nth-child(6){white-space:nowrap}.srcs small{color:var(--muted)}.pill{display:inline-block;padding:0 7px;border-radius:99px;font-size:11.5px;background:#e6e0d2;color:#4a453c;margin:1px 3px 1px 0}
.pill.on{background:#d7e8dc;color:#215a39}.pill.off{background:#f6dcd6;color:#7c2b1b}.pill.fast{background:#efe3c4;color:#6a4d05}.pill.dev{background:#f6dcd6;color:#7c2b1b}.pill.conf{background:#d7e8dc;color:#215a39}
form.inline{display:inline}form.inline button{border:1px solid #bdb5a4;background:none;border-radius:6px;padding:3px 8px;font:500 12.5px inherit;font-family:inherit;cursor:pointer}
textarea{width:100%;min-height:220px;font:12.5px/1.45 ui-monospace,Menlo,monospace;border:1px solid #bdb5a4;border-radius:7px;padding:8px;background:#fff}
.keys td{vertical-align:middle}.keys input[type=password]{max-width:260px}.two-col{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:4px 18px}
.chk{display:flex;gap:7px;align-items:center;font-weight:500;margin:10px 0 0}.chk input{width:auto}.tl{margin:4px 0 0;padding-left:18px;font-size:12.5px;color:var(--muted)}
.snip{font-size:13px;color:#3c3832;margin:3px 0}.sig{padding:9px 0;border-bottom:1px solid #eee7d9}
</style>"""


def _page(title, active, body):
    return shell(title, active, body).replace("</head>", EXTRA_CSS + "</head>")


def _sel(name, options, current, labels=None, blank=None):
    opts = (f'<option value="">{e(blank)}</option>' if blank is not None else "") + "".join(
        f'<option value="{e(str(o))}"{" selected" if str(o) == str(current) else ""}>{e(str((labels or {}).get(o, o)))}</option>' for o in options)
    return f'<select name="{name}" id="f-{name}">{opts}</select>'


def _tick(name, on, label, hint=""):
    return f'<label class="chk"><input type="checkbox" name="{name}" value="1"{" checked" if on else ""}> {e(label)}</label>' + (f'<p class="hint">{hint}</p>' if hint else "")


ORIGIN_HELP = {"primary": "primary: the company, lab, regulator or status page itself", "newsroom": "newsroom: journalists", "aggregator": "aggregator: people picked it (TLDR, HN)",
               "social": "social: posts (signals, never stories by themselves)", "tip": "tip: a reader sent it"}
TYPE_HELP = {"rss": "rss / atom feed", "sitemap": "sitemap (Google News, or plain with a path)", "tldr": "TLDR daily pages", "hn_api": "Hacker News API",
             "github_rising": "GitHub new and rising (token)", "x": "X (paid, budget)", "reddit": "Reddit (approved apps only)", "bluesky": "Bluesky listener"}


def _key_row(k) -> str:
    if k["set"]:
        where = "on this page" if k["where"] == "desk" else "on the server (bought.env)"
        state = f'<span class="pill on">set {e(k["hint"])}</span> <small>{where}</small>'
    else:
        state = '<span class="pill off">not set</span>'
    if k["also_server"]:
        state += "<br><small>this page's key is used; the server also has one</small>"
    remove = ""
    if k["where"] == "desk":
        remove = f'<form class="inline" method="post" action="/admin/sources/key-clear"><input type="hidden" name="key" value="{e(k["name"])}"><button>Remove</button></form>'
    placeholder = "Replace the key" if k["set"] else "Paste the key"
    help_ = f': {e(k["help"])}' if k["help"] else ""
    return (f'<tr><td><b>{e(k["name"])}</b><br><small>{e(k["label"])}{help_}</small></td><td>{state}</td>'
            f'<td><form method="post" action="/admin/sources/key" class="row" autocomplete="off"><input type="hidden" name="key" value="{e(k["name"])}">'
            f'<input type="password" name="value" placeholder="{placeholder}" autocomplete="new-password" spellcheck="false"><button class="b g">Save</button></form>{remove}</td></tr>')


def _watch_card(name, text, saved) -> str:
    where = "saved here" if saved else f"from pipeline/watch/{name}.yaml"
    reset = '<button class="b g" formaction="/admin/sources/watch-reset">Back to the file</button>' if saved else ""
    return (f'<form method="post" action="/admin/sources/watch" class="card"><h2>{e(name)} <small>{where}</small></h2>'
            f'<input type="hidden" name="list" value="{e(name)}"><textarea name="text" spellcheck="false">{e(text)}</textarea>'
            f'<p class="row" style="margin:8px 0 0"><button class="b">Save {e(name)}</button>{reset}</p></form>')


def sources_page(rows, keys, settings, x_spend, x_events, listener, watch, watch_saved, removed, message="", error="") -> str:
    """rows: per source {src, today, week, last_ok, error, signals, edited}. keys: keys.status() dicts."""
    def status(r):
        s = r["src"]
        p = [f'<span class="pill {"on" if s.enabled else "off"}">{"on" if s.enabled else "off"}</span>', f'<span class="pill">{e(s.origin)}</span>']
        if s.lane == "fast":
            p.append('<span class="pill fast">fast</span>')
        if r["edited"]:
            p.append('<span class="pill">edited here</span>')
        return "".join(p)
    body_rows = []
    for r in rows:
        s = r["src"]
        err = f'<br><small style="color:var(--red)">{e(str(r["error"])[:160])}</small>' if r["error"] else ""
        note = f'<br><small>{e(s.note[:180])}{"…" if len(s.note) > 180 else ""}</small>' if s.note else ""
        key = ""
        if s.key_env:
            st = next((k for k in keys if k["name"] == s.key_env), None)
            key = f'<br><small>key {e(s.key_env)}: {"set" if st and st["set"] else "<b style=color:var(--red)>missing</b>"}</small>'
        per_day = f'{r["week"] / 7:.1f}' if r["week"] else "0"
        body_rows.append(
            f'<tr><td><b>{e(s.name)}</b> <small>{e(TYPE_HELP.get(s.type, s.type))}{" · " + e(s.watch) + " list" if s.watch else ""}</small>{note}{key}{err}</td>'
            f'<td>{status(r)}</td><td class="n">{r["today"]:,}</td><td class="n">{per_day}</td><td class="n">{r["signals"]:,}</td><td>{ist(r["last_ok"])}</td>'
            f'<td style="white-space:nowrap"><a class="b g" style="padding:4px 9px;font-size:12.5px" href="/admin/sources/edit?name={quote(s.name)}">Edit</a> '
            f'<form class="inline" method="post" action="/admin/sources/toggle"><input type="hidden" name="name" value="{e(s.name)}"><input type="hidden" name="enabled" value="{"0" if s.enabled else "1"}"><button>{"Switch off" if s.enabled else "Switch on"}</button></form></td></tr>')
    removed_html = "".join(f'<form class="inline" method="post" action="/admin/sources/reset"><input type="hidden" name="name" value="{e(n)}"><button>Bring back {e(n)}</button></form> ' for n in removed)
    key_rows = "".join(_key_row(k) for k in keys)
    month, daily = x_spend["caps"]
    x_html = (f'<p>X this month: <b>${x_spend["month_usd"]:.2f}</b> of ${month:.2f} ({x_spend["month_reads"]:,} reads) · today ${x_spend["day_usd"]:.2f} of ${daily:.2f}.</p>'
              if month else '<p>X is off: its monthly budget is 0.</p>')
    if x_events:
        x_html += '<p class="hint">' + "<br>".join(f'{ist(ev["at"])}: {e(ev["event"])}' for ev in x_events) + "</p>"
    if listener:
        u = listener["stats"]
        lis = (f'<p>Bluesky listener: last heard {ist(listener["heartbeat_at"])} · kept {u.get("kept", 0):,} of {u.get("received", 0):,} posts · CPU {u.get("cpu_percent", "–")}% · '
               f'memory {u.get("max_rss_mb", "–")} MB · reconnects {u.get("reconnects", 0)}</p>')
    else:
        lis = '<p>Bluesky listener: not running here (on the VPS: <code>systemctl status bought-bluesky</code>; here: <code>python -m pipeline stream bluesky</code>).</p>'
    watch_cards = "".join(_watch_card(name, text, name in watch_saved) for name, text in watch.items())
    body = f"""{notes(message, error)}<div class="row" style="justify-content:space-between"><div><h1>Sources</h1><p class="sub">Where the news comes from. Changes here sit on top of pipeline/sources.live.yaml and apply from the next fetch.</p></div>
<a class="b" href="/admin/sources/edit">Add a source</a></div>
<div class="card"><h2>Fast lane and paid sources</h2><form method="post" action="/admin/sources/settings"><div class="two-col">
<div>{_tick("fast_lane", settings["fast_lane"] == "1", "Poll the fast sources every few minutes", "Only collects: no choosing, rendering or translating. Uses very little CPU.")}
{_tick("fast_lane_in_reader_hours", settings["fast_lane_in_reader_hours"] == "1", "Also during the reader hours", "Off: the fast lane waits like the rest of the background work.")}
{_tick("reddit_approved", settings["reddit_approved"] == "1", "Reddit approved our use", "Tick only with a written approval from Reddit. Without it the Reddit source never runs.")}</div>
<div><label for="xb">X: monthly budget (US$)</label><input id="xb" type="number" min="0" max="10000" step="0.01" name="x_monthly_budget_usd" value="{e(settings["x_monthly_budget_usd"])}"><p class="hint">0 = X is off. Every post read costs money; reads stop at the cap.</p>
<label for="xd">X: daily cap (US$)</label><input id="xd" type="number" min="0" max="10000" step="0.01" name="x_daily_cap_usd" value="{e(settings["x_daily_cap_usd"])}"><p class="hint">0 = the monthly budget spread over the month's days.</p></div></div>
<p style="margin:12px 0 0"><button class="b">Save</button></p></form>{x_html}{lis}</div>
<details class="card sources-panel"><summary><h2>Sources <small>{sum(r["src"].enabled for r in rows)} on of {len(rows)}</small></h2><span class="sources-toggle"><span class="expand">Expand</span><span class="minimize">Minimize</span></span></summary><div class="wrap"><table class="srcs"><tr><th>Source</th><th>Status</th><th class="n">Today</th><th class="n">A day (7 days)</th><th class="n">Signals</th><th>Last success</th><th></th></tr>{"".join(body_rows)}</table></div>
{f'<p class="hint" style="margin-top:10px">Removed: {removed_html}</p>' if removed else ""}</details>
<div class="card"><h2>Keys <small>never shown back: only whether one is set and its last 4 characters</small></h2><div class="wrap"><table class="keys">{key_rows}</table></div>
<form method="post" action="/admin/sources/key" class="row" style="margin-top:10px" autocomplete="off"><input type="text" name="key" placeholder="ANOTHER_KEY_NAME" style="max-width:220px" pattern="[A-Z][A-Z0-9_]{{2,63}}"><input type="password" name="value" placeholder="The key" autocomplete="new-password"><button class="b g">Add a key</button></form>
<p class="hint">Keys saved here live in pipeline/data/source_keys.env (readable by the server only), never in the repo, a backup or "Keep a copy". A source uses a key by its name (Edit → Key).</p></div>
<h2 style="margin-top:20px">Watch lists</h2><p class="sub">The accounts, channels, repositories and feeds some sources read one by one. Public organisations and public figures only.</p>{watch_cards}"""
    return _page("Sources", "sources", body)


def edit_page(src, original, keys, sections, key_status=None, test=None, message="", error="") -> str:
    """src: a Source or None (adding). test: the result of "Check it answers"."""
    v = lambda k, d="": (getattr(src, k, d) if src else d)
    sv = lambda k, d="": str(v(k, d))
    test_html = ""
    if test:
        titles = "".join(f"<li>{e(t)}</li>" for t in test.get("titles") or [])
        test_html = f'<div class="note {"ok" if test["ok"] else "bad"}">{e(test["summary"])}' + (f'<ul style="margin:6px 0 0">{titles}</ul>' if titles else "") + "</div>"
    key_names = [k["name"] for k in keys]
    extra = ('<button class="b g" formaction="/admin/sources/reset">Back to the file\'s version</button>'
             '<button class="b r" formaction="/admin/sources/remove">Remove</button>') if original else ""
    key_hint = f'set {e(key_status["hint"])}: leave empty to keep' if key_status and key_status["set"] else "Paste it here to save it with the source"
    options = "".join(f'<option value="{e(n)}">' for n in key_names)
    body = f"""{notes(message, error)}{test_html}<h1>{"Edit " + e(original) if original else "Add a source"}</h1><p class="sub"><a href="/admin/sources">← All sources</a></p>
<form method="post" action="/admin/sources/save" class="card"><input type="hidden" name="original" value="{e(original or "")}"><div class="two-col"><div>
<label for="f-name">Name</label><input id="f-name" type="text" name="name" maxlength="80" value="{e(sv("name"))}" required>
<label for="f-type">Type</label>{_sel("type", SOURCE_TYPES, v("type", "rss"), TYPE_HELP)}
<label for="f-url">Address</label><input id="f-url" type="text" name="url" value="{e(sv("url"))}" placeholder="https://example.com/feed.xml" required><p class="hint">For a watch-list source, {{}} stands for each entry.</p>
<label for="f-category">Section it starts in</label>{_sel("category", sections, v("category", sections[0] if sections else ""))}
<label for="f-weight">Weight (1 to 5)</label>{_sel("weight", [1, 2, 3, 4, 5], v("weight", 3))}<p class="hint">How strong the source is when stories tie.</p>
<label for="f-origin">Origin</label>{_sel("origin", ORIGINS, v("origin", "newsroom"), ORIGIN_HELP)}<p class="hint">Decides confidence: primary = confirmed, social or tip = developing.</p>
<label for="f-lane">Lane</label>{_sel("lane", LANES, v("lane", "normal"), {"fast": "fast: every few minutes", "normal": "normal: with each intake"})}
</div><div>
{_tick("enabled", v("enabled", True), "Switched on")}
<label for="f-max_per_day">Most stories a day (0 = no limit)</label><input id="f-max_per_day" type="number" min="0" name="max_per_day" value="{e(sv("max_per_day", 0))}">
{_tick("keywords_required", v("keywords_required"), "Only items that match a brief keyword", "For firehoses like arXiv.")}
{_tick("incident", v("incident"), "Status page: keep only real outages")}
{_tick("always_on_brief", v("always_on_brief"), "Everything it sends is on brief (skips the keyword check)")}
{_tick("title_from_summary", v("title_from_summary"), "Headline is Name: summary (bare product names)")}
<label for="f-image_rights">Pictures</label>{_sel("image_rights", ["use", "link_only", "free"], v("image_rights", "use"), {"use": "its picture on its card", "link_only": "never its pictures", "free": "licensed: also in videos"})}
<label for="f-watch">Watch list</label>{_sel("watch", WATCH_LISTS, v("watch"), blank="none: one address")}
<label for="f-path_prefix">Plain sitemap: only under this path</label><input id="f-path_prefix" type="text" name="path_prefix" value="{e(sv("path_prefix"))}" placeholder="/news/">
<label for="f-key_env">Key</label><input id="f-key_env" type="text" name="key_env" list="keynames" value="{e(sv("key_env"))}" placeholder="none, or a name like GITHUB_TOKEN"><datalist id="keynames">{options}</datalist>
<label for="f-key_in">How the key is sent</label><input id="f-key_in" type="text" name="key_in" value="{e(sv("key_in"))}" placeholder="bearer, header:X-Api-Key or query:apikey">
<label for="f-key_value">The key itself (optional)</label><input id="f-key_value" type="password" name="key_value" autocomplete="new-password" placeholder="{key_hint}">
</div></div>
<label for="f-note">Note</label><input id="f-note" type="text" name="note" maxlength="500" value="{e(sv("note"))}" style="max-width:100%">
<p class="row" style="margin:16px 0 0"><button class="b">Save</button><button class="b g" formaction="/admin/sources/test">Check it answers</button>{extra}</p></form>"""
    return _page("Sources", "sources", body)


def _when(c):
    return ist(c.get("first_post_at"))


def signals_page(trending, others, developing, recent, message="", error="") -> str:
    def cluster(c):
        tl = "".join(f'<li>{e(t["what"])}: {ist(t["at"])}, {e(t["who"])}' + (f' · <a href="{safe_link(t["link"])}" target="_blank" rel="noopener noreferrer">link</a>' if t.get("link") else "") + "</li>"
                     for t in c["timeline"])
        links = " ".join(f'<a href="{safe_link(l)}" target="_blank" rel="noopener noreferrer">{e(l[:70])}</a>' for l in c["links"][:3])
        badge = ""
        if c.get("confidence"):
            badge = f'<span class="pill {"dev" if c["confidence"] == "developing" else "conf" if c["confidence"] == "confirmed" else ""}">{e(c["confidence"].title())}</span>'
        amp = (" · amplifiers " + e(", ".join(c["amplifiers"][:5]))) if c["amplifiers"] else ""
        link_div = f'<div class="meta">{links}</div>' if links else ""
        use = (f'<form class="inline" method="post" action="/admin/signals/use"><input type="hidden" name="id" value="{e(c["article_id"])}"><button>Use today</button></form>'
               if c.get("article_id") and c.get("usable") else "")
        return (f'<div class="sig"><b>{e(c["label"])}</b> {badge}<div class="meta">{c["authors"]} authors · velocity {c["velocity"]:g} · first {_when(c)} by {e(c["first_author"])}'
                f'{amp}</div>{link_div}<ul class="tl">{tl}</ul>{use}</div>')
    sig = lambda s: (f'<div class="sig"><span class="pill dev">Developing</span> <b>{e(s["author"])}</b> <small>{e(s["platform"])} · {ist(s["posted_at"])}</small>'
                     f'<p class="snip">{e(s["snippet"])}</p><a href="{safe_link(s["url"])}" target="_blank" rel="noopener noreferrer" class="meta">the post</a></div>')
    body = f"""{notes(message, error)}<h1>Signals</h1><p class="sub">What people are posting about, from Bluesky, Mastodon and (when on) X and Reddit. Posts are signals, never stories: a story built only on posts stays <b>Developing</b> and is never picked by the rules. You can still use it.</p>
<div class="card"><h2>Trending <small>3 or more different authors, still being posted</small></h2>{"".join(cluster(c) for c in trending) or '<p class="empty">Nothing is trending right now.</p>'}</div>
<div class="card"><h2>Developing <small>posts from accounts we follow with no article link and no official source yet</small></h2>{"".join(sig(s) for s in developing) or '<p class="empty">None.</p>'}</div>
<div class="card"><h2>Other clusters</h2>{"".join(cluster(c) for c in others) or '<p class="empty">None.</p>'}</div>
<div class="card"><h2>Latest posts kept</h2>{"".join(sig(s) for s in recent) or '<p class="empty">No posts yet. Start the Bluesky listener or switch on Mastodon.</p>'}</div>"""
    return _page("Signals", "signals", body)


def tips_page(groups, status, counts, message="", error="") -> str:
    tabs = "".join(f'<a class="b {"" if s == status else "g"}" href="/admin/tips?status={s}">{s.title()} ({counts.get(s, 0)})</a>' for s in ("new", "used", "dismissed"))
    def group(g):
        links = "<br>".join(f'<a href="{safe_link(l)}" target="_blank" rel="noopener noreferrer">{e(l[:100])}</a>' for l in g["links"])
        tips = "".join(f'<p class="snip">{ist(t["at"])}{": " + e(t["note"]) if t["note"] else ""}{" · reply to " + e(t["email"]) if t["email"] else ""}</p>' for t in g["tips"][:10])
        acts = "" if status != "new" else (
            f'<form class="inline" method="post" action="/admin/tips/candidate"><input type="hidden" name="key" value="{e(g["key"])}"><button>Make it a candidate</button></form> '
            f'<form class="inline" method="post" action="/admin/tips/status"><input type="hidden" name="key" value="{e(g["key"])}"><input type="hidden" name="status" value="dismissed"><button>Dismiss</button></form>')
        return f'<div class="sig"><b>{e(g["title"] or "Title not read yet")}</b> <small>{e(g["site"] or "")} · {len(g["tips"])} tip{"s" if len(g["tips"]) > 1 else ""}</small><div class="meta">{links}</div>{tips}{acts}</div>'
    body = f"""{notes(message, error)}<h1>Tips</h1><p class="sub">Stories readers sent (POST /api/tip). Never shown to other readers. A tip you use becomes a candidate on Review, marked Developing until an official source or a second origin has it. Reply addresses are deleted after 30 days.</p>
<p class="row">{tabs}</p><div class="card">{"".join(group(g) for g in groups) or '<p class="empty">No tips here.</p>'}</div>
<p class="hint">There is no tip form on the site yet: the site's look is frozen, so the form waits for the owner's go-ahead.</p>"""
    return _page("Tips", "tips", body)


def lead_card(lead) -> str:
    """Dashboard: how often we saw the issue's stories first."""
    if not lead or not lead["stories"]:
        return '<div class="card"><h2>Seen first <small>our first sighting against TLDR, Techmeme and the newsrooms</small></h2><p class="empty">No sightings yet: they start with the first fetch after this update.</p></div>'
    top = "".join(f"<li>{e(n)}: {c}</li>" for n, c in lead["top_sources"]) or "<li>none yet</li>"
    med = f'{lead["median_lead_min"]:g} min' if lead["median_lead_min"] is not None else "–"
    return (f'<div class="card"><h2>Seen first <small>{e(lead["label"])}: our first sighting against TLDR, Techmeme and the newsrooms</small></h2>'
            f'<div class="grid" style="margin-bottom:10px"><div class="stat"><b>{lead["share_first"]:.0%}</b><span>of {lead["stories"]} stories we saw first</span></div>'
            f'<div class="stat"><b>{med}</b><span>median head start</span></div><div class="stat"><b>{lead["only_ours"]}</b><span>only our fast sources had</span></div></div>'
            f'<p class="hint">First to see, most often:</p><ol style="margin:4px 0 0">{top}</ol></div>')


def json_list(v) -> list:
    try:
        return json.loads(v or "[]")
    except ValueError:
        return []
