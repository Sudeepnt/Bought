"""A readable, restorable copy of Bought's Supabase data: the ad accounts, ads, bids, wallet, payments, results (every table of
backend/supabase/migrations) and the sign-in accounts (Supabase Auth). Supabase is hosted outside the VPS, so if it goes offline
or is lost this is the only way back.

`python -m pipeline supabase-backup` reads everything with the service-role key (SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, already set for
the backend) and writes, into pipeline/data/supabase/ (so "Keep a copy" and the nightly backup carry it):
  tables/<table>.json   every row of the table
  auth_users.json       every sign-in account (id, email, provider, metadata; Supabase never hands out passwords, and sign-in here is by emailed code)
  restore.sql           the rows as SQL, in the order the tables need: paste it in the SQL editor of a NEW Supabase project (after applying
                        backend/supabase/migrations) or run it with psql. Safe to run twice: rows already there are left alone.
  manifest.json         when it was made, how many rows each table had; status.json: the last good copy and the last error

`python -m pipeline supabase-restore` puts the sign-in accounts back first (same ids, so every row still points at its owner), then the SQL.
A failed run never touches the last good copy. Rows are read page by page, not in one database snapshot, so each table's count is checked
against the database after it is read and the read is repeated if it moved; the nightly run happens when nobody is bidding.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import desk as dk

# (table, primary key, identity column). Parents before children, because rows point at each other.
TABLES = [
    ("bought_ad_spots", ("spot",), None),
    ("bought_accounts", ("user_id",), None),
    ("bought_ad_bonus", ("email",), None),
    ("bought_ads", ("id",), None),
    ("bought_ad_upload_usage", ("user_id",), None),
    ("bought_issue_spots", ("issue", "spot"), None),
    ("bought_ad_bids", ("id",), None),
    ("bought_ad_log", ("id",), "id"),
    ("bought_wallet_tx", ("id",), "id"),
    ("bought_topups", ("id",), None),
    ("bought_withdrawals", ("id",), "id"),
    ("bought_ad_webhook_events", ("provider", "event_id"), None),
    ("bought_ad_results", ("id",), "id"),
    ("bought_ad_notices", ("id",), "id"),
    ("bought_ad_rewards", ("user_id", "n"), None),
]
PAGE = 1000
TRIES = 3
BATCH = 200
STALE_AFTER = 2 * 86400


class BackupError(Exception):
    """Something the person at the desk should read."""


def folder() -> Path:
    return dk.data_dir() / "supabase"


def keys() -> tuple[str, str] | None:
    url, key = os.environ.get("SUPABASE_URL", "").strip().rstrip("/"), os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    return (url, key) if url and key else None


def configured() -> bool:
    return keys() is not None


# ---------- reading ----------

def http(method: str, url: str, key: str, body: dict | None = None, extra: dict | None = None):
    """(status, headers, parsed JSON). Never raises for an HTTP error status; raises BackupError when nothing answers."""
    headers = {"apikey": key, "Authorization": f"Bearer {key}", "Accept": "application/json", **(extra or {})}
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw, status, head = r.read(), r.status, r.headers
    except urllib.error.HTTPError as e:
        raw, status, head = e.read(), e.code, e.headers
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise BackupError(f"Supabase did not answer: {e}") from None
    try:
        return status, head, json.loads(raw or b"null")
    except ValueError:
        return status, head, None


def _total(head) -> int | None:
    m = re.search(r"/(\d+)$", head.get("Content-Range") or "")
    return int(m[1]) if m else None


def read_table(call, base: str, key: str, table: str, pk: tuple) -> list[dict]:
    order = ",".join(pk)
    for _ in range(TRIES):
        rows, total, offset = [], None, 0
        while True:
            q = f"{base}/rest/v1/{table}?select=*&order={order}&limit={PAGE}&offset={offset}"
            status, head, data = call("GET", q, key, None, {"Prefer": "count=exact"})
            if status != 200 or not isinstance(data, list):
                hint = (data or {}).get("message") if isinstance(data, dict) else ""
                raise BackupError(f"Could not read {table} (HTTP {status}{': ' + hint if hint else ''}).")
            rows += data
            total = _total(head) if total is None else total
            if len(data) < PAGE:
                break
            offset += PAGE
        if total is None or total == len(rows):
            return rows                                         # the table did not change under us
    raise BackupError(f"{table} kept changing while it was read ({len(rows)} rows read, {total} in the database). Try again in a quiet moment.")


def read_auth_users(call, base: str, key: str) -> list[dict]:
    users, page = [], 1
    while True:
        status, _, data = call("GET", f"{base}/auth/v1/admin/users?page={page}&per_page=1000", key)
        if status != 200 or not isinstance(data, dict):
            raise BackupError(f"Could not read the sign-in accounts (HTTP {status}).")
        got = data.get("users") or []
        users += got
        if len(got) < 1000:
            return sorted(users, key=lambda u: str(u.get("id")))
        page += 1


def dump(call=None) -> dict:
    """Everything, read into memory: {"tables": {name: rows}, "auth_users": [...]}."""
    call, k = call or http, keys()
    if not k:
        raise BackupError("Supabase is not set up on this machine (SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY).")
    base, key = k
    users = read_auth_users(call, base, key)
    return {"tables": {t: read_table(call, base, key, t, pk) for t, pk, _ in TABLES}, "auth_users": users}


# ---------- the restore SQL ----------

def literal(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (dict, list)):
        return "'" + json.dumps(v, ensure_ascii=False).replace("'", "''").replace("\x00", "") + "'::jsonb"
    return "'" + str(v).replace("'", "''").replace("\x00", "") + "'"


def restore_sql(tables: dict, made: str) -> str:
    out = [f"-- Bought Supabase restore, data as of {made}.",
           "-- 1. Apply backend/supabase/migrations to the new project.  2. Put the sign-in accounts back first (python -m pipeline supabase-restore).",
           "-- 3. Run this file (SQL editor or psql). It only adds rows: anything already there is left as it is.", "", "begin;"]
    for table, pk, identity in TABLES:
        rows = tables.get(table) or []
        if not rows:
            continue
        cols = list(rows[0].keys())
        head = f"insert into public.{table} ({', '.join(cols)}){' overriding system value' if identity else ''} values"
        for i in range(0, len(rows), BATCH):
            body = ",\n".join("(" + ", ".join(literal(r.get(c)) for c in cols) + ")" for r in rows[i:i + BATCH])
            out.append(f"{head}\n{body}\non conflict ({', '.join(pk)}) do nothing;")
        if identity:
            out.append(f"select setval(pg_get_serial_sequence('public.{table}', '{identity}'), (select max({identity}) from public.{table}));")
    out += ["commit;", ""]
    return "\n".join(out)


# ---------- writing: a failed run never destroys the last good copy ----------

def _stamp(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write(data: dict, now: datetime, dest: Path | None = None) -> dict:
    dest = dest or folder()
    stage = dest.with_name(dest.name + ".new")
    if stage.exists():
        shutil.rmtree(stage)
    (stage / "tables").mkdir(parents=True)
    counts = {}
    for table, rows in data["tables"].items():
        counts[table] = len(rows)
        (stage / "tables" / f"{table}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (stage / "auth_users.json").write_text(json.dumps(data["auth_users"], ensure_ascii=False, indent=1), encoding="utf-8")
    made = _stamp(now)
    (stage / "restore.sql").write_text(restore_sql(data["tables"], made), encoding="utf-8")
    manifest = {"made_at": made, "project": urllib.parse.urlparse(os.environ.get("SUPABASE_URL", "")).hostname, "rows": counts, "auth_users": len(data["auth_users"])}
    (stage / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    (stage / "status.json").write_text(json.dumps({"last_ok_at": made, "last_error": None}), encoding="utf-8")
    for p in [stage, *stage.rglob("*")]:
        os.chmod(p, 0o700 if p.is_dir() else 0o600)
    old = dest.with_name(dest.name + ".old")
    if old.exists():
        shutil.rmtree(old)
    if dest.exists():
        dest.rename(old)
    stage.rename(dest)
    shutil.rmtree(old, ignore_errors=True)
    return manifest


def note_failure(message: str, now: datetime, dest: Path | None = None) -> None:
    dest = dest or folder()
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / "status.json"
    try:
        last = json.loads(path.read_text()).get("last_ok_at")
    except (OSError, ValueError):
        last = None
    path.write_text(json.dumps({"last_ok_at": last, "last_error": message[:400], "failed_at": _stamp(now)}), encoding="utf-8")


def refresh(now: datetime | None = None, call=None) -> dict:
    """Read everything and replace the saved copy. On any failure the old copy stays and the reason is saved for the dashboard."""
    now = now or datetime.now(timezone.utc)
    if not configured():
        raise BackupError("Supabase is not set up on this machine (SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY).")      # nothing to save, so nothing to warn about
    try:
        return write(dump(call), now)
    except BackupError as e:
        note_failure(str(e), now)
        raise


def status(now: datetime | None = None) -> dict | None:
    """For the dashboard: None when Supabase is not in use here, else {"ok_at", "error", "stale"}."""
    if not configured() and not (folder() / "status.json").exists():
        return None
    try:
        s = json.loads((folder() / "status.json").read_text())
    except (OSError, ValueError):
        s = {}
    ok = s.get("last_ok_at")
    age = ((now or datetime.now(timezone.utc)) - datetime.strptime(ok, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)).total_seconds() if ok else None
    return {"ok_at": ok, "error": s.get("last_error"), "stale": age is None or age > STALE_AFTER, "configured": configured()}


# ---------- putting it back ----------

def restore_auth_users(users: list[dict], call=None) -> dict:
    """Make every sign-in account again with its old id. Accounts already there are left alone."""
    call, k = call or http, keys()
    if not k:
        raise BackupError("Supabase is not set up on this machine (SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY).")
    base, key = k
    res = {"made": 0, "existed": 0, "failed": []}
    for u in users:
        body = {"id": u["id"], "email_confirm": True, "app_metadata": u.get("app_metadata") or {}, "user_metadata": u.get("user_metadata") or {}}
        if u.get("email"):
            body["email"] = u["email"]
        if u.get("phone"):
            body["phone"], body["phone_confirm"] = u["phone"], True
        status, _, data = call("POST", f"{base}/auth/v1/admin/users", key, body)
        if status in (200, 201):
            res["made"] += 1
        elif status == 422 and "exist" in json.dumps(data or "").lower() or status == 409:
            res["existed"] += 1
        else:
            res["failed"].append(f"{u.get('email') or u['id']}: HTTP {status}")
    return res


def restore(src: Path, db_url: str = "", call=None) -> dict:
    users = json.loads((src / "auth_users.json").read_text(encoding="utf-8"))
    res = {"auth": restore_auth_users(users, call), "sql": str(src / "restore.sql"), "applied": False}
    if db_url:
        if res["auth"]["failed"]:
            raise BackupError("Some sign-in accounts could not be made, so the rows were not loaded: " + "; ".join(res["auth"]["failed"][:5]))
        done = subprocess.run(["psql", db_url, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(src / "restore.sql")], capture_output=True, text=True)
        if done.returncode:
            raise BackupError("psql stopped: " + (done.stderr or done.stdout)[-400:])
        res["applied"] = True
    return res
