"""What the Readers page shows: everyone who signed up, by country, with their status, and the owner's controls over them
(block, unblock, confirm by hand). The rules that decide who is mailed live in mailer.py: only status "confirmed" ever gets an issue."""
from __future__ import annotations

import re

PER_PAGE = 100
STATUS_ORDER = ("confirmed", "pending", "unsubscribed", "blocked", "bounced", "complained")
LABEL = {"confirmed": "Confirmed", "pending": "Waiting to confirm", "unsubscribed": "Unsubscribed", "blocked": "Blocked",
         "bounced": "Bounced (address does not work)", "complained": "Marked us as spam"}


def overview(desk) -> dict:
    status = {r["status"]: r["n"] for r in desk.execute("SELECT status, COUNT(*) n FROM subscribers GROUP BY status")}
    countries = [dict(r) for r in desk.execute(
        "SELECT COALESCE(country, '') c, COUNT(*) total, COALESCE(SUM(status='confirmed'), 0) confirmed FROM subscribers GROUP BY c ORDER BY total DESC, c")]
    return {"status": {k: status.get(k, 0) for k in STATUS_ORDER}, "total": sum(status.values()), "countries": countries,
            "no_zone": desk.execute("SELECT COUNT(*) FROM subscribers WHERE COALESCE(timezone, '') = ''").fetchone()[0]}


def _like(text: str) -> str:
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def listing(desk, status: str = "", country: str = "", q: str = "", page: int = 1) -> dict:
    where, args = [], []
    if status in STATUS_ORDER:
        where.append("s.status = ?")
        args.append(status)
    else:
        status = ""
    if country == "none":
        where.append("COALESCE(s.country, '') = ''")
    elif re.fullmatch(r"[A-Z]{2}", country or ""):
        where.append("s.country = ?")
        args.append(country)
    else:
        country = ""
    q = (q or "").strip()[:100]
    if q:
        where.append("s.email LIKE ? ESCAPE '\\'")
        args.append(_like(q.lower()))
    cond = (" WHERE " + " AND ".join(where)) if where else ""
    total = desk.execute(f"SELECT COUNT(*) FROM subscribers s{cond}", args).fetchone()[0]
    pages = max(1, -(-total // PER_PAGE))
    page = min(max(1, int(page or 1)), pages)
    rows = desk.execute(
        f"SELECT s.*, (SELECT COUNT(*) FROM email_log l WHERE l.email = s.email AND l.status = 'sent') AS sent FROM subscribers s{cond} "
        "ORDER BY s.created_at DESC, s.email LIMIT ? OFFSET ?", [*args, PER_PAGE, (page - 1) * PER_PAGE]).fetchall()
    return {"rows": rows, "total": total, "page": page, "pages": pages, "status": status, "country": country, "q": q}
