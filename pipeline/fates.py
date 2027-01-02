"""What happened to every collected story, and why (the owner, 2 January 2027).

All news said "Too old" for nearly everything: a story that was never picked simply aged out, and the reason was lost.
The reasons exist. For every paper the server keeps what its checks decided:

  out/issues/DATE/*-check.json           the stories whose original pages were opened, and for each one that failed, why
  data/engine/issues/DATE.json           what the algorithm picked, and its spares

mark() reads those files and writes the outcome onto the story itself (news.db, articles.fate and fate_issue), so Admin
can show a tag and a reason and count by them. It writes only when one of the files changed. Published stories are
marked by desk.mark_published; what is decided when a story is collected (off the subject, duplicate) is already on it.

A story's fate, best first: spare (prepared, not needed) > passed (its page passed, others scored higher) >
failed:REASON (its page did not pass) > unrecorded (older than the first paper that kept these files).
A story with none of these that aged out was never among the best of its day: it scored too low to be checked.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from . import desk as dk

RANK = {"spare": 3, "passed": 2, "failed": 1}
CHECKS = {
    "unavailable": "its original page could not be opened",
    "thin_source": "too little text on its original page",
    "no_original_timestamp": "no date on its original page",
    "conflicting_original_timestamps": "its original page gives two different dates",
    "outside_original_date_window": "its original page is dated outside the paper's 24 hours",
    "duplicate_report": "the same report was already in",
    "possible_repeated_event": "it repeats an event that was already reported",
}
OLD_ON_ARRIVAL = "published_at < strftime('%Y-%m-%dT%H:%M:%SZ', fetched_at, '-48 hours')"      # Config.max_age_hours


def why_failed(code: str) -> str:
    return "its original page gave an error" if code.startswith("page_error") else CHECKS.get(code, code.replace("_", " "))


def _read(path: Path):
    try:
        found = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def _files() -> list:
    out = [*(dk.out_dir() / "issues").glob("????-??-??/*-check.json"), *(dk.out_dir() / "issues").glob("????-??-??/spares.json"),
           *(dk.data_dir() / "engine" / "issues").glob("????-??-??.json")]
    return sorted(out)


def mark(news) -> int:
    """Write every story's fate from the papers' own records. Nothing is read or written when no record changed."""
    files = _files()
    try:
        sign = hashlib.sha256(json.dumps([[str(p), p.stat().st_mtime_ns] for p in files]).encode()).hexdigest()
        have = news.execute("SELECT value FROM notes WHERE key='fates'").fetchone()
        if have and have[0] == sign:
            return 0
        best = {}                                           # id -> (rank, fate, date)
        def put(uid, fate, date):
            rank = RANK[fate.split(":")[0]]
            if uid not in best or (rank, date) > (best[uid][0], best[uid][2]):
                best[uid] = (rank, fate, date)
        first = None
        for path in files:
            found = _read(path)
            if not found:
                continue
            if path.name.endswith("-check.json"):               # candidate-check, category-check, spare-check: the same record
                date = path.parent.name
                first = min(first or date, date)
                for uid in found.get("dated_candidate_ids") or []:
                    put(str(uid), "passed", date)
                for uid, code in (found.get("excluded") or {}).items():
                    put(str(uid), f"failed:{code}", date)
            else:
                date = path.parent.name if path.name == "spares.json" else path.stem
                for s in found.get("spares") or []:
                    if isinstance(s, dict) and s.get("id"):
                        put(str(s["id"]), "spare", date)
        news.execute("UPDATE articles SET fate=NULL, fate_issue=NULL WHERE fate IS NOT NULL AND fate != 'unrecorded'")
        news.executemany("UPDATE articles SET fate=?, fate_issue=? WHERE id=?", [(fate, date, uid) for uid, (_, fate, date) in best.items()])
        if first:                                           # before the first paper that kept these records, no reason was written down
            since = (datetime.strptime(first, "%Y-%m-%d") - timedelta(days=2)).strftime("%Y-%m-%dT00:00:00Z")      # a paper's stories are collected in the two days before it
            news.execute("UPDATE articles SET fate='unrecorded' WHERE fate IS NULL AND status='expired' AND reject_reason IS NULL AND fetched_at < ?", (since,))
            news.execute("UPDATE articles SET fate=NULL WHERE fate='unrecorded' AND fetched_at >= ?", (since,))
        news.execute("INSERT INTO notes VALUES ('fates', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (sign,))
        news.commit()
        return len(best)
    except sqlite3.OperationalError:                        # the collector holds the store just now: the next page load does it
        return 0
