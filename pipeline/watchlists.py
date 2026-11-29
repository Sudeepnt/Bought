"""Owner-editable watch lists (pipeline/watch/*.yaml). The desk's saved copy wins over the file (sourcelist.py keeps it)."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

DIR = Path(__file__).resolve().parent / "watch"
FILES = {"repos": "repos.yaml", "channels": "channels.yaml", "podcasts": "podcasts.yaml", "accounts": "accounts.yaml"}
REPO = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
CHANNEL = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
HANDLE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$")
DID = re.compile(r"^did:(plc|web):[A-Za-z0-9.:%-]{1,200}$")
DOMAIN = re.compile(r"^[a-z0-9.-]{1,253}\.[a-z]{2,63}$")
X_HANDLE = re.compile(r"^[A-Za-z0-9_]{1,15}$")


class WatchError(ValueError):
    pass


def _http(u) -> bool:
    return isinstance(u, str) and u.startswith(("https://", "http://")) and len(u) < 2000 and not any(c.isspace() for c in u)


def parse(name: str, text: str) -> dict:
    """The list's YAML, checked entry by entry. Raises WatchError with what is wrong."""
    if name not in FILES:
        raise WatchError(f"unknown watch list {name}")
    try:
        raw = yaml.safe_load(text or "") or {}
    except yaml.YAMLError as e:
        raise WatchError(f"not valid YAML: {str(e).splitlines()[0]}") from None
    if not isinstance(raw, dict):
        raise WatchError("the list must be a mapping, like the file it replaces")
    if name == "repos":
        repos = raw.get("repos") or []
        bad = [r for r in repos if not isinstance(r, str) or not REPO.match(r)]
        if bad or not isinstance(repos, list):
            raise WatchError(f"repos are owner/repo: {bad[:3]}")
        return {"repos": list(dict.fromkeys(repos))}
    if name == "channels":
        out = []
        for c in raw.get("channels") or []:
            if not isinstance(c, dict) or not CHANNEL.match(str(c.get("id", ""))):
                raise WatchError(f"a channel is {{name, id}} with a UC… id: {c!r}"[:200])
            out.append({"name": str(c.get("name") or c["id"])[:80], "id": c["id"]})
        return {"channels": out}
    if name == "podcasts":
        out = []
        for c in raw.get("podcasts") or []:
            if not isinstance(c, dict) or not _http(c.get("url")):
                raise WatchError(f"a podcast is {{name, url}}: {c!r}"[:200])
            out.append({"name": str(c.get("name") or c["url"])[:80], "url": c["url"]})
        return {"podcasts": out}
    bs = raw.get("bluesky") or {}
    accounts = []
    for a in bs.get("accounts") or []:
        a = {"handle": a} if isinstance(a, str) else a
        if not isinstance(a, dict) or not (HANDLE.match(str(a.get("handle", ""))) or DID.match(str(a.get("did", "")))):
            raise WatchError(f"a Bluesky account is a handle (and its did): {a!r}"[:200])
        if a.get("did") and not DID.match(str(a["did"])):
            raise WatchError(f"not a did: {a['did']!r}"[:200])
        accounts.append({"handle": str(a.get("handle", "")), "did": str(a.get("did", ""))})
    domains = [str(d).lower() for d in bs.get("domains") or []]
    if any(not DOMAIN.match(d) for d in domains):
        raise WatchError(f"domains are like openai.com: {[d for d in domains if not DOMAIN.match(d)][:3]}")
    mast = []
    for m in raw.get("mastodon") or []:
        if not isinstance(m, dict) or not _http(m.get("url")):
            raise WatchError(f"a Mastodon feed is {{name, url}}: {m!r}"[:200])
        mast.append({"name": str(m.get("name") or m["url"])[:80], "url": m["url"]})
    xs = (raw.get("x") or {}).get("accounts") or []
    if any(not isinstance(h, str) or not X_HANDLE.match(h) for h in xs):
        raise WatchError("X accounts are handles without @")
    subs = (raw.get("reddit") or {}).get("subreddits") or []
    if any(not isinstance(r, str) or not re.match(r"^[A-Za-z0-9_]{2,21}$", r) for r in subs):
        raise WatchError("subreddits are names without r/")
    return {"bluesky": {"accounts": accounts, "domains": domains}, "mastodon": mast, "x": {"accounts": list(dict.fromkeys(xs))},
            "reddit": {"subreddits": list(dict.fromkeys(subs))}}


def file_text(name: str) -> str:
    return (DIR / FILES[name]).read_text()


def text(name: str, desk=None) -> str:
    """The list as the owner last saved it on the desk, else the file."""
    if desk is not None:
        try:
            row = desk.execute("SELECT text FROM watch_edits WHERE list=?", (name,)).fetchone()
        except Exception:
            row = None
        if row:
            return row[0]
    return file_text(name)


def load(name: str, desk=None) -> dict:
    try:
        return parse(name, text(name, desk))
    except WatchError:
        return parse(name, file_text(name))           # a bad desk copy can't stop the sources: the file stands


def feeds(source, desk=None) -> list:
    """[(label, url)] for a watch-list source: one feed per entry."""
    if source.watch == "repos":
        return [(r, source.url.format(r)) for r in load("repos", desk)["repos"]]
    if source.watch == "channels":
        return [(c["name"], source.url.format(c["id"])) for c in load("channels", desk)["channels"]]
    if source.watch == "podcasts":
        return [(c["name"], source.url.format(c["url"])) for c in load("podcasts", desk)["podcasts"]]
    if source.watch == "mastodon":
        return [(c["name"], source.url.format(c["url"])) for c in load("accounts", desk)["mastodon"]]
    return [(source.name, source.url)]
