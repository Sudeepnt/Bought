"""Subscribers and the send log as plain CSV files: download them from /admin/readers, keep them anywhere, import them back.

This is the readable backup of the mailing list (the zip under "Keep a copy" on the dashboard holds the databases themselves).
subscribers.csv has every column of the subscribers table, the unsubscribe token included, so links in mails already sent keep working
after a restore. send-log.csv is the record of who got which issue, so a restored list never mails an old issue again.

Importing only ever ADDS: an address that is already here is left as it is (a person who unsubscribed, was blocked, bounced or complained
stays that way, even if an old file says otherwise), except that a missing country or time zone is filled in. Nothing is deleted.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime

from . import mailer

SUB_COLUMNS = ("email", "status", "token", "created_at", "confirm_sent_at", "confirmed_at", "unsubscribed_at", "country", "timezone")
LOG_COLUMNS = ("issue", "email", "status", "error", "at")
STATUSES = {"pending", "confirmed", "unsubscribed", "bounced", "complained", "blocked"}
LOG_STATUSES = {"sent", "sending", "failed"}
MAX_ROWS = 2_000_000
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
ISSUE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TOKEN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
FORMULA = ("=", "+", "-", "@", "\t", "\r")


def _safe(v) -> str:
    """A cell that starts with = + - @ would run as a formula when the file is opened in a spreadsheet; import strips this mark again."""
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in FORMULA else v


def _plain(v: str) -> str:
    v = (v or "").strip()
    return v[1:] if v[:1] == "'" and v[1:2] in FORMULA else v


def _write(columns, rows) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(columns)
    for r in rows:
        w.writerow([_safe(r[c]) for c in columns])
    return out.getvalue()


def export_subscribers(desk) -> str:
    return _write(SUB_COLUMNS, desk.execute("SELECT * FROM subscribers ORDER BY created_at, email"))


def export_log(desk) -> str:
    return _write(LOG_COLUMNS, desk.execute("SELECT * FROM email_log ORDER BY issue, email"))


def _stamp(v: str):
    v = _plain(v)
    return v if STAMP.match(v) else None


def import_file(desk, text: str, now: datetime) -> dict:
    """Read a subscribers.csv or a send-log.csv (told apart by the header). Raises ValueError, with what is wrong, before changing anything."""
    text = text.lstrip("﻿")
    reader = csv.DictReader(io.StringIO(text))
    head = {h.strip().lower() for h in (reader.fieldnames or [])}
    if {"email", "status", "token"} <= head:
        kind = "subscribers"
    elif {"issue", "email", "status", "at"} <= head:
        kind = "send log"
    else:
        raise ValueError("This is not a subscribers.csv or send-log.csv from this page: the first line should name the columns (email, status, token, … or issue, email, status, at).")
    rows = []
    for n, raw in enumerate(reader, 2):
        if n > MAX_ROWS:
            raise ValueError("The file has more rows than this page will read.")
        rows.append({(k or "").strip().lower(): (v or "") for k, v in raw.items()})
    res = {"kind": kind, "rows": len(rows), "added": 0, "kept": 0, "filled": 0, "skipped": 0}
    desk.execute("BEGIN")
    try:
        for r in rows:
            try:
                email = mailer.clean_email(_plain(r.get("email", "")))
            except ValueError:
                res["skipped"] += 1
                continue
            if kind == "subscribers":
                _one_subscriber(desk, email, r, now, res)
            else:
                _one_log(desk, email, r, now, res)
        desk.execute("COMMIT")
    except Exception:
        desk.execute("ROLLBACK")
        raise
    return res


def _one_subscriber(desk, email, r, now, res):
    status = _plain(r.get("status", "")).lower()
    token = _plain(r.get("token", ""))
    if status not in STATUSES:
        res["skipped"] += 1
        return
    if status == "pending":  # accept old backups without restoring the retired confirmation step
        status = "confirmed"
    country, tz = mailer.clean_country(_plain(r.get("country", ""))), mailer.clean_timezone(_plain(r.get("timezone", "")))
    have = desk.execute("SELECT country, timezone FROM subscribers WHERE email=?", (email,)).fetchone()
    if have is None:
        if not TOKEN.match(token) or desk.execute("SELECT 1 FROM subscribers WHERE token=?", (token,)).fetchone():
            token = mailer.secrets.token_urlsafe(24)           # no usable token in the file: make one (old unsubscribe links will not work)
        created = _stamp(r.get("created_at", "")) or now.strftime("%Y-%m-%dT%H:%M:%SZ")
        desk.execute("INSERT INTO subscribers (email, status, token, created_at, confirm_sent_at, confirmed_at, unsubscribed_at, country, timezone) VALUES (?,?,?,?,?,?,?,?,?)",
                     (email, status, token, created, _stamp(r.get("confirm_sent_at", "")), _stamp(r.get("confirmed_at", "")) or (created if status == "confirmed" else None), _stamp(r.get("unsubscribed_at", "")), country, tz))
        res["added"] += 1
        return
    fill = [(c, v) for c, v in (("country", country), ("timezone", tz)) if v and not have[c]]
    for c, v in fill:
        desk.execute(f"UPDATE subscribers SET {c}=? WHERE email=?", (v, email))
    res["filled" if fill else "kept"] += 1


def _one_log(desk, email, r, now, res):
    issue, status, at = _plain(r.get("issue", "")), _plain(r.get("status", "")).lower(), _stamp(r.get("at", ""))
    if not ISSUE.match(issue) or status not in LOG_STATUSES or not at:
        res["skipped"] += 1
        return
    if desk.execute("INSERT OR IGNORE INTO email_log VALUES (?,?,?,?,?)", (issue, email, status, _plain(r.get("error", "")) or None, at)).rowcount:
        res["added"] += 1
    else:
        res["kept"] += 1


def summary(res: dict) -> str:
    bit = f"{res['added']} added, {res['kept']} already here"
    if res.get("filled"):
        bit += f", {res['filled']} filled in"
    if res["skipped"]:
        bit += f", {res['skipped']} skipped (not a valid row)"
    return f"Read the {res['kind']} file ({res['rows']} rows): {bit}."
