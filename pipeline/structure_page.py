"""Admin's Structure page: how Bought works, drawn as connected nodes (the owner's own map, 1 January 2027).

Every node shows a real number of the newest edition, and the nodes that have a setting change it here: the forms post to the
same routes as Settings and Social, so a time changed on this page is the time the server works by. All times are UTC.
gather() only reads. The drawing needs no script: nodes are links, and a node's details open with :target.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from html import escape as e
from pathlib import Path

from . import daily_release, desk as dk
from .admin_pages import day, notes, shell
from .charts import num
from .dashboard import NEWS_FILTERS
from .engine import flow as engine
from .engine.features import ORDER

W, H, GX, GY, PAD = 170, 76, 38, 46, 30          # a node, the gaps between nodes, the map's edge

# id, column, row, look, small label, title
NODES = (
    ("bought", 0, 2, "", "", "Bought"),
    ("trigger", 1, 2, "", "starts · UTC", "Trigger time"),
    ("algo", 2, 2, "auto", "automated · no AI", "Scraping algorithm"),
    ("b1000", 3, 2, "pill", "", "1000 news bucket"),
    ("repo", 3, 1, "db", "database", "Data repo"),
    ("accepted", 3, 0, "ok", "", "Accepted"),
    ("rejected", 4, 0, "bad", "", "Rejected"),
    ("b200", 4, 2, "pill", "", "200 news bucket"),
    ("b65", 5, 2, "pick", "", "65 news bucket"),
    ("backup15", 5, 3, "pill", "", "15 news backup"),
    ("ai", 6, 2, "ai", "AI · writing only", "AI solution"),
    ("paraphrase", 6, 1, "", "", "Paraphrase"),
    ("video", 7, 1, "", "", "Video creation"),
    ("today", 7, 2, "db", "database", "Today's news"),
    ("publish", 8, 2, "pill", "", "Publish"),
    ("socials", 9, 1, "pill", "UTC", "Socials"),
    ("newspaper", 9, 3, "pill", "UTC", "Newspaper"),
    ("social_kpis", 10, 0, "", "", "Social KPIs"),
    ("web_kpis", 10, 2, "", "", "Website KPIs"),
    ("emails", 10, 3, "db", "database", "Emails"),
    ("category", 10, 4, "", "", "Category placement"),
    ("deleted", 9, 4, "ask", "", "News deleted?"),
    ("get_backup", 8, 4, "", "", "Get from backup"),
    ("metrics", 11, 1, "db", "database", "Metrics KPIs"),
    ("admin", 12, 1, "here", "", "Admin page"),
)
AT = {k: (c, r) for k, c, r, *_ in NODES}
# The same steps from top to bottom, for a phone: a step, and how far it hangs off the main line
STEPS = (("bought", 0), ("trigger", 0), ("algo", 0), ("b1000", 0), ("repo", 1), ("accepted", 2), ("rejected", 2), ("b200", 0), ("b65", 0), ("backup15", 1), ("ai", 0),
         ("paraphrase", 1), ("video", 1), ("today", 0), ("publish", 0), ("socials", 1), ("social_kpis", 2), ("newspaper", 1), ("web_kpis", 2), ("emails", 2),
         ("category", 2), ("deleted", 2), ("get_backup", 2), ("metrics", 0), ("admin", 1))
GREEN = "#2e7d5b"
# from, to, how the line runs: "h" along a row, "v" along a column, "hv" across then up or down, "split" out to the side and over,
# "up" from the top and over, "top"/"bottom" the long way round above or below the map
EDGES = (("bought", "trigger", "h"), ("trigger", "algo", "h"), ("algo", "b1000", "h"), ("b1000", "b200", "h"), ("b200", "b65", "h"), ("b65", "ai", "h"),
         ("ai", "today", "h"), ("today", "publish", "h"), ("b1000", "repo", "v"), ("repo", "accepted", "v"), ("repo", "rejected", "hv"), ("b65", "backup15", "v"),
         ("ai", "paraphrase", "v"), ("ai", "video", "up"), ("publish", "socials", "split"), ("publish", "newspaper", "split"), ("socials", "social_kpis", "split"),
         ("newspaper", "web_kpis", "split"), ("newspaper", "emails", "h"), ("newspaper", "category", "split"), ("newspaper", "deleted", "v"),
         ("deleted", "get_backup", "h"), ("backup15", "get_backup", "split", GREEN), ("social_kpis", "metrics", "split", GREEN), ("web_kpis", "metrics", "split", GREEN),
         ("metrics", "admin", "h"), ("metrics", "algo", "top", GREEN), ("category", "algo", "bottom", GREEN))

CSS = """
.st-map{overflow:auto;-webkit-overflow-scrolling:touch;border:1px solid var(--rule);border-radius:12px;background:#f7f6f2;margin:0 0 14px;box-sizing:border-box;position:relative;left:50%;transform:translateX(-50%);width:min(calc(100vw - 48px),var(--wide))}.st-in{position:relative}.st-in svg{position:absolute;inset:0;pointer-events:none}
.nd{position:absolute;box-sizing:border-box;border:1px solid #d9dce3;border-radius:10px;background:#fff;padding:7px 11px;text-decoration:none;color:var(--ink);display:flex;flex-direction:column;justify-content:center;gap:2px;box-shadow:0 1px 2px rgba(16,24,40,.06)}
.nd:hover,.nd:focus-visible{border-color:var(--ink);outline:0;box-shadow:0 3px 10px rgba(16,24,40,.14)}.nd small{font-size:9.5px;letter-spacing:.07em;text-transform:uppercase;color:#5b6472;white-space:nowrap}.nd b{font-size:14px;line-height:1.2;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.nd span{font-size:12.5px;color:#344054;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums}.nd.pill{border-radius:999px;padding-left:18px}.nd.auto{background:#f4d9a8;border-color:#cf9a4c}.nd.db{background:#e3f1df;border-color:#a5cfa0}
.nd.ai{background:#bde0e2;border-color:#62aab0}.nd.pick{background:#fbefb6;border-color:#dfc961;border-radius:999px;padding-left:18px}.nd.ok{background:#e3f1df;border:1px dashed #8fbf8a;border-radius:999px;padding-left:18px}.nd.bad{background:#fbe3e6;border:1px dashed #e3a3ad;border-radius:999px;padding-left:18px}
.nd.ask{background:none;border:0;box-shadow:none;align-items:center;text-align:center;padding:0 26px}.nd.ask span{white-space:normal;font-size:11px;line-height:1.15}.nd.here{border-color:#e08a7c;box-shadow:0 0 0 3px #fbe3df}
.st-line{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;margin:0 0 14px}.st-line div{background:#fff;border:1px solid var(--rule);border-radius:10px;padding:9px 12px}.st-line span{display:block;font-size:12.5px;color:var(--muted)}.st-line b{font-size:17px;font-variant-numeric:tabular-nums}
.pn{display:none}.pn:target{display:block;position:fixed;z-index:60;right:18px;top:118px;width:min(430px,calc(100vw - 36px));max-height:calc(100dvh - 140px);overflow:auto;background:#fff;border:1px solid var(--rule);border-radius:14px;box-shadow:0 16px 48px rgba(16,24,40,.22);padding:18px 20px 20px}
.pn h2{margin:0 34px 6px 0;font-size:19px}.pn p{margin:0 0 10px;font-size:14px}.pn .x{position:absolute;right:10px;top:8px;width:36px;height:36px;display:grid;place-items:center;font-size:24px;line-height:1;text-decoration:none;color:var(--muted);border-radius:8px}.pn .x:hover{background:var(--soft);color:var(--ink)}
.pn dl{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px 14px;margin:0 0 12px;font-size:14px}.pn dt{color:var(--muted)}.pn dd{margin:0;font-weight:600;text-align:right;font-variant-numeric:tabular-nums}.pn form{margin-top:12px;border-top:1px solid var(--rule);padding-top:12px}
.pn label{display:block;font-size:13px;font-weight:600;margin:10px 0 4px}.pn input,.pn select{width:100%;font-size:16px}.pn button.b{margin-top:12px;width:100%}.pn .todo{background:var(--soft);border-radius:8px;padding:9px 11px;font-size:13px;color:#344054}.pn .three{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.st-steps,.st-whole{display:none}
@media (max-width:640px){.st-steps{display:block;list-style:none;margin:0 0 6px;padding:0}.st-steps li{position:relative;padding:0 0 0 calc(var(--in)*26px);margin:0 0 22px}.st-steps .nd{position:relative;min-height:58px;padding:9px 14px}
.st-steps li::before{position:absolute;color:#98a0ad;font-size:17px;line-height:1}.st-steps li[data-in="0"]::before{content:"↓";left:22px;top:-20px}.st-steps li:first-child::before{content:none}
.st-steps li:not([data-in="0"])::before{content:"↳";left:calc(var(--in)*26px - 20px);top:18px}.st-steps li:not([data-in="0"]){margin-top:-12px;margin-bottom:22px}.st-steps .loop{color:#2e7d5b;font-size:13.5px;padding:0 2px;margin:-8px 0 18px}.st-steps .loop::before{content:none}
.st-whole{display:block;font-size:15px;margin:6px 0 8px}.pn:target{left:0;right:0;top:auto;bottom:0;width:auto;max-height:72dvh;border-radius:16px 16px 0 0;padding-bottom:calc(20px + env(safe-area-inset-bottom))}.st-map{left:0;transform:none;width:auto;margin-left:-12px;margin-right:-12px;border-radius:0;border-left:0;border-right:0}}
"""

CHECKS = {"unavailable": "The original page could not be opened", "thin_source": "Too little text on the original page", "no_original_timestamp": "No date on the original page",
          "possible_repeated_event": "Same event as another story", "conflicting_original_timestamps": "The dates on the page disagree", "stale_source": "Older than 24 hours",
          "outside_window": "Outside the 24 hours before the paper"}
STATES = {"collecting": "Collecting news", "checking_sources": "Checking the sources", "fetching_context": "Reading the original pages", "awaiting_editorial": "Waiting for the writing",
          "editorial": "Being written", "rendering": "Films being made", "ready": "Ready, waiting for its time", "blocked": "Stopped: needs a look", "held": "Held"}


def _read(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def utc(at: datetime, with_day=False) -> str:
    return at.astimezone(timezone.utc).strftime("%a %H:%M UTC" if with_day else "%H:%M UTC")


def gather(desk, news, stats, settings: dict, date: str, now: datetime) -> dict:
    """Everything the page shows, from what the server already records. Reads only."""
    due, start = dk.due_at(date, settings), dk.start_at(date, settings)
    d = {"date": date, "now": now, "settings": settings, "due": due, "start": start, "ready": due - dk.READY_BEFORE, "stage": dk.stage(desk, date)}
    # the newest edition that has been collected: the coming paper once its work started, else the one before
    d["edition"] = None
    for back in range(4):
        one = (datetime.strptime(date, "%Y-%m-%d") - timedelta(days=back)).strftime("%Y-%m-%d")
        base = daily_release.root_for(one)
        intake = _read(base / "intake-stats.json")
        if not intake:
            continue
        check, record, prep = _read(base / "candidate-check.json") or {}, engine.record(one) or {}, _read(base / "preparation.json") or {}
        swaps = sum(len((_read(p) or {}).get("replacements") or []) for p in (base / "selection-revisions").glob("*/replacement-record.json"))
        d["edition"] = {"date": one, "intake": intake, "available": check.get("available"), "failed": check.get("exclusion_counts") or {},
                        "passed": record.get("passed") if record.get("passed") is not None else len(check.get("dated_candidate_ids") or []) or None,
                        "usable": record.get("usable"), "bucket": record.get("bucket"), "mode": record.get("mode"), "picked": len(record.get("picked") or []),
                        "spares": len((_read(base / "spares.json") or {}).get("spares") or []), "sizes": record.get("sizes") or {},
                        "status": str(prep.get("status") or ""), "detail": str(prep.get("detail") or ""), "selected": prep.get("selected_count"), "swaps": swaps}
        break
    d["repo"] = {k: news.execute(f"SELECT COUNT(*) FROM articles WHERE {where}").fetchone()[0] for k, (_, where) in NEWS_FILTERS.items()}
    # intake-stats.json counts the whole stored pool, so one paper's own numbers are its collection run and the 24 hours it draws from
    d["day"] = None
    if d["edition"]:
        intake = d["edition"]["intake"]
        try:
            until = datetime.strptime(str(intake.get("intake_at") or intake.get("snapshot_at")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            until = now
        one = lambda where: news.execute(f"SELECT COUNT(*) FROM articles WHERE fetched_at>=? AND fetched_at<=? AND ({where})",
                                         (dk.stamp(until - timedelta(hours=24)), dk.stamp(until + timedelta(minutes=5)))).fetchone()[0]
        kept = one("status IN ('new','selected_prime','selected_card','selected_glance','used')")
        left = {label: one(NEWS_FILTERS[k][1]) for k, label in (("off", "Off the subject"), ("duplicate", "Duplicates"), ("old", "Too old"), ("ignored", "Ignored by you"))}
        run = intake.get("scrape") if isinstance(intake.get("scrape"), dict) else {}
        d["day"] = {"kept": kept, "left": left, "stored": kept + sum(left.values()), "read": run.get("items_seen"), "new": run.get("new_items"),
                    "known": run.get("skipped_items"), "feeds": run.get("feeds_attempted"), "feeds_failed": run.get("feeds_failed")}
    since = (now.astimezone(timezone.utc).date() - timedelta(days=6)).isoformat()
    row = stats.execute("SELECT COALESCE(SUM(visitors),0), COALESCE(SUM(reads),0), COALESCE(SUM(shares),0) FROM daily WHERE day>=?", (since,)).fetchone()
    d["web"] = {"visitors": row[0], "reads": row[1], "shares": row[2],
                "parts": stats.execute("SELECT COUNT(DISTINCT story) FROM front WHERE story LIKE '@%' AND day>=?", (since,)).fetchone()[0]}
    from .social import learn as slearn, schedule, store as sst
    sst.migrate(desk)
    cfg = sst.settings(desk)
    release = schedule.next_release(desk, now)
    try:
        slots = schedule.clocks(release, cfg["slots"])
    except ValueError:
        slots = schedule.clocks(release, sst.DEFAULTS["slots"])
    posts = [p for p in sst.posts(desk, limit=200) if p["kind"] == "roundup"]
    newest = max((p["issue"] for p in posts), default=None)
    by = {}
    for p in posts:
        if p["issue"] == newest:
            by[p["status"]] = by.get(p["status"], 0) + 1
    d["social"] = {"release": release, "slots": slots, "on": cfg["auto_post"] == "1", "issue": newest, "by": by, "scored": len(slearn.scored(desk))}
    d["subscribers"] = desk.execute("SELECT COUNT(*) FROM subscribers WHERE status='confirmed'").fetchone()[0]
    model = engine.load_model() or {}
    say = float(model.get("trust") or 0) * float(model.get("proven") or 0)
    cats = model.get("categories") or {}
    clear = say >= 0.2 and len(cats) >= 3 and max(cats.values()) - min(cats.values()) >= 0.2
    d["model"] = {"stories": model.get("stories") or 0, "posts": model.get("posts") or 0, "views": model.get("views") or 0, "say": say, "mode": engine.mode(desk),
                  "least": engine.minimum(desk), "proposed": sorted(ORDER, key=lambda c: (-cats.get(c, 0.0), ORDER.index(c))) if clear else None}
    index = _read(Path(dk.public_dir()) / "issues" / "index.json") or {}
    d["live"] = index.get("latest") if isinstance(index.get("latest"), str) else None
    return d


# ---------- the drawing ----------

def _xy(key: str) -> tuple:
    c, r = AT[key]
    return PAD + c * (W + GX), PAD + 24 + r * (H + GY)


def _path(a: str, b: str, how: str) -> str:
    (ax, ay), (bx, by) = _xy(a), _xy(b)
    amid, bmid = ay + H / 2, by + H / 2
    if how == "h":
        return f"M{ax + W},{amid}H{bx - 5}" if bx > ax else f"M{ax},{amid}H{bx + W + 5}"
    if how == "v":
        return f"M{ax + W / 2},{ay}V{by + H + 5}" if by < ay else f"M{ax + W / 2},{ay + H}V{by - 5}"
    if how == "hv":
        return f"M{ax + W},{amid}H{bx + W / 2}V{by + H + 5}" if by < ay else f"M{ax + W},{amid}H{bx + W / 2}V{by - 5}"
    if how == "up":
        lane = ay - GY / 2
        return f"M{ax + W / 2 + 14},{ay}V{lane}H{bx + W / 2}V{by + H + 5}"
    if how == "split":
        turn = ax + W + GX / 2
        return f"M{ax + W},{amid}H{turn}V{bmid}H{bx - 5}"
    lane = PAD + 4 if how == "top" else _xy("category")[1] + H + 22
    out, into = (ay, by - 5) if how == "top" else (ay + H, by + H + 5)
    shift = 0 if how == "top" else -22
    return f"M{ax + W / 2},{out}V{lane}H{bx + W / 2 + shift}V{into}"


def _said(d: dict) -> dict:
    """The one line under each node's name."""
    ed, m, s = d["edition"] or {}, d["model"], d["social"]
    today = d.get("day") or {}
    state = "Published" if d["stage"] == "live" else STATES.get(ed.get("status", "").split(":")[0], ed.get("status", "").replace("_", " ").capitalize() or "Not started yet")
    out = {
        "bought": "bought.media",
        "trigger": utc(d["start"]),
        "algo": "picks the paper" if m["mode"] == "on" else "only watching",
        "b1000": (f'{num(today["read"])} read · {num(today["new"] or 0)} new' if today.get("read") is not None else f'{num(today["stored"])} stored' if today else "nothing yet"),
        "repo": f'{num(d["repo"][""])} stored in all',
        "accepted": f'{num(today["kept"])} in 24 hours' if today else "–",
        "rejected": f'{num(sum(today["left"].values()))} in 24 hours' if today else "–",
        "b200": (f'{num(ed["passed"])} of {num(ed.get("bucket") or ed.get("available"))} passed' if ed.get("passed") and (ed.get("bucket") or ed.get("available"))
                 else f'{num(ed.get("bucket") or ed.get("available"))} checked' if ed.get("bucket") or ed.get("available") else "–"),
        "b65": f'{num(ed["picked"] + ed["spares"])} picked' if ed.get("picked") else f'{num(ed["selected"])} picked' if ed.get("selected") else "–",
        "backup15": f'{num(ed.get("spares", 0))} ready' if ed else "–",
        "ai": state,
        "paraphrase": "50 stories",
        "video": "3 films · 30 stories",
        "today": "Online" if d["stage"] == "live" else f'ready by {utc(d["ready"])}',
        "publish": utc(d["due"], True),
        "socials": " · ".join(t.strftime("%H:%M") for t in s["slots"]),
        "newspaper": utc(d["due"]),
        "social_kpis": f'{num(s["scored"])} posts with numbers',
        "web_kpis": f'{num(d["web"]["visitors"])} visitors · 7 days',
        "emails": f'{num(d["subscribers"])} subscribers',
        "category": "algorithm suggests" if m["proposed"] else "fixed order",
        "deleted": "picture or source fails",
        "get_backup": f'{num(ed.get("swaps", 0))} swapped' if ed else "–",
        "metrics": f'{num(m["stories"])} stories · {num(m["posts"])} posts',
        "admin": "you are here",
    }
    return out


def drawing(d: dict) -> str:
    said = _said(d)
    width, height = 2 * PAD + 13 * W + 12 * GX, 2 * PAD + 24 + 5 * H + 4 * GY + 26
    lines = "".join(f'<path d="{_path(a, b, how)}" fill="none" stroke="{(rest or ["#aeb4bf"])[0]}" stroke-width="{2 if rest else 1.4}" stroke-linejoin="round" '
                    f'marker-end="url(#{"ag" if rest else "a"})"/>' for a, b, how, *rest in EDGES)
    x, y = _xy("deleted")
    diamond = f'<polygon points="{x + W / 2},{y - 12} {x + W + 4},{y + H / 2} {x + W / 2},{y + H + 12} {x - 4},{y + H / 2}" fill="#fff" stroke="#c3c8d1" stroke-width="1.4"/>'
    marks = ('<defs><marker id="a" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,1L9,5L0,9z" fill="#aeb4bf"/></marker>'
             f'<marker id="ag" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,1L9,5L0,9z" fill="{GREEN}"/></marker></defs>')
    nodes = []
    for key, c, r, look, small, title in NODES:
        x, y = _xy(key)
        nodes.append(f'<a class="nd {look}" href="#p-{key}" style="left:{x}px;top:{y}px;width:{W}px;height:{H}px">'
                     f'{f"<small>{e(small)}</small>" if small else ""}<b>{e(title)}</b><span>{e(said[key])}</span></a>')
    look = {k: (kind, small, title) for k, _, _, kind, small, title in NODES}
    steps = "".join(f'<li data-in="{deep}" style="--in:{deep}"><a class="nd {look[k][0] if look[k][0] != "ask" else ""}" href="#p-{k}">{f"<small>{e(look[k][1])}</small>" if look[k][1] else ""}'
                    f'<b>{e(look[k][2])}</b><span>{e(said[k])}</span></a></li>' for k, deep in STEPS)
    steps = (f'<ol class="st-steps" aria-label="The steps, from top to bottom">{steps}<li class="loop" data-in="0" style="--in:0">↺ Metrics KPIs and Category placement feed the '
             'Scraping algorithm again, for the next paper.</li></ol><h2 class="st-whole">The whole map</h2>')
    return steps + (f'<div class="st-map" id="map" tabindex="0" role="group" aria-label="How Bought works, as connected steps" style="--wide:{width + 2}px"><div class="st-in" style="width:{width}px;height:{height}px">'
            f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" aria-hidden="true">{marks}{lines}{diamond}</svg>{"".join(nodes)}</div></div>')


# ---------- what opens when a node is pressed ----------

def _facts(rows) -> str:
    rows = [(k, v) for k, v in rows if v not in (None, "")]
    return "<dl>" + "".join(f"<dt>{e(str(k))}</dt><dd>{e(str(v))}</dd>" for k, v in rows) + "</dl>" if rows else ""


def _form(action: str, fields: str, button: str = "Save") -> str:
    return f'<form method="post" action="{action}"><input type="hidden" name="back" value="structure">{fields}<button class="b">{e(button)}</button></form>'


MAC = '<p class="todo">The writing and the films are still made on your Mac. If you change a time, tell Codex too, because its own timetable does not move by itself.</p>'


def panels(d: dict) -> str:
    ed, m, s, st = d["edition"] or {}, d["model"], d["social"], d["settings"]
    today, on = d.get("day") or {}, ed.get("date")
    of = f" for the paper of {day(on)}" if on else ""
    lead = int(st["prepare_hours"])
    hours = "".join(f'<option value="{h}"{" selected" if h == lead else ""}>{utc(d["due"] - timedelta(hours=h), True)} · {h} hours before the paper</option>' for h in dk.PREPARE_HOURS)
    slots = "".join(f'<div><label for="v{i}">Video {i}</label><input id="v{i}" type="time" name="video_{i}" value="{t:%H:%M}" required></div>' for i, t in enumerate(s["slots"], 1))
    failed = [(CHECKS.get(k, k.replace("_", " ").capitalize()), num(v)) for k, v in sorted(ed.get("failed", {}).items(), key=lambda kv: -kv[1])]
    order = " → ".join(ORDER)
    out = {
        "bought": ("Bought", f'<p>One daily paper for everyone, at bought.media.</p>{_facts([("Paper online now", day(d["live"]) if d["live"] else "none yet"), ("Next paper", day(d["date"]))])}'
                             '<p><a href="/" target="_blank" rel="noopener">Open the paper</a></p>'),
        "trigger": ("Trigger time", f'<p>When the server starts collecting news for the next paper. Everything after it follows by itself.</p>'
                    f'{_facts([("Collecting starts", utc(d["start"], True)), ("Paper must be ready", utc(d["ready"], True)), ("Paper goes online", utc(d["due"], True))])}'
                    + _form("/admin/settings", f'<label for="ph">Start collecting at</label><select id="ph" name="prepare_hours">{hours}</select>') + MAC),
        "algo": ("Scraping algorithm", '<p>One algorithm, no AI. It decides what is collected first, which stories are checked, and which 65 are picked: 50 for the paper and up to 15 spares. '
                 'It learns from the website and social numbers.</p>'
                 + _facts([("Who picks the stories", "The algorithm" if m["mode"] == "on" else "The usual ranking"), ("Learned from", f'{num(m["stories"])} stories, {num(m["posts"])} posts'),
                           ("Reader interest has", f'{round(100 * m["say"])}% of its full say')])
                 + _form("/admin/settings", f'<label for="em">Who picks the stories</label><select id="em" name="engine_mode"><option value="on"{" selected" if m["mode"] == "on" else ""}>The algorithm</option>'
                         f'<option value="shadow"{" selected" if m["mode"] != "on" else ""}>The usual ranking (the algorithm only watches)</option></select>'
                         f'<label for="el">Fewest stories for every category</label><input id="el" type="number" min="1" max="8" name="engine_min_per_category" value="{e(str(m["least"]))}">')),
        "b1000": ("1000 news bucket", f'<p>What the collection read{of}. 1,000 is the aim; this is what really came.</p>'
                  + _facts([("Items read from the feeds", num(today["read"]) if today.get("read") is not None else "nothing yet" if not today else None),
                            ("New stories stored", num(today["new"]) if today.get("new") is not None else None), ("Already known", num(today["known"]) if today.get("known") is not None else None),
                            ("Feeds read", f'{num(today["feeds"] - (today["feeds_failed"] or 0))} of {num(today["feeds"])}' if today.get("feeds") else None),
                            ("Stored in the 24 hours before", num(today["stored"]) if today else None)])
                  + '<p><a href="/admin/sources">The sources</a> · <a href="/admin/news">All news</a></p>'),
        "repo": ("Data repo", '<p>Every collected story is stored with what happened to it and the rule that decided it. No AI takes part.</p>'
                 + _facts([(label, num(d["repo"][k])) for k, (label, _) in NEWS_FILTERS.items()]) + '<p><a href="/admin/news">Open All news</a></p>'),
        "accepted": ("Accepted", f'<p>Stories stored in the 24 hours before collecting{of} that fit the paper: on the subject, not a duplicate, not too old.</p>'
                     + _facts([("Fit the paper", num(today["kept"]) if today else "–"), ("Passed the source checks", num(ed.get("passed")) if ed.get("passed") else None)])
                     + '<p><a href="/admin/news?show=waiting">See them</a></p>'),
        "rejected": ("Rejected", f'<p>Stories from the same 24 hours that were left out{of}, each by a rule. The source checks on the best 200 come after.</p>'
                     + _facts([*[(k, num(v)) for k, v in (today.get("left") or {}).items()], *[(f"Source check: {k}", v) for k, v in failed]])
                     + '<p><a href="/admin/news?show=off">Off the subject</a> · <a href="/admin/news?show=duplicate">Duplicates</a> · <a href="/admin/news?show=old">Too old</a></p>'),
        "b200": ("200 news bucket", '<p>The best 200, with 20 places kept for each category. Their original pages are opened and checked for a date, enough text and a repeated event.</p>'
                 + _facts([("Could be used", num(ed.get("usable") or ed.get("available")) if ed else "–"), ("Checked first", num(ed.get("bucket")) if ed.get("bucket") else None),
                           ("Passed the checks", num(ed.get("passed")) if ed.get("passed") else None), *failed])),
        "b65": ("65 news bucket", '<p>The algorithm picks these from the stories that passed: every category gets its least number, then the best of the rest, with variety of sources and subjects.</p>'
                + _facts([("For the paper", num(ed.get("picked") or ed.get("selected")) if ed else "–"), ("Spares", num(ed.get("spares")) if ed else None),
                          *[(f"Places planned for {c}", n) for c, n in (ed.get("sizes") or {}).items()]])),
        "backup15": ("15 news backup", '<p>Up to 15 spare stories, written and checked like the others and kept private. A spare only takes the place of a story of its own category.</p>'
                     + _facts([("Ready now", num(ed.get("spares", 0)) if ed else "–"), ("Used in this paper", num(ed.get("swaps", 0)) if ed else None)])),
        "ai": ("AI solution", '<p>AI only writes. It gets the picked stories with their sources and cannot change which stories were picked.</p>'
               + _facts([("Now", _said(d)["ai"]), ("Detail", ed.get("detail", "")[:140] or None)]) + MAC),
        "paraphrase": ("Paraphrase", "<p>For each of the 50 stories: the headline, the description, What happened and Why it matters, in our own words from the original report.</p>"),
        "video": ("Video creation", "<p>Three films of ten stories each, 30 of the 50. Geopolitics first, then business and founders, then AI, technology and launches.</p>"),
        "today": ("Today's news", '<p>The finished paper waits here, private, until its time: 50 stories, three films and Listen.</p>'
                  + _facts([("Paper", day(d["date"])), ("Must be ready by", utc(d["ready"], True)), ("Goes online", utc(d["due"], True)), ("Now", _said(d)["today"])])),
        "publish": ("Publish", '<p>At this time the private paper goes online and the three social videos are planned.</p>'
                    + _facts([("Goes online", utc(d["due"], True)), ("Paper", day(d["date"]))]) + '<p>Change the time under <a href="#p-newspaper">Newspaper</a>.</p>'),
        "socials": ("Socials", '<p>Three videos a day on every connected network, at these UTC times.</p>'
                    + _facts([("Posting", "On" if s["on"] else "Off"), *[(f"Video {i}", utc(t, True)) for i, t in enumerate(s["slots"], 1)], *[(k.capitalize(), num(v)) for k, v in s["by"].items()]])
                    + _form("/admin/social/settings", f'<input type="hidden" name="release_at" value="{s["release"]:%H:%M}"><div class="three">{slots}</div>', "Save the three times")
                    + '<p class="hint" style="margin-top:10px">Times are UTC, in order after the paper goes online. <a href="/admin/social">Open Social</a></p>'),
        "newspaper": ("Newspaper", '<p>When the paper goes online at bought.media, every day.</p>'
                      + _facts([("Goes online", utc(d["due"], True)), ("Collecting starts", utc(d["start"], True))])
                      + _form("/admin/settings", f'<label for="pt">The paper goes online at (UTC)</label><input id="pt" type="time" name="publish_utc" value="{d["due"].astimezone(timezone.utc):%H:%M}" required>')
                      + '<p class="hint" style="margin-top:10px">Collecting and the ready-by time move with it.</p>' + MAC),
        "social_kpis": ("Social KPIs", '<p>The numbers each network gives back for our posts: views, likes, shares, replies and clicks on our link.</p>'
                        + _facts([("Posts with numbers", num(s["scored"])), ("Newest issue posted", day(s["issue"]) if s["issue"] else "none yet")]) + '<p><a href="/admin/social">Open Social</a></p>'),
        "web_kpis": ("Website KPIs", '<p>What readers do on the paper: what they see, open, share, copy, comment on and how long they stay. It is shown as the heat map.</p>'
                     + _facts([("Visitors, 7 days", num(d["web"]["visitors"])), ("Stories opened", num(d["web"]["reads"])), ("Shares", num(d["web"]["shares"])), ("Parts of the paper measured", num(d["web"]["parts"]))])
                     + '<p><a href="/admin/dashboard#map">Open the heat map</a></p>'),
        "emails": ("Emails", '<p>Subscribers get the paper in their own morning.</p>' + _facts([("Subscribed", num(d["subscribers"])), ("Arrives at", f'{st["mail_morning"]} in each reader\'s own time')])
                   + _form("/admin/settings", f'<label for="mm">The email arrives at (each reader\'s own time)</label><input id="mm" type="time" name="mail_morning" value="{e(st["mail_morning"])}" required>')
                   + '<p style="margin-top:10px"><a href="/admin/readers">Open Emails</a></p>'),
        "category": ("Category placement", f'<p>The order of the pages after the front page. Today: {e(order)}.</p>'
                     + (f'<p><b>The algorithm suggests:</b> {e(" → ".join(m["proposed"]))}.</p>' if m["proposed"] else '<p>The algorithm has no suggestion yet: too few readers to tell the categories apart.</p>')
                     + '<p class="todo">Not built yet: the paper still uses the fixed order. The suggestion is shown here first, so it can be watched before it moves anything.</p>'),
        "deleted": ("News deleted?", '<p>When a story cannot run, because its source fails a check or its picture cannot be loaded, a spare of the same category takes its place.</p>'
                    '<p class="todo">Works before the paper goes online. Not built yet: waiting a set number of seconds for a picture, and swapping a story after the paper is online.</p>'),
        "get_backup": ("Get from backup", '<p>The best unused spare of the same category, checked again, takes the place of the story that failed. The change is written down with its reason.</p>'
                       + _facts([("Spares ready", num(ed.get("spares", 0)) if ed else "–"), ("Swapped in this paper", num(ed.get("swaps", 0)) if ed else None)])),
        "metrics": ("Metrics KPIs", '<p>Website and social numbers together. The algorithm reads them once a day, and Home shows them.</p>'
                    + _facts([("Stories with reader numbers", num(m["stories"])), ("Times stories were seen", num(m["views"])), ("Social posts with numbers", num(m["posts"])),
                              ("Reader interest has", f'{round(100 * m["say"])}% of its full say')])
                    + '<p class="todo">Not built yet: one shared table. The numbers are read together, but are still kept in separate files on the server.</p>'),
        "admin": ("Admin page", '<p>This page and Home show the same numbers the algorithm uses.</p><p><a href="/admin/dashboard">Open Home</a></p>'),
    }
    return "".join(f'<section class="pn" id="p-{k}" aria-label="{e(title)}"><a class="x" href="#map" aria-label="Close">×</a><h2>{e(title)}</h2>{body}</section>' for k, (title, body) in out.items())


def page(d: dict, message: str = "", error: str = "") -> str:
    s = d["social"]
    left = (d["due"] - d["now"]).total_seconds()
    line = [("Collecting starts", utc(d["start"], True)), ("Paper ready by", utc(d["ready"], True)), ("Paper online", utc(d["due"], True)),
            *[(f"Video {i}", utc(t, True)) for i, t in enumerate(s["slots"], 1)]]
    strip = "".join(f"<div><span>{e(k)}</span><b>{e(v)}</b></div>" for k, v in line)
    soon = f' It goes online in {int(left // 3600)}h {int(left % 3600 // 60):02d}m.' if left > 0 else ""
    body = (f'{notes(message, error)}<h1>Structure</h1><p class="sub">How Bought works, for the paper of {day(d["date"])}.{soon} Press a step to see its numbers or change its time.</p>'
            f'{drawing(d)}<p class="hint" style="margin-bottom:16px">Move the map sideways to see all of it. Green lines: what feeds the algorithm, and where a spare comes from. '
            f'Every time is UTC, and a time changed here is the time the server works by.</p><div class="st-line">{strip}</div>{panels(d)}')
    return shell("Structure", "structure", f"<style>{CSS}</style>" + body, d["date"])
