"""Server counts for public engagement and opt-in private reading progress."""

from hashlib import sha256
import re
import secrets
import sqlite3


SCHEMA = """
CREATE TABLE IF NOT EXISTS engagement(
    issue TEXT NOT NULL, kind TEXT NOT NULL, target TEXT NOT NULL,
    reader TEXT NOT NULL, choice INTEGER NOT NULL,
    PRIMARY KEY(issue, kind, target, reader)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS reading_devices(
    reader TEXT PRIMARY KEY, profile TEXT NOT NULL
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS reading_profile_devices ON reading_devices(profile);
CREATE TABLE IF NOT EXISTS reading_progress(
    profile TEXT NOT NULL, issue TEXT NOT NULL, story TEXT NOT NULL,
    PRIMARY KEY(profile, issue, story)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS reading_links(
    code TEXT PRIMARY KEY, profile TEXT NOT NULL, expires INTEGER NOT NULL
) WITHOUT ROWID;
"""


class ActivityError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def connect(path):
    conn = sqlite3.connect(path, timeout=5)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def engagement(conn, issue, page, reader, data=None):
    stories = {str(s.get("id", i)): s["uid"] for i, s in enumerate(page["stories"])}
    targets = {
        ("poll", stories.get(key, key)): len(poll["o"])
        for key, poll in (page.get("polls") or {}).items()
        if (key == "pulse" or key in stories) and poll.get("o")
    }
    targets.update({("reaction", stories[key]): 4 for key in (page.get("rx") or {}) if key in stories})
    if data is not None:
        kind, target, choice = (data.get(field) for field in ("kind", "target", "choice"))
        size = targets.get((kind, target)) if isinstance(kind, str) and isinstance(target, str) else None
        if size is None:
            raise ActivityError("This vote is unavailable.", 404)
        if not (kind == "reaction" and choice is None or type(choice) is int and 0 <= choice < size):
            raise ActivityError("Choose one of the available options.")
        with conn:
            if choice is None:
                conn.execute("DELETE FROM engagement WHERE issue=? AND kind=? AND target=? AND reader=?",
                             (issue, kind, target, reader))
            elif kind == "poll":
                conn.execute("INSERT OR IGNORE INTO engagement VALUES(?,?,?,?,?)",
                             (issue, kind, target, reader, choice))
            else:
                conn.execute("""INSERT INTO engagement VALUES(?,?,?,?,?)
                                ON CONFLICT(issue,kind,target,reader) DO UPDATE SET choice=excluded.choice""",
                             (issue, kind, target, reader, choice))

    result = {"poll": {}, "reaction": {}}
    for (kind, target), size in targets.items():
        result[kind][target] = {"counts": [0] * size, "mine": None}
    for kind, target, choice, count, mine in conn.execute("""
        SELECT kind, target, choice, COUNT(*), MAX(reader IS ?)
        FROM engagement WHERE issue=? GROUP BY kind, target, choice
    """, (reader, issue)):
        row = result[kind].get(target)
        if row and choice < len(row["counts"]):
            row["counts"][choice] = count
            if mine:
                row["mine"] = choice
    return result


def reading_progress(conn, reader, data, now, load_edition):
    action, date = data.get("action"), data.get("issue")
    if action not in ("sync", "enable", "connect", "code", "disconnect"):
        raise ActivityError("Choose a reading sync action.")
    opened = data.get("opened", {})
    if not isinstance(opened, dict) or len(opened) > 32:
        raise ActivityError("Invalid reading progress.")
    if action != "disconnect":
        load_edition(date)
    records = []
    for day, seen in opened.items():
        if not isinstance(seen, list) or len(seen) > 250:
            raise ActivityError("Invalid reading progress.")
        stories = load_edition(day)["stories"]
        ids = {s.get("id", i): s["uid"] for i, s in enumerate(stories)}
        uids = set(ids.values())
        for item in seen:
            uid = ids.get(item) if type(item) is int else item
            if isinstance(uid, str) and uid in uids:
                records.append((day, uid))

    conn.execute("BEGIN IMMEDIATE")
    with conn:
        row = conn.execute("SELECT profile FROM reading_devices WHERE reader=?", (reader,)).fetchone()
        profile = row[0] if row else None
        if action == "disconnect":
            conn.execute("DELETE FROM reading_devices WHERE reader=?", (reader,))
            if profile and not conn.execute("SELECT 1 FROM reading_devices WHERE profile=?", (profile,)).fetchone():
                conn.execute("DELETE FROM reading_progress WHERE profile=?", (profile,))
                conn.execute("DELETE FROM reading_links WHERE profile=?", (profile,))
            return {"enabled": False}
        if action == "enable" and profile is None:
            profile = secrets.token_hex(16)
            conn.execute("INSERT INTO reading_devices VALUES(?,?)", (reader, profile))
        if action == "connect":
            if profile:
                raise ActivityError("Disconnect this browser before joining another sync.")
            code = data.get("code")
            if not isinstance(code, str) or not re.fullmatch(r"[a-f0-9]{32}", code):
                raise ActivityError("Enter the full connection code.")
            link = conn.execute(
                "DELETE FROM reading_links WHERE code=? AND expires>? RETURNING profile",
                (sha256(code.encode()).hexdigest(), now),
            ).fetchone()
            if not link:
                raise ActivityError("This connection code has expired or already been used.")
            profile = link[0]
            conn.execute("INSERT INTO reading_devices VALUES(?,?)", (reader, profile))
        if profile is None:
            return {"enabled": False}
        if records:
            conn.executemany("INSERT OR IGNORE INTO reading_progress VALUES(?,?,?)",
                             ((profile, day, uid) for day, uid in records))
        result = {"enabled": True, "read": [row[0] for row in conn.execute(
            "SELECT story FROM reading_progress WHERE profile=? AND issue=?", (profile, date)
        )]}
        if action == "code":
            conn.execute("DELETE FROM reading_links WHERE expires<=? OR profile=?", (now, profile))
            code = secrets.token_hex(16)
            conn.execute("INSERT INTO reading_links VALUES(?,?,?)", (sha256(code.encode()).hexdigest(), profile, now + 600))
            result["code"] = code
        return result
