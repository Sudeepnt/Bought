"""Reports: the numbers of one period on one page, for the owners (the owner and his co-founder, 1 January 2027).

Admin, Settings, Reports: today, 7, 30 or 90 days (UTC days), each against the period before it. The goal numbers stand first:
how many people visit, how many of those visits came from the newsletter, how many are subscribed. Below them: where visits
come from, the newsletter, the news from collected to published, what readers do per category, social, the machine, and money.
Everything is read from what the server already records, except money: nobody reports costs to the server, so those are
typed in by the month (desk.db, money). Nothing here is estimated, and a number nobody measures is said to be missing.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone
from html import escape as e

from . import admin_pages as pages, charts as ch, dash_pages, dashboard as dash, desk as dk, interest_data
from .charts import num

PERIODS = (("1", "Today"), ("7", "7 days"), ("30", "30 days"), ("90", "90 days"))
ITEMS = (("server", "Server and domain", "cost"), ("mail", "Email service", "cost"), ("ai", "AI subscriptions", "cost"), ("other", "Other costs", "cost"),
         ("ads", "Advertising revenue", "revenue"), ("subs", "Subscription revenue", "revenue"))
SCHEMA = "CREATE TABLE IF NOT EXISTS money (month TEXT NOT NULL, item TEXT NOT NULL, amount REAL NOT NULL, PRIMARY KEY (month, item));"
NOT_MEASURED = ("Newsletter opens: the emails carry no tracking picture, so only visits from the newsletter are counted.",
                "Cost per AI step: the writing is done outside the server, which sees no token counts. Costs are typed in by the month.",
                "Uptime in percent: the server does not keep an uptime log. Failed jobs and the last backup are shown instead.")


def save_money(desk, month: str, values: dict) -> None:
    datetime.strptime(month, "%Y-%m")
    desk.executescript(SCHEMA)
    for key, _, _ in ITEMS:
        raw = str(values.get(key, "")).strip().replace(",", "")
        if raw == "":
            desk.execute("DELETE FROM money WHERE month=? AND item=?", (month, key))
            continue
        amount = float(raw)
        if not 0 <= amount < 1e9:
            raise ValueError("an amount is between 0 and a billion")
        desk.execute("INSERT INTO money VALUES (?,?,?) ON CONFLICT(month, item) DO UPDATE SET amount=excluded.amount", (month, key, round(amount, 2)))
    desk.commit()


def money(desk, month: str) -> dict:
    desk.executescript(SCHEMA)
    have = {r["item"]: r["amount"] for r in desk.execute("SELECT item, amount FROM money WHERE month=?", (month,))}
    cost = sum(v for k, v in have.items() if k in {i for i, _, kind in ITEMS if kind == "cost"})
    revenue = sum(v for k, v in have.items() if k in {i for i, _, kind in ITEMS if kind == "revenue"})
    return {"month": month, "have": have, "cost": cost, "revenue": revenue, "entered": bool(have)}


def _span(today: str, days: int) -> tuple:
    """(first day, last day) of this period and of the one before it."""
    end = datetime.strptime(today, "%Y-%m-%d")
    first = end - timedelta(days=days - 1)
    return first.strftime("%Y-%m-%d"), today, (first - timedelta(days=days)).strftime("%Y-%m-%d"), (first - timedelta(days=1)).strftime("%Y-%m-%d")


def _stamp(day: str, end=False) -> str:
    at = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc) + (timedelta(days=1) if end else timedelta())
    return dk.stamp(at)


def _issues(first: str, last: str) -> list:
    """The papers put online in these days: [(date, page)]."""
    out = []
    for path in sorted((dk.public_dir() / "issues").glob("*/issue.json")):
        if first <= path.parent.name <= last:
            try:
                page = json.loads(path.read_text())
            except (OSError, ValueError):
                continue
            if isinstance(page, dict):
                out.append((path.parent.name, page))
    return out


def gather(desk, news, stats, now: datetime, days: int) -> dict:
    today = dash.ist_day(now)
    first, last, before_first, before_last = _span(today, days)
    one = lambda db, sql, args=(): db.execute(sql, args).fetchone()[0] or 0
    def people(a, b):
        r = stats.execute("SELECT COALESCE(SUM(visitors),0) v, COALESCE(SUM(new_visitors),0) n, COALESCE(SUM(visits),0) s, COALESCE(SUM(reads),0) r, COALESCE(SUM(shares),0) sh FROM daily WHERE day BETWEEN ? AND ?", (a, b)).fetchone()
        mail = one(stats, "SELECT SUM(n) FROM dims WHERE dim='from' AND value='Newsletter' AND day BETWEEN ? AND ?", (a, b))
        return {"visitors": r["v"], "new": r["n"], "visits": r["s"], "opens": r["r"], "shares": r["sh"], "mail": mail}
    cur, prev = people(first, last), people(before_first, before_last)
    came = [(r["value"], r["n"]) for r in stats.execute("SELECT value, SUM(n) n FROM dims WHERE dim='from' AND day BETWEEN ? AND ? GROUP BY value ORDER BY n DESC", (first, last))]
    a, b = _stamp(first), _stamp(last, True)
    pa, pb = _stamp(before_first), _stamp(before_last, True)
    subs = {"now": one(desk, "SELECT COUNT(*) FROM subscribers WHERE status='confirmed'"),
            "joined": one(desk, "SELECT COUNT(*) FROM subscribers WHERE confirmed_at >= ? AND confirmed_at < ?", (a, b)),
            "joined_before": one(desk, "SELECT COUNT(*) FROM subscribers WHERE confirmed_at >= ? AND confirmed_at < ?", (pa, pb)),
            "left": one(desk, "SELECT COUNT(*) FROM subscribers WHERE unsubscribed_at >= ? AND unsubscribed_at < ?", (a, b))}
    sent = desk.execute("SELECT COALESCE(SUM(status='sent'),0) sent, COALESCE(SUM(status='failed'),0) failed FROM email_log WHERE at >= ? AND at < ?", (a, b)).fetchone()
    mail = {"sent": sent["sent"], "failed": sent["failed"], "visits": cur["mail"], "left": subs["left"],
            "rate": round(100 * cur["mail"] / sent["sent"], 1) if sent["sent"] else None}
    # the news, from collected to published
    from .structure_page import KEPT, LEFT
    window = "fetched_at >= ? AND fetched_at < ?"
    collected = one(news, f"SELECT COUNT(*) FROM articles WHERE {window}", (a, b))
    papers = _issues(first, last)
    flow = {"collected": collected, "kept": one(news, f"SELECT COUNT(*) FROM articles WHERE {window} AND ({KEPT})", (a, b)),
            "left": [(name, one(news, f"SELECT COUNT(*) FROM articles WHERE {window} AND {cond}", (a, b))) for name, cond in LEFT],
            "papers": len(papers), "published": sum(len(p.get("stories") or []) for _, p in papers),
            "sources": one(news, f"SELECT COUNT(DISTINCT source) FROM articles WHERE {window}", (a, b))}
    flow["rate"] = round(100 * flow["published"] / collected, 1) if collected >= flow["published"] > 0 else None      # a paper can hold stories collected before these days
    # what readers do, by category (the papers of these days)
    cats = {}
    try:
        facts = [f for f in interest_data.story_facts(max(days, 1) + 1, now) if first <= f["issue"] <= last]
    except Exception:
        facts = []
    for f in facts:
        c = cats.setdefault(f["category"] or "Other", {"stories": 0, "seen": 0, "opens": 0, "secs": 0.0, "shares": 0, "copied": 0})
        c["stories"] += 1
        for key, src in (("seen", "seen"), ("opens", "opens"), ("secs", "read_secs"), ("shares", "shares"), ("copied", "copied")):
            c[key] += f.get(src) or 0
    try:
        depth = interest_data.depth(max(days, 1) + 1, now)
    except Exception:
        depth = []
    # social
    social = []
    try:
        rows = desk.execute("""SELECT p.platform, SUM(p.status='posted') posted, SUM(p.status='failed') failed, SUM(p.status IN ('planned','due')) waiting,
                   SUM((SELECT m.views FROM social_metrics m WHERE m.post_id=p.id ORDER BY m.at DESC LIMIT 1)) views,
                   SUM((SELECT m.likes FROM social_metrics m WHERE m.post_id=p.id ORDER BY m.at DESC LIMIT 1)) likes,
                   SUM((SELECT m.shares FROM social_metrics m WHERE m.post_id=p.id ORDER BY m.at DESC LIMIT 1)) shares,
                   SUM((SELECT m.replies FROM social_metrics m WHERE m.post_id=p.id ORDER BY m.at DESC LIMIT 1)) replies
            FROM social_posts p WHERE p.scheduled_at >= ? AND p.scheduled_at < ? GROUP BY p.platform ORDER BY p.platform""", (a, b)).fetchall()
        social = [dict(r) for r in rows]
    except Exception:                                   # a desk that has never planned a post has no such tables
        social = []
    jobs = {r["status"]: r["n"] for r in desk.execute("SELECT status, COUNT(*) n FROM jobs WHERE started_at >= ? AND started_at < ? GROUP BY status", (a, b))}
    machine = {"runs": one(desk, "SELECT COUNT(*) FROM runs WHERE at >= ? AND at < ?", (a, b)), "jobs": sum(jobs.values()),
               "failed": jobs.get("failed", 0) + jobs.get("stopped", 0), **dash.server(desk, now)}
    cash = money(desk, today[:7])
    cash["per_story"] = round(cash["cost"] / flow["published"], 2) if days >= 28 and cash["entered"] and flow["published"] else None
    return {"days": days, "first": first, "last": last, "now": now, "cur": cur, "prev": prev, "came": came, "subs": subs, "mail": mail, "flow": flow,
            "cats": sorted(cats.items(), key=lambda kv: -kv[1]["opens"]), "depth": depth, "social": social, "machine": machine, "money": cash,
            "mail_share": round(100 * cur["mail"] / cur["visits"], 1) if cur["visits"] else None}


def rows(d: dict) -> list:
    """The report as plain rows (section, what, number): the download, and what the page's tables are built from."""
    c, f, m, s = d["cur"], d["flow"], d["mail"], d["subs"]
    out = [("Goal", "Visitors", c["visitors"]), ("Goal", "Visits", c["visits"]), ("Goal", "Visits from the newsletter", c["mail"]), ("Goal", "Subscribed now", s["now"]),
           ("Readers", "New visitors", c["new"]), ("Readers", "Stories opened", c["opens"]), ("Readers", "Shares", c["shares"]),
           ("Subscribers", "Joined", s["joined"]), ("Subscribers", "Left", s["left"]),
           ("Newsletter", "Emails sent", m["sent"]), ("Newsletter", "Emails that failed", m["failed"]), ("Newsletter", "Visits from the newsletter", m["visits"]),
           ("Newsletter", "Visits per 100 emails", "" if m["rate"] is None else m["rate"]),
           ("News", "Collected", f["collected"]), ("News", "Kept as news", f["kept"])] + [("News", name, n) for name, n in f["left"]] + [
           ("News", "Papers published", f["papers"]), ("News", "Stories published", f["published"]), ("News", "Published per 100 collected", "" if f["rate"] is None else f["rate"])]
    out += [("Where visits came from", name, n) for name, n in d["came"]]
    out += [("Category: " + name, what, v[key]) for name, v in d["cats"] for what, key in (("Stories", "stories"), ("Seen", "seen"), ("Opened", "opens"), ("Seconds read", "secs"), ("Shares", "shares"), ("Copied", "copied"))]
    out += [("Social: " + r["platform"], what, r[key] or 0) for r in d["social"] for what, key in (("Posted", "posted"), ("Failed", "failed"), ("Views", "views"), ("Likes", "likes"), ("Shares", "shares"), ("Replies", "replies"))]
    out += [("Machine", "Collections run", d["machine"]["runs"]), ("Machine", "Jobs", d["machine"]["jobs"]), ("Machine", "Jobs that failed", d["machine"]["failed"])]
    out += [("Money " + d["money"]["month"], label, d["money"]["have"].get(key, "")) for key, label, _ in ITEMS]
    return out


def as_csv(d: dict) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["report", f"{d['first']} to {d['last']} (UTC)"])
    w.writerow(["section", "what", "number"])
    w.writerows(rows(d))
    return out.getvalue()


def _pct(now_value, before):
    return dash.change(now_value, before)


def _table(head: tuple, body: list, empty: str) -> str:
    if not body:
        return f'<p class="hint">{e(empty)}</p>'
    cells = lambda r: "".join(f'<td data-l="{"" if i == 0 else e(h)}"{"" if i == 0 else " class=n"}>{c if isinstance(c, str) else num(c)}</td>' for i, (h, c) in enumerate(zip(head, r)))
    return f'<div class="wrap"><table class="stack"><tr>{"".join(f"<th>{e(h)}</th>" for h in head)}</tr>{"".join(f"<tr>{cells(r)}</tr>" for r in body)}</table></div>'


def page(d: dict, date: str = "", message: str = "", error: str = "") -> str:
    c, p, f, m, s, cash = d["cur"], d["prev"], d["flow"], d["mail"], d["subs"], d["money"]
    rng = "".join(f'<a href="/admin/reports?days={k}" class="{"on" if int(k) == d["days"] else ""}">{t}</a>' for k, t in PERIODS)
    span = d["first"] if d["days"] == 1 else f'{d["first"]} to {d["last"]}'
    delta = dash_pages._delta
    goal = (dash_pages.kpi("Visitors", c["visitors"], delta(_pct(c["visitors"], p["visitors"])), tip="People who opened the site, counted once a day each.")
            + dash_pages.kpi("Came from the newsletter", c["mail"], "<em>" + ("no visits yet" if d["mail_share"] is None else f"{d['mail_share']}% of all visits") + "</em>",
                             tip="Visits that started from a link in our own email. Counted from the day this report went live.")
            + dash_pages.kpi("Subscribed", s["now"], f'<em>{num(s["joined"])} joined, {num(s["left"])} left</em>', tip="People who get the newsletter now.")
            + dash_pages.kpi("New subscribers", s["joined"], delta(_pct(s["joined"], s["joined_before"]))))
    share = lambda n: f"{round(100 * n / c['visits'])}%" if c["visits"] else ""
    came = _table(("Came from", "Visits", "Share"), [(e(name), n, share(n)) for name, n in d["came"][:12]], "No visits in these days.")
    letters = _table(("Newsletter", "Number"), [("Emails sent", m["sent"]), ("Emails that failed", m["failed"]), ("Visits from the newsletter", m["visits"]),
                     ("Visits per 100 emails sent", "no emails sent" if m["rate"] is None else str(m["rate"])), ("Unsubscribed", m["left"])], "")
    news = _table(("The news", "Number"), [("Collected from " + num(f["sources"]) + " sources", f["collected"]), ("Kept as news", f["kept"])] + [(e(name), n) for name, n in f["left"]]
                  + [("Papers published", f["papers"]), ("Stories published", f["published"]), ("Published per 100 collected", "" if f["rate"] is None else str(f["rate"]))], "")
    mins = lambda secs: "0" if not secs else (f"{secs / 60:.0f} min" if secs >= 60 else f"{secs:.0f} s")
    cats = _table(("Category", "Stories", "Seen", "Opened", "Time read", "Shares", "Copied"),
                  [(e(name), v["stories"], v["seen"], v["opens"], mins(v["secs"]), v["shares"], v["copied"]) for name, v in d["cats"]], "No paper was read in these days.")
    top = d["depth"][0][1] if d["depth"] else 0
    reach = [(f"Story {pos}", n, f"{round(100 * n / top)}%") for pos, n in d["depth"] if pos in (1, 5, 10, 20, 30, 40, 50)] if top else []
    depth = _table(("Reached", "Readers", "Of those who started"), reach, "No reader's page has reported how far it was scrolled in these days.")
    social = _table(("Network", "Posted", "Failed", "Waiting", "Views", "Likes", "Shares", "Replies"),
                    [(e(r["platform"]), r["posted"] or 0, r["failed"] or 0, r["waiting"] or 0, r["views"] or 0, r["likes"] or 0, r["shares"] or 0, r["replies"] or 0) for r in d["social"]],
                    "No post was planned in these days.")
    k = d["machine"]
    machine = _table(("The machine", "Number"), [("Collections run", k["runs"]), ("Jobs run", k["jobs"]), ("Jobs that failed", k["failed"]),
                     ("Last backup", pages.utc(k["backup_at"]) if k["backup_at"] else "none yet"), ("Disk used", f"{round(100 * k['disk_used'] / k['disk_total'])}%")], "")
    fields = "".join(f'<label>{e(label)}<input name="{key}" inputmode="decimal" value="{e(str(cash["have"].get(key, "")))}" placeholder="0"></label>' for key, label, _ in ITEMS)
    result = (f'<p class="hint">Costs {num(round(cash["cost"]))}, revenue {num(round(cash["revenue"]))}'
              + (f', {cash["per_story"]} per published story (30 days)' if cash["per_story"] is not None else "") + ".</p>") if cash["entered"] else \
             '<p class="hint">Nothing typed in for this month yet.</p>'
    missing = "".join(f"<li>{e(x)}</li>" for x in NOT_MEASURED)
    body = f"""<div class="row" style="justify-content:space-between;align-items:flex-end"><h1>Reports</h1><nav class="range" aria-label="Period">{rng}</nav></div>
{pages.notes(message, error)}
<p class="hint">{e(span)}, UTC days. Each number is compared with the same number of days before. <a href="/admin/reports.csv?days={d["days"]}">Download this report</a> · To keep a copy as a PDF, print this page.</p>
<div class="kpis">{goal}</div>
<div class="two"><div class="card"><h2>Where visits came from</h2>{came}</div><div class="card"><h2>Newsletter</h2>{letters}<p class="hint">Opens are not measured: the emails carry no tracking picture.</p></div></div>
<div class="two"><div class="card"><h2>From collected to published</h2>{news}<p class="hint">Every step of the coming paper is on <a href="/admin/structure">Structure</a>; every story and why it was left out is on <a href="/admin/news">All news</a>.</p></div>
<div class="card"><h2>How far readers scroll</h2>{depth}</div></div>
<div class="card"><h2>What readers do, by category</h2>{cats}</div>
<div class="two"><div class="card"><h2>Social</h2>{social}</div><div class="card"><h2>The machine</h2>{machine}</div></div>
<div class="card" id="money"><h2>Money, {e(cash["month"])}</h2><p class="hint">Nobody reports costs to the server, so type the month's amounts in. One currency, whole month.</p>
<form method="post" action="/admin/money" class="grid"><input type="hidden" name="month" value="{e(cash["month"])}"><input type="hidden" name="days" value="{d["days"]}">{fields}<div><button class="b">Save</button></div></form>{result}</div>
<div class="card"><h2>Not measured</h2><ul class="hint" style="margin:0;padding-left:18px">{missing}</ul></div>"""
    return dash_pages._tip_page("Reports", "reports", body, date)
