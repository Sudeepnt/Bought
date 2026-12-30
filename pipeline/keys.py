"""Keys for the sources (API tokens). The desk sets only X's (the X box on Sources); others saved there before still apply.

Where a key comes from, in order: the desk's key store (data/source_keys.env, readable by the service user only), then the
environment (backend/.env on a laptop, /etc/bought/bought.env on the VPS). Keys never go into the repo, a sources file, a log,
"Keep a copy" or the daily backup, and the desk never shows one back: only whether it is set, where, and its last 4 characters.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

NAME = re.compile(r"^[A-Z][A-Z0-9_]{2,63}$")
FILE = "source_keys.env"

# Keys the built-in adapters know about. A source added on the desk may name any other key (key_env).
KNOWN = {
    "GITHUB_TOKEN": ("GitHub token", "Read-only, public data only (a fine-grained token with no permissions is enough). GitHub rising uses it; releases need none."),
    "X_BEARER_TOKEN": ("X API bearer token", "App-only bearer token from the X developer console. Every post read is billed: set a monthly budget first."),
    "REDDIT_CLIENT_ID": ("Reddit client id", "Only for an app Reddit approved for this use."),
    "REDDIT_CLIENT_SECRET": ("Reddit client secret", "Only for an app Reddit approved for this use."),
    "REDDIT_USER_AGENT": ("Reddit user agent", "Reddit asks for <platform>:<app id>:<version> (by /u/<account>)."),
}


def _data_dir() -> Path:
    from . import desk as dk
    return dk.data_dir()


def path() -> Path:
    return _data_dir() / FILE


def _read() -> dict:
    p = path()
    if not p.exists():
        return {}
    out = {}
    for line in p.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            if NAME.match(k.strip()):
                out[k.strip()] = v.strip()
    return out


def _write(values: dict) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("# Never commit, copy or share this file.\n")
        f.writelines(f"{k}={v}\n" for k, v in sorted(values.items()))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def get(name: str) -> str:
    if not name:
        return ""
    return _read().get(name) or os.environ.get(name, "")


def check_name(name: str) -> str:
    name = (name or "").strip()
    if not NAME.match(name):
        raise ValueError("a key name is capitals, digits and _ (like GITHUB_TOKEN)")
    return name


def put(name: str, value: str) -> None:
    name = check_name(name)
    value = (value or "").strip()
    if not value or len(value) > 4096 or any(c in value for c in "\r\n\0") or not value.isprintable():
        raise ValueError("a key is one line of printable text, at most 4096 characters")
    values = _read()
    values[name] = value
    _write(values)


def clear(name: str) -> None:
    values = _read()
    if values.pop(check_name(name), None) is not None:
        _write(values)


def status(name: str) -> dict:
    """What the desk may show: never the key."""
    desk, env = _read().get(name), os.environ.get(name)
    value = desk or env or ""
    label, help_ = KNOWN.get(name, (name, ""))
    return {"name": name, "label": label, "help": help_, "set": bool(value), "where": "desk" if desk else "server" if env else "",
            "hint": ("…" + value[-4:]) if len(value) >= 12 else ("set" if value else ""), "also_server": bool(desk and env)}


def names_for(sources) -> list:
    """Every key the sources name, the known ones first."""
    used = [s.key_env for s in sources if s.key_env]
    if any(s.type == "reddit" for s in sources):
        used += ["REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USER_AGENT"]
    return list(dict.fromkeys([k for k in KNOWN if k in used] + [k for k in KNOWN if k not in used] + used))
