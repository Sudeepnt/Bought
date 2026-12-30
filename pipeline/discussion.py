"""Shared discussion for published issues. Reader keys stay private."""
import hashlib
import re
import secrets
import sqlite3

KEY = re.compile(r"[a-f0-9]{64}")
REQUEST_ID = re.compile(r"[a-z0-9-]{1,80}")
BANNED = re.compile(r"guarantee[ds]?\s+(returns?|profits?)|risk[- ]free|100%\s*safe|\bcures?\b|get rich", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS comments (
    id TEXT PRIMARY KEY, issue TEXT NOT NULL, thread TEXT NOT NULL,
    owner TEXT NOT NULL, request_id TEXT NOT NULL, parent TEXT REFERENCES comments(id),
    name TEXT NOT NULL, body TEXT NOT NULL, created INTEGER NOT NULL,
    edited INTEGER NOT NULL DEFAULT 0, deleted INTEGER NOT NULL DEFAULT 0,
    UNIQUE(issue, thread, owner, request_id)
);
CREATE INDEX IF NOT EXISTS comments_thread ON comments(issue, thread, created);
CREATE TABLE IF NOT EXISTS votes (
    comment TEXT NOT NULL REFERENCES comments(id), reader TEXT NOT NULL,
    value INTEGER NOT NULL CHECK (value IN (-1, 1)), PRIMARY KEY(comment, reader)
);
CREATE TABLE IF NOT EXISTS reports (
    comment TEXT NOT NULL REFERENCES comments(id), reader TEXT NOT NULL,
    created INTEGER NOT NULL, PRIMARY KEY(comment, reader)
);
"""


class DiscussionError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def connect(path):
    conn = sqlite3.connect(path, timeout=5, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    return conn


def reader_key(header):
    token = header.removeprefix("Bearer ")
    return hashlib.sha256(token.encode()).hexdigest() if KEY.fullmatch(token) and token != header else None


def snapshot(conn, issue, thread, reader):
    counts = dict(conn.execute(
        "SELECT thread, COUNT(*) FROM comments WHERE issue=? AND deleted=0 GROUP BY thread", (issue,)
    ))
    result = {"counts": counts}
    if thread is not None:
        rows = conn.execute("""
            SELECT c.id,c.parent,c.name,c.body,c.created,c.edited,c.deleted,c.owner=? AS mine,
                   1+COALESCE((SELECT SUM(value) FROM votes WHERE comment=c.id),0) AS score,
                   COALESCE((SELECT value FROM votes WHERE comment=c.id AND reader=?),0) AS vote,
                   EXISTS(SELECT 1 FROM reports WHERE comment=c.id AND reader=?) AS reported
              FROM comments c WHERE issue=? AND thread=? ORDER BY created,c.id
        """, (reader or "", reader, reader, issue, thread))
        result["comments"] = [dict(row) for row in rows]
        for row in result["comments"]:
            if row["deleted"] or row["reported"]:
                row["body"] = ""
    return result


def clean_body(conn, issue, thread, reader, data):
    body = data.get("body")
    if not isinstance(body, str) or not 2 <= len(body.strip()) <= 1000 or "\0" in body:
        raise DiscussionError("Write a comment between 2 and 1,000 characters.")
    body = body.strip()
    if BANNED.search(body):
        raise DiscussionError("Comments can’t promise guaranteed returns, cures or risk-free results.")
    if re.search(r"https?://", body, re.I) and not conn.execute(
        "SELECT 1 FROM comments WHERE issue=? AND thread=? AND owner=? AND deleted=0", (issue, thread, reader)
    ).fetchone():
        raise DiscussionError("Links are allowed after your first comment in a thread.")
    return body


def write(conn, issue, thread, reader, data, now):
    """Serialize checks and writes so retries and concurrent requests agree."""
    conn.execute("BEGIN IMMEDIATE")
    with conn:
        comment_id = apply(conn, issue, thread, reader, data, now)
        result = snapshot(conn, issue, thread, reader)
        result["id"] = comment_id
    return result


def apply(conn, issue, thread, reader, data, now):
    action = data.get("action")
    if action == "post":
        key = data.get("requestId")
        if not isinstance(key, str) or not REQUEST_ID.fullmatch(key):
            raise DiscussionError("Invalid comment request.")
        previous = conn.execute(
            "SELECT id FROM comments WHERE issue=? AND thread=? AND owner=? AND request_id=?",
            (issue, thread, reader, key),
        ).fetchone()
        if previous:
            return previous["id"]
        name = data.get("name")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 24 or re.search(r"[\x00-\x1f\x7f]", name):
            raise DiscussionError("Keep your display name to 24 characters or less.")
        body = clean_body(conn, issue, thread, reader, data)
        parent = data.get("parent")
        depth, ancestor = 0, parent
        while ancestor is not None:
            row = find_comment(conn, issue, thread, ancestor)
            if depth == 0 and row["deleted"]:
                raise DiscussionError("This comment was deleted.")
            depth += 1
            if depth > 3:
                raise DiscussionError("Reply to an earlier comment in this thread.")
            ancestor = row["parent"]
        cid = secrets.token_hex(16)
        conn.execute("""
            INSERT INTO comments(id,issue,thread,owner,request_id,parent,name,body,created)
            VALUES(?,?,?,?,?,?,?,?,?)
        """, (cid, issue, thread, reader, key, parent, name.strip(), body, now))
        return cid

    row = find_comment(conn, issue, thread, data.get("id"))
    cid = row["id"]
    if action in ("edit", "delete", "restore"):
        if row["owner"] != reader:
            raise DiscussionError("Only the author can change this comment.", 403)
        if action == "edit":
            if row["deleted"]:
                raise DiscussionError("This comment was deleted.")
            body = clean_body(conn, issue, thread, reader, data)
            conn.execute("UPDATE comments SET body=?,edited=1 WHERE id=?", (body, cid))
        else:
            conn.execute("UPDATE comments SET deleted=? WHERE id=?", (action == "delete", cid))
    elif row["deleted"]:
        raise DiscussionError("This comment was deleted.")
    elif action == "vote":
        value = data.get("value")
        if type(value) is not int or value not in (-1, 0, 1):
            raise DiscussionError("Invalid vote.")
        if value:
            conn.execute("""
                INSERT INTO votes VALUES(?,?,?) ON CONFLICT(comment,reader)
                DO UPDATE SET value=excluded.value
            """, (cid, reader, value))
        else:
            conn.execute("DELETE FROM votes WHERE comment=? AND reader=?", (cid, reader))
    elif action == "report":
        conn.execute("INSERT OR IGNORE INTO reports VALUES(?,?,?)", (cid, reader, now))
    elif action == "unreport":
        conn.execute("DELETE FROM reports WHERE comment=? AND reader=?", (cid, reader))
    else:
        raise DiscussionError("Unknown discussion action.")
    return cid


def find_comment(conn, issue, thread, cid):
    if isinstance(cid, str) and re.fullmatch(r"[a-f0-9]{32}", cid):
        row = conn.execute("SELECT * FROM comments WHERE issue=? AND thread=? AND id=?", (issue, thread, cid)).fetchone()
        if row:
            return row
    raise DiscussionError("Comment not found in this discussion.", 404)
