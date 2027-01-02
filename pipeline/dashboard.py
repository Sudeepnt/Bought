"""What the desk's Dashboard and All news pages show, read from the databases this server keeps (news.db, desk.db,
stats.db) and the ads backend.

Days are UTC days, like every time the desk shows (the owner, 1 January 2027). Visits before that day were counted by Indian days and hours.
"""
from __future__ import annotations

import shutil
from datetime import date as Date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from deploy.backup import snapshots

from . import desk as dk, fates
from .funnel import publish as fp

UTC = timezone.utc
RANGES = (7, 30, 90)


def ist_day(now: datetime) -> str:
    return now.astimezone(UTC).strftime("%Y-%m-%d")


def day_list(today: str, days: int) -> list[str]:
    end = Date.fromisoformat(today)
    return [(end - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]


def utc_bounds(day: str) -> tuple[str, str]:
    """A UTC day as the stamps the databases store."""
    start = datetime.fromisoformat(day).replace(tzinfo=UTC)
    return dk.stamp(start), dk.stamp(start + timedelta(days=1))


def ist_day_of(stamp: str) -> str:
    try:
        return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=ZoneInfo("UTC")).astimezone(UTC).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return ""


def change(now_value: float, before: float):
    """Percent change, or None when there is nothing to compare with."""
    return None if not before else round((now_value - before) / before * 100)


# ---------- readers ----------

def readers(stats, today: str, days: int) -> dict:
    span = day_list(today, days * 2)
    prev_days, cur_days = span[:days], span[days:]
    rows = {r["day"]: dict(r) for r in stats.execute("SELECT * FROM daily WHERE day >= ?", (span[0],))}
    blank = {"visitors": 0, "new_visitors": 0, "visits": 0, "reads": 0, "readers": 0, "read_secs": 0.0, "listens": 0, "shares": 0, "sources": 0}
    series = [{"day": d, **blank, **rows.get(d, {})} for d in cur_days]
    total = lambda key, ds: sum(rows.get(d, {}).get(key, 0) for d in ds)
    yesterday = day_list(today, 2)[0]
    all_time = stats.execute("SELECT COALESCE(SUM(new_visitors),0) people, COALESCE(SUM(visits),0) visits, COALESCE(SUM(reads),0) reads, MIN(day) since FROM daily").fetchone()
    hours = [0] * 24
    for r in stats.execute("SELECT hour, SUM(visits) n FROM hours WHERE day >= ? GROUP BY hour", (cur_days[0],)):
        hours[r["hour"]] = r["n"]
    dims = {}
    for r in stats.execute("SELECT dim, value, SUM(n) n FROM dims WHERE day >= ? GROUP BY dim, value ORDER BY n DESC", (cur_days[0],)):
        dims.setdefault(r["dim"], []).append((r["value"], r["n"]))
    read_secs, reads = total("read_secs", cur_days), total("reads", cur_days)
    timed = stats.execute("SELECT COALESCE(SUM(timed),0) FROM stories WHERE day >= ?", (cur_days[0],)).fetchone()[0]
    return {
        "series": series, "hours": hours, "dims": dims,
        "today": rows.get(today, {}).get("visitors", 0), "yesterday": rows.get(yesterday, {}).get("visitors", 0),
        "avg": round(total("visitors", cur_days) / days, 1), "avg_change": change(total("visitors", cur_days), total("visitors", prev_days)),
        "new": total("new_visitors", cur_days), "new_change": change(total("new_visitors", cur_days), total("new_visitors", prev_days)),
        "reads": reads, "reads_change": change(reads, total("reads", prev_days)),
        "avg_secs": round(read_secs / timed) if timed else None,
        "listens": total("listens", cur_days), "shares": total("shares", cur_days), "sources": total("sources", cur_days),
        "people": all_time["people"], "visits_all": all_time["visits"], "reads_all": all_time["reads"], "since": all_time["since"],
    }


# ---------- the news, from source to reader ----------

def news_flow(news, today: str, days: int) -> dict:
    """The dashboard's news numbers, and which sources failed on their last fetch."""
    span = day_list(today, days)
    start, _ = utc_bounds(span[0])
    per_day = {d: 0 for d in span}
    for (fetched,) in news.execute("SELECT fetched_at FROM articles WHERE fetched_at >= ?", (start,)):
        d = ist_day_of(fetched)
        if d in per_day:
            per_day[d] += 1
    count = lambda q: news.execute(q).fetchone()[0]
    return {"per_day": [(d, per_day[d]) for d in span], "today": per_day.get(today, 0), "scraped": count("SELECT COUNT(*) FROM articles"),
            "used": count(f"SELECT COUNT(*) FROM articles WHERE {PUBLISHED}"),
            "issues": count("SELECT COUNT(DISTINCT reject_reason) FROM articles WHERE reject_reason LIKE 'issue:%'"),
            "failing": [r[0] for r in news.execute("""SELECT source FROM fetch_state s WHERE COALESCE(last_error,'') <> ''
                AND EXISTS (SELECT 1 FROM articles a WHERE a.source = s.source) ORDER BY source""")]}


# ---------- email ----------

def subscribers(desk, today: str, days: int) -> dict:
    status = {r["status"]: r["n"] for r in desk.execute("SELECT status, COUNT(*) n FROM subscribers GROUP BY status")}
    span = day_list(today, days)
    start, _ = utc_bounds(span[0])
    before = desk.execute("SELECT COUNT(*) FROM subscribers WHERE confirmed_at IS NOT NULL AND confirmed_at < ? AND (unsubscribed_at IS NULL OR unsubscribed_at >= ?)", (start, start)).fetchone()[0]
    joined, left = {d: 0 for d in span}, {d: 0 for d in span}
    for r in desk.execute("SELECT confirmed_at, unsubscribed_at FROM subscribers WHERE confirmed_at >= ? OR unsubscribed_at >= ?", (start, start)):
        if r["confirmed_at"] and ist_day_of(r["confirmed_at"]) in joined:
            joined[ist_day_of(r["confirmed_at"])] += 1
        if r["unsubscribed_at"] and r["confirmed_at"] and r["confirmed_at"] < r["unsubscribed_at"] and ist_day_of(r["unsubscribed_at"]) in left:
            left[ist_day_of(r["unsubscribed_at"])] -= 1
    running, line = before, []
    for d in span:
        running += joined[d] + left[d]
        line.append((d, running))
    return {"status": status, "line": line, "joined": sum(joined.values()), "left": -sum(left.values())}


# ---------- the server ----------

def server(desk, now: datetime) -> dict:
    """What the alerts watch: the disk, the last backup and the jobs that failed this week."""
    disk = shutil.disk_usage(dk.data_dir())
    root = dk.ROOT / "backups"
    backup = max((stamp for stamp, _ in snapshots(root)), default=None)
    failed = desk.execute("SELECT COUNT(*) n, MAX(id) last FROM jobs WHERE status IN ('failed','stopped') AND started_at >= ?", (dk.stamp(now - timedelta(days=7)),)).fetchone()
    return {"disk_used": disk.used, "disk_total": disk.total, "backup_at": backup.astimezone(UTC) if backup else None,
            "failed_week": failed["n"], "failed_last": failed["last"]}


# ---------- every news ----------

PUBLISHED = "(COALESCE(reject_reason,'') LIKE 'issue:%' OR status='used')"      # in a paper that is online: desk.mark_published writes the mark
FRESH = "status IN ('new','selected_prime','selected_card','selected_glance')"
AGED = "status='expired' AND reject_reason IS NULL AND fate IS NULL"      # aged out with nothing written on it
NEWS_FILTERS = {                                 # every story is in exactly one of these, besides Everything (a test adds them up)
    "": ("Everything", "1"),
    "published": ("Published", PUBLISHED),
    "waiting": ("Waiting", f"{FRESH} AND reject_reason IS NULL AND fate IS NULL"),
    "accepted": ("Accepted, not needed", f"fate IN ('passed','spare') AND NOT {PUBLISHED} AND reject_reason IS NULL"),
    "check": ("Rejected: source check", f"fate LIKE 'failed:%' AND NOT {PUBLISHED} AND reject_reason IS NULL"),
    "low": ("Rejected: scored too low", f"{AGED} AND NOT ({fates.OLD_ON_ARRIVAL})"),
    "off": ("Rejected: off the subject", "reject_reason LIKE 'rules:%'"),
    "duplicate": ("Rejected: duplicate", "reject_reason LIKE 'duplicate_of%'"),
    "ignored": ("Rejected: by you", "reject_reason = 'desk:ignored'"),
    "old": ("Rejected: too old", f"{AGED} AND {fates.OLD_ON_ARRIVAL}"),
    "unrecorded": ("No reason kept", f"fate = 'unrecorded' AND NOT {PUBLISHED} AND reject_reason IS NULL"),
}


PAGE = 20                 # All news opens with this many and grows by as many with each "Show more" (the owner, 1 January 2027; it was 100 at once)
MOST = 25                 # times, so at most 500 on the page; beyond that the search and the filters narrow it


def _day(value: str) -> str:
    d = Date.fromisoformat(value)
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b')}"


def _paper(value) -> str:
    try:
        return f"the paper of {_day(value)}"
    except (TypeError, ValueError):
        return "a paper"


def what_happened(r, picked: dict | None = None) -> tuple[str, str, str]:
    """(tag, tone, reason) for one stored story: Published, Picked, Accepted, Rejected or Waiting, and why.
    picked: {id: date} of the papers whose list is fixed but not online yet."""
    reason, status, fate = r["reject_reason"] or "", r["status"], (r["fate"] if "fate" in r.keys() else None) or ""
    if reason.startswith("issue:") or status == "used":      # the mark of a paper that is online (desk.mark_published), whatever the status is by now
        return "Published", "ok", f"In {_paper(reason[6:])}"
    if picked and r["id"] in picked:
        return "Picked", "now", f"For {_paper(picked[r['id']])}, not online yet"
    if reason.startswith("duplicate_of"):
        return "Rejected", "bad", "Duplicate: we already had this story"
    if reason == "desk:ignored":
        return "Rejected", "bad", "You ignored it"
    if reason.startswith("rules:"):
        return "Rejected", "bad", "Off the subject: " + reason.split(":", 1)[1].replace("_", " ")
    paper = _paper(r["fate_issue"] if "fate_issue" in r.keys() else None)
    if fate == "spare":
        return "Accepted", "muted", f"Prepared as a spare for {paper}, not needed"
    if fate == "passed":
        return "Accepted", "muted", f"Passed the source check for {paper}, other stories scored higher"
    if fate.startswith("failed:"):
        return "Rejected", "bad", f"Source check for {paper}: {fates.why_failed(fate[7:])}"
    if fate == "unrecorded":
        return "Not picked", "muted", "No reason was kept at that time"
    if status == "expired":
        late = r["published_at"] and r["fetched_at"] and r["published_at"] < iso_minus(r["fetched_at"], 48)
        return ("Rejected", "bad", "Already older than two days when it was collected") if late else \
               ("Rejected", "bad", "Scored too low: not among the best stories checked for a paper")
    return "Waiting", "now", "Fresh, not yet decided"


def iso_minus(stamp: str, hours: float) -> str:
    try:
        at = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return ""
    return (at - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def all_news(news, stats, q: dict, every: bool = False, picked: dict | None = None) -> dict:
    """One screen of All news: the newest `page` * PAGE. With `every`, the download's walk through all of them, 100 at a time."""
    show = q.get("show", "")
    if show not in NEWS_FILTERS:
        show = ""
    where, args = [NEWS_FILTERS[show][1]], []
    text = (q.get("q") or "").strip()[:100]
    if text:
        where.append("(title LIKE ? OR summary LIKE ?)")
        args += [f"%{text}%", f"%{text}%"]
    source = q.get("source", "")
    if source:
        where.append("source = ?")
        args.append(source)
    section = q.get("section", "")
    cats = [c for c, name in fp.SECTIONS.items() if name == section]
    if cats:
        where.append(f"category IN ({','.join('?' * len(cats))})")
        args += cats
    sql = " AND ".join(where)
    total = news.execute(f"SELECT COUNT(*) FROM articles WHERE {sql}", args).fetchone()[0]
    try:
        page = max(1, int(q.get("page", "1")))
    except ValueError:
        page = 1
    if every:
        size, limit, skip = 100, 100, (page - 1) * 100
    else:
        page = min(page, MOST)
        size, limit, skip = PAGE, page * PAGE, 0             # the newest page * PAGE: the list grows, it does not turn
    rows = news.execute(f"SELECT * FROM articles WHERE {sql} ORDER BY fetched_at DESC, published_at DESC LIMIT ? OFFSET ?", (*args, limit, skip)).fetchall()
    ids = [r["id"] for r in rows]
    seen = {r["story"]: r for r in stats.execute(f"SELECT story, SUM(reads) reads, SUM(readers) readers, SUM(secs) secs, SUM(timed) timed, SUM(shares) shares, SUM(sources) sources FROM stories WHERE story IN ({','.join('?' * len(ids))}) GROUP BY story", ids)} if ids else {}
    items = []
    for r in rows:
        tag, tone, label = what_happened(r, picked)
        s = seen.get(r["id"])
        items.append({"id": r["id"], "title": fp.clean_headline(r["title"], r["source"]), "source": r["source"], "section": fp.SECTIONS.get(r["category"], r["category"]),
                      "link": r["canonical_url"], "fetched_at": r["fetched_at"], "published_at": r["published_at"], "score": r["score"], "tag": tag, "what": label, "tone": tone,
                      "reads": s["reads"] if s else 0, "readers": s["readers"] if s else 0, "avg_secs": round(s["secs"] / s["timed"]) if s and s["timed"] else None,
                      "shares": s["shares"] if s else 0, "sources": s["sources"] if s else 0})
    one = news.execute("SELECT " + ", ".join(f"COALESCE(SUM({cond}), 0)" for _, cond in NEWS_FILTERS.values()) + " FROM articles").fetchone()      # every chip's number in one pass
    counts = dict(zip(NEWS_FILTERS, one))
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // size)), "more": not every and len(items) < total and page < MOST, "show": show, "q": text, "source": source, "section": section if cats else "",
            "counts": counts, "sources": [r[0] for r in news.execute("SELECT DISTINCT source FROM articles ORDER BY source")],
            "sections": sorted(set(fp.SECTIONS.values()))}
