"""Only complete Bought snapshots should count toward retention or dashboard health."""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from deploy import backup as job
from pipeline import dashboard, desk


NOW = datetime(2026, 12, 30, 3, 30, tzinfo=timezone.utc)


def seed(folder):
    folder.mkdir()
    db = sqlite3.connect(folder / "desk.db")
    with db:
        db.execute("CREATE TABLE items(id INTEGER PRIMARY KEY)")
        db.execute("INSERT INTO items VALUES (17)")
    db.close()


def test_keep_fourteen_real_backups_even_with_other_server_folders(tmp_path):
    data, root = tmp_path / "data", tmp_path / "backups"
    seed(data)
    root.mkdir()
    other = ["automatic-resume-20261218T160645Z", "web-before-deploy", "2026-02-31T030000Z",
             "2026-12-01T030000Z.manual", "2025-11-01T130000Z", ".unfinished"]
    other += [f"source-images-{n}" for n in range(18)]
    for name in other:
        (root / name).mkdir()
        (root / name / "keep").write_text("user copy")
    # The target looks like a snapshot, but it lives outside the backup root.
    (root / "2024-01-01T000000Z").symlink_to(data, target_is_directory=True)
    (root / "2024-01-02T000000Z").write_text("file")
    saved = [job.backup(data, root, 14, NOW + timedelta(days=i)) for i in range(17)]
    assert [p for p in saved if p.exists()] == saved[-14:]
    assert all((root / name / "keep").read_text() == "user copy" for name in other)
    assert (root / "2024-01-01T000000Z").is_symlink() and (data / "desk.db").exists()
    assert (root / "2024-01-02T000000Z").read_text() == "file"
    assert saved[-1].stat().st_mode & 0o077 == 0
    db = sqlite3.connect(f"file:{saved[-1] / 'desk.db'}?mode=ro", uri=True)
    assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert db.execute("SELECT id FROM items").fetchone() == (17,)
    db.close()


def test_failed_copy_keeps_last_good_backup_and_no_new_dated_directory(tmp_path, monkeypatch):
    data, root = tmp_path / "data", tmp_path / "backups"
    seed(data)
    old = job.backup(data, root, 1, NOW)
    (data / "supabase").mkdir()

    def fail(*args, **kwargs):
        raise OSError("copy interrupted")

    monkeypatch.setattr(job.shutil, "copytree", fail)
    with pytest.raises(OSError, match="interrupted"):
        job.backup(data, root, 1, NOW + timedelta(days=1))
    assert list(root.iterdir()) == [old]
    assert (old / "desk.db").is_file()


def test_never_write_through_an_existing_destination_symlink(tmp_path):
    data, root, outside = tmp_path / "data", tmp_path / "backups", tmp_path / "outside"
    seed(data)
    root.mkdir()
    outside.mkdir()
    (root / "2026-12-30T033000Z").symlink_to(outside, target_is_directory=True)
    with pytest.raises(FileExistsError):
        job.backup(data, root, 14, NOW)
    assert not list(outside.iterdir())


def test_dashboard_uses_real_snapshot_time_and_ignores_other_work(tmp_path, monkeypatch):
    data, root = tmp_path / "data", tmp_path / "backups"
    seed(data)
    monkeypatch.setattr(desk, "ROOT", tmp_path)
    monkeypatch.setattr(desk, "data_dir", lambda: data)
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE jobs(id INTEGER, status TEXT, started_at TEXT)")
    (root / "web-before-deploy").mkdir(parents=True)
    assert dashboard.server(db, NOW)["backup_at"] is None
    saved = job.backup(data, root, 14, NOW)
    (root / "source-images-newer").mkdir()
    (root / "2027-02-01T030000Z").symlink_to(saved, target_is_directory=True)
    assert dashboard.server(db, NOW + timedelta(days=3))["backup_at"] == NOW
    db.close()


def test_no_data_or_corrupt_input_cannot_replace_a_legacy_backup(tmp_path):
    data, root = tmp_path / "source", tmp_path / "backups"
    data.mkdir()
    root.mkdir()
    old = root / "2026-12-29T033000Z"
    seed(old)
    with pytest.raises(ValueError, match="No database"):
        job.backup(data, root, 1, NOW)
    (data / "desk.db").write_bytes(b"invalid" * 300)
    with pytest.raises(sqlite3.DatabaseError):
        job.backup(data, root, 1, NOW)
    assert list(root.iterdir()) == [old]
    assert [p for _, p in job.snapshots(root)] == [old]


def test_existing_folder_at_exact_target_name_is_untouched(tmp_path):
    data, root = tmp_path / "data", tmp_path / "backups"
    seed(data)
    existing = root / "2026-12-30T033000Z"
    existing.mkdir(parents=True)
    (existing / "keep").write_text("manual")
    with pytest.raises(FileExistsError):
        job.backup(data, root, 14, NOW)
    assert [p.name for p in existing.iterdir()] == ["keep"]
    assert not list(job.snapshots(root))
