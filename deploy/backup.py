"""Copies every SQLite database in pipeline/data (subscribers, the desk, the news), the saved Supabase data (pipeline/data/supabase) plus the admin secrets into one dated
folder, using SQLite's own backup so a copy taken while the server writes is still consistent. Keeps the newest --keep snapshots.

  python deploy/backup.py /srv/bought/backups --keep 14
"""
import argparse
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAMP = "%Y-%m-%dT%H%M%SZ"


def snapshots(root: Path):
    """Other tools also store rollback folders here. Count only dated database snapshots."""
    for folder in root.glob("????-??-??T??????Z"):
        if folder.is_symlink() or not folder.is_dir():
            continue
        try:
            stamp = datetime.strptime(folder.name, STAMP).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if folder.name != stamp.strftime(STAMP):
            continue
        # A marker alone cannot make an empty folder a valid backup.
        legacy = folder / "desk.db"
        marker = folder / ".bought-backup"
        if legacy.is_file() and not legacy.is_symlink():
            yield stamp, folder
        elif marker.is_file() and not marker.is_symlink() and _contains_data(folder):
            yield stamp, folder


def _contains_data(folder: Path) -> bool:
    return (any(p.is_file() and not p.is_symlink() for p in folder.glob("*.db"))
            or (folder / "supabase" / "restore.sql").is_file())


def backup(data: Path, dest_root: Path, keep: int, now: datetime) -> Path:
    dest_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest = dest_root / now.astimezone(timezone.utc).strftime(STAMP)
    if dest.is_symlink() or dest.exists():
        raise FileExistsError(dest)
    # A failed copy must neither look current nor displace a good backup.
    with tempfile.TemporaryDirectory(dir=dest_root, prefix=".backup-") as tmp:
        stage = Path(tmp)
        _copy(data, stage)
        (stage / ".bought-backup").touch(mode=0o600)
        stage.rename(dest)
    completed = sorted(p for _, p in snapshots(dest_root) if p.name <= dest.name)
    for old in completed[:-max(1, keep)]:
        shutil.rmtree(old)
    return dest


def _copy(data: Path, dest: Path) -> None:
    if not data.is_dir():
        raise FileNotFoundError(data)
    for db in sorted(data.glob("*.db")):
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as src, \
                closing(sqlite3.connect(dest / db.name)) as out:
            src.backup(out)
            if out.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise sqlite3.DatabaseError(f"Failed integrity check for {db.name}")
        os.chmod(dest / db.name, 0o600)
    if (data / "supabase").is_dir():                      # the ads database, saved just before (python -m pipeline supabase-backup)
        shutil.copytree(data / "supabase", dest / "supabase", dirs_exist_ok=True)
        for p in [dest / "supabase", *(dest / "supabase").rglob("*")]:
            os.chmod(p, 0o700 if p.is_dir() else 0o600)
    for name in ("admin_password.txt", "admin_session_key", "translations.json"):
        if (data / name).exists():
            shutil.copy2(data / name, dest / name)
    if not _contains_data(dest):
        raise ValueError("No database was copied. Keeping previous snapshots.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("dest")
    ap.add_argument("--keep", type=int, default=14)
    ap.add_argument("--data", default=os.environ.get("BOUGHT_DATA") or str(ROOT / "pipeline" / "data"))
    a = ap.parse_args()
    print(backup(Path(a.data), Path(a.dest), max(1, a.keep), datetime.now(timezone.utc)))
