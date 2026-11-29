"""The sources as the desk sees and edits them: sources.live.yaml, plus the owner's changes kept in data/desk.db.

  source_edits  one row per changed, added or removed source: the whole entry as JSON (null = removed). The file stays as
                shipped, so an update to it still arrives for every source the owner did not touch. "Reset" drops the row.
  watch_edits   the owner's copy of a watch list (pipeline/watch/*.yaml), checked before it is saved.

Everything is checked by config.make_source before it is stored, so a bad edit can never stop an intake.
"""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path

from . import watchlists
from .config import PKG_DIR, Source, load_sources, make_source

LIVE = PKG_DIR / "sources.live.yaml"
SCHEMA = """
CREATE TABLE IF NOT EXISTS source_edits (name TEXT PRIMARY KEY, data TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS watch_edits (list TEXT PRIMARY KEY, text TEXT NOT NULL, at TEXT NOT NULL);
"""
# what the desk's form may set (key_env names a key; the key itself goes to keys.py)
EDITABLE = ("name", "type", "url", "weight", "category", "origin", "lane", "enabled", "image_rights", "max_per_day", "keywords_required",
            "incident", "watch", "path_prefix", "key_env", "key_in", "title_from_summary", "always_on_brief", "note")


def migrate(desk) -> None:
    desk.executescript(SCHEMA)


def edits(desk) -> dict:
    migrate(desk)
    return {r["name"]: (json.loads(r["data"]) if r["data"] else None) for r in desk.execute("SELECT name, data FROM source_edits")}


def effective(desk=None, path=None) -> list:
    """The sources every step uses. desk=None: the file alone (tests, a dry run)."""
    return load_sources(path or LIVE, edits(desk) if desk is not None else None)


def file_names(path=None) -> set:
    return {s.name for s in load_sources(path or LIVE)}


def as_entry(src: Source) -> dict:
    return {k: v for k, v in dataclasses.asdict(src).items() if k in EDITABLE}


def save(desk, original: str, form: dict, now_iso: str, path=None) -> Source:
    """Add (original='') or change one source. Raises ValueError (ConfigError) with what is wrong."""
    migrate(desk)
    current = {s.name: s for s in effective(desk, path)}
    entry = {}
    for k in EDITABLE:
        if k not in form:
            continue
        v = form[k]
        if k in ("enabled", "keywords_required", "incident", "title_from_summary", "always_on_brief"):
            v = str(v).lower() in ("1", "on", "true", "yes")
        elif isinstance(v, str):
            v = v.strip()
        entry[k] = v
    for k in ("enabled", "keywords_required", "incident", "title_from_summary", "always_on_brief"):
        entry.setdefault(k, False)                     # an unticked box sends nothing
    for k in ("watch", "path_prefix", "key_env", "key_in", "note", "image_rights"):
        if entry.get(k) == "":
            entry.pop(k)
    src = make_source(entry)
    if original and original not in current:
        raise ValueError(f"no source called {original}")
    if src.name != original and src.name in current:
        raise ValueError(f"there is already a source called {src.name}")
    key = original or src.name
    desk.execute("INSERT OR REPLACE INTO source_edits VALUES (?,?,?)", (key, json.dumps(as_entry(src)), now_iso))
    effective(desk, path)                              # the whole list must still load
    return src


def toggle(desk, name: str, enabled: bool, now_iso: str, path=None) -> None:
    current = {s.name: s for s in effective(desk, path)}
    if name not in current:
        raise ValueError(f"no source called {name}")
    key = next((k for k, v in edits(desk).items() if v and v.get("name") == name), name)
    desk.execute("INSERT OR REPLACE INTO source_edits VALUES (?,?,?)", (key, json.dumps({**as_entry(current[name]), "enabled": bool(enabled)}), now_iso))


def remove(desk, name: str, now_iso: str, path=None) -> None:
    """A source from the file is hidden (and can be reset); one added on the desk is deleted."""
    migrate(desk)
    key = next((k for k, v in edits(desk).items() if v and v.get("name") == name), name)
    if key in file_names(path):
        desk.execute("INSERT OR REPLACE INTO source_edits VALUES (?,?,?)", (key, None, now_iso))
    else:
        desk.execute("DELETE FROM source_edits WHERE name=?", (key,))


def reset(desk, name: str) -> None:
    migrate(desk)
    desk.execute("DELETE FROM source_edits WHERE name=? OR json_extract(data, '$.name')=?", (name, name))


def removed(desk, path=None) -> list:
    return sorted(k for k, v in edits(desk).items() if v is None and k in file_names(path))


def changed(desk) -> set:
    """Names (as they now read) that differ from the file."""
    return {(v or {}).get("name", k) for k, v in edits(desk).items() if v}


def save_watch(desk, name: str, text: str, now_iso: str) -> dict:
    migrate(desk)
    parsed = watchlists.parse(name, text)
    if len(text) > 200_000:
        raise ValueError("that list is too long")
    desk.execute("INSERT OR REPLACE INTO watch_edits VALUES (?,?,?)", (name, text, now_iso))
    return parsed


def reset_watch(desk, name: str) -> None:
    migrate(desk)
    desk.execute("DELETE FROM watch_edits WHERE list=?", (name,))


def watch_saved(desk) -> set:
    migrate(desk)
    return {r[0] for r in desk.execute("SELECT list FROM watch_edits")}


def default_path() -> Path:
    return LIVE
