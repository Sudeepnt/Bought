import json
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from pipeline import supabase_backup as sb

NOW = datetime(2026, 12, 9, 3, 30, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "backend" / "tests" / "support" / "restore-check.mjs"


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("SUPABASE_URL", "https://abc.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-key")


class Fake:
    """A stand-in for Supabase's REST and Auth APIs: pages, counts, accounts, and a way to make a table change while it is read."""

    def __init__(self, tables, users, change_while_reading=None, fail=None):
        self.tables, self.users, self.calls, self.created = tables, users, [], []
        self.change, self.fail = change_while_reading, fail

    def __call__(self, method, url, key, body=None, extra=None):
        self.calls.append((method, url))
        assert key == "service-key"
        if self.fail and self.fail in url:
            return 500, {}, {"message": "boom"}
        if "/auth/v1/admin/users" in url and method == "GET":
            page = int(re.search(r"page=(\d+)", url)[1])
            return 200, {}, {"users": self.users[(page - 1) * 1000:page * 1000]}
        if "/auth/v1/admin/users" in url:
            if any(u["id"] == body["id"] for u in self.created):
                return 422, {}, {"msg": "A user with this email address has already been registered", "error_code": "email_exists"}
            self.created.append(body)
            return 200, {}, {"id": body["id"]}
        m = re.search(r"/rest/v1/(\w+)\?.*limit=(\d+)&offset=(\d+)", url)
        table, limit, offset = m[1], int(m[2]), int(m[3])
        rows = self.tables.get(table, [])
        out = rows[offset:offset + limit]
        if self.change and self.change["table"] == table and offset == 0 and self.change["times"] > 0:
            self.change["times"] -= 1
            self.tables[table] = rows + [{"x": 1}]                # someone wrote while we were reading
        return 200, {"Content-Range": f"{offset}-{offset + len(out) - 1}/{len(rows)}"}, out


def sample():
    t = {name: [] for name, _, _ in sb.TABLES}
    t["bought_accounts"] = [{"user_id": "u1", "name": "Ann's \"shop\"", "email": "a@x.test", "balance_minor": 500, "free_minor": 100, "gstin": None}]
    t["bought_ad_notices"] = [{"id": 7, "user_id": "u1", "kind": "won", "msg": "line1\nline2 — ü", "issue": None, "spot": None, "at": "2026-12-08T00:00:00+00:00"}]
    t["bought_ads"] = [{"id": "a1", "fields": {"k": "it's", "n": [1, None, True]}}]
    return t, [{"id": "u1", "email": "a@x.test", "app_metadata": {"provider": "email"}, "user_metadata": {"name": "Ann"}}]


def test_every_table_of_the_migrations_is_in_the_backup():
    """A new migration that adds a table must be added to supabase_backup.TABLES, or its data is silently outside every backup."""
    made = set()
    for f in (ROOT / "backend" / "supabase" / "migrations").glob("*.sql"):
        made |= set(re.findall(r"create table (?:if not exists )?public\.(\w+)", f.read_text(), re.I))
    assert made == {t for t, _, _ in sb.TABLES}
    names = [t for t, _, _ in sb.TABLES]
    assert names.index("bought_ads") < names.index("bought_ad_bids") < names.index("bought_ad_results")      # parents before children


def test_a_dump_reads_every_table_and_account_in_pages(tmp_path):
    tables, users = sample()
    tables["bought_ad_log"] = [{"id": i} for i in range(2500)]
    users = users * 1 + [{"id": f"u{i:05d}", "email": f"{i}@x.test"} for i in range(1200)]
    fake = Fake(tables, users)
    data = sb.dump(fake)
    assert len(data["tables"]["bought_ad_log"]) == 2500 and len(data["auth_users"]) == 1201
    assert data["tables"]["bought_accounts"] == tables["bought_accounts"]


def test_a_table_that_changes_while_it_is_read_is_read_again(tmp_path):
    def big():
        t, u = sample()
        t["bought_ad_log"] = [{"id": i} for i in range(1500)]            # two pages, so a write can land between them
        return t, u
    tables, users = big()
    fake = Fake(tables, users, change_while_reading={"table": "bought_ad_log", "times": 1})
    data = sb.dump(fake)
    assert len(data["tables"]["bought_ad_log"]) == 1501                  # the second, steady read has the new row
    tables, users = big()
    with pytest.raises(sb.BackupError, match="kept changing"):
        sb.dump(Fake(tables, users, change_while_reading={"table": "bought_ad_log", "times": 99}))


def test_files_are_written_private_and_a_failed_run_keeps_the_last_good_copy():
    tables, users = sample()
    sb.refresh(NOW, Fake(tables, users))
    root = sb.folder()
    assert json.loads((root / "tables" / "bought_accounts.json").read_text())[0]["email"] == "a@x.test"
    assert json.loads((root / "auth_users.json").read_text())[0]["id"] == "u1"
    assert "insert into public.bought_accounts" in (root / "restore.sql").read_text()
    assert json.loads((root / "manifest.json").read_text())["rows"]["bought_accounts"] == 1
    assert oct((root / "restore.sql").stat().st_mode & 0o777) == "0o600" and oct(root.stat().st_mode & 0o777) == "0o700"
    later = NOW + timedelta(days=1)
    with pytest.raises(sb.BackupError, match="Could not read bought_ads"):
        sb.refresh(later, Fake(tables, users, fail="bought_ads"))
    assert json.loads((root / "tables" / "bought_accounts.json").read_text())[0]["email"] == "a@x.test"      # untouched
    s = sb.status(later)
    assert s["ok_at"] == "2026-12-09T03:30:00Z" and "bought_ads" in s["error"] and not s["stale"]
    assert sb.status(NOW + timedelta(days=3))["stale"]
    sb.refresh(later, Fake(tables, users))
    assert sb.status(later)["error"] is None


def test_status_is_quiet_when_supabase_is_not_in_use(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL")
    assert sb.status(NOW) is None
    monkeypatch.setenv("SUPABASE_URL", "https://abc.supabase.co")
    s = sb.status(NOW)
    assert s["ok_at"] is None and s["stale"]                                  # set up but never saved: the dashboard warns


def test_the_sql_quotes_everything_safely():
    tables, _ = sample()
    sql = sb.restore_sql(tables, "now")
    assert "'Ann''s \"shop\"'" in sql and "null" in sql and "'line1\nline2 — ü'" in sql
    assert """'{"k": "it''s", "n": [1, null, true]}'::jsonb""" in sql
    assert "overriding system value" in sql and "pg_get_serial_sequence('public.bought_ad_notices', 'id')" in sql
    assert sql.index("bought_accounts") < sql.index("bought_ads") < sql.index("bought_ad_notices") and sql.strip().endswith("commit;")


def test_sign_in_accounts_come_back_with_their_old_ids_and_twice_is_fine():
    _, users = sample()
    fake = Fake({}, users)
    assert sb.restore_auth_users(users, fake) == {"made": 1, "existed": 0, "failed": []}
    assert fake.created[0]["id"] == "u1" and fake.created[0]["email_confirm"] is True and fake.created[0]["user_metadata"] == {"name": "Ann"}
    assert sb.restore_auth_users(users, fake) == {"made": 0, "existed": 1, "failed": []}
    bad = lambda *a, **k: (500, {}, None)
    assert sb.restore_auth_users(users, bad)["failed"] == ["a@x.test: HTTP 500"]


def test_restore_runs_psql_only_after_every_account_exists(tmp_path, monkeypatch):
    tables, users = sample()
    sb.refresh(NOW, Fake(tables, users))
    ran = []
    monkeypatch.setattr(sb.subprocess, "run", lambda cmd, **k: ran.append(cmd) or type("R", (), {"returncode": 0, "stderr": "", "stdout": ""})())
    res = sb.restore(sb.folder(), "postgres://x", Fake({}, users))
    assert res["applied"] and ran[0][:2] == ["psql", "postgres://x"] and ran[0][-1].endswith("restore.sql")
    ran.clear()
    with pytest.raises(sb.BackupError, match="not loaded"):
        sb.restore(sb.folder(), "postgres://x", lambda *a, **k: (500, {}, None))
    assert ran == []
    assert sb.restore(sb.folder(), "", Fake({}, users))["applied"] is False


@pytest.mark.skipif(not (shutil.which("node") and (ROOT / "backend" / "node_modules" / "@electric-sql").is_dir()), reason="needs node and backend/node_modules")
def test_the_restore_sql_rebuilds_a_database_made_by_the_real_migrations(tmp_path):
    seed = tmp_path / "seed.json"
    run = lambda *a: subprocess.run(["node", str(CHECK), *a], cwd=ROOT / "backend", capture_output=True, text=True, timeout=180)
    r = run("seed", str(seed))
    assert r.returncode == 0, r.stderr
    dump = json.loads(seed.read_text())
    assert sum(len(v) for v in dump["tables"].values()) > 20
    sql = tmp_path / "restore.sql"
    sql.write_text(sb.restore_sql(dump["tables"], "test"), encoding="utf-8")
    r = run("restore", str(seed), str(sql))
    assert r.returncode == 0, r.stderr[-1500:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert all(out["same"].values()), [t for t, ok in out["same"].items() if not ok]       # every table identical, even after running twice
    assert out["nextNotice"] > out["maxNotice"]                                              # new rows carry on after the restored ids


def test_the_nightly_backup_takes_the_saved_ads_database_along(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("deploy_backup", ROOT / "deploy" / "backup.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    tables, users = sample()
    sb.refresh(NOW, Fake(tables, users))
    dest = mod.backup(sb.folder().parent, tmp_path / "backups", 14, NOW)
    assert (dest / "supabase" / "restore.sql").is_file() and (dest / "supabase" / "tables" / "bought_accounts.json").is_file()
