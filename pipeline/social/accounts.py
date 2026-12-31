"""Connected accounts: one row per network in the desk database, written by the sign-in flow (oauth.py) or filled from the server's settings
file for the few networks that use a plain token or password. Tokens are never shown on the desk, never logged, never put in a URL."""
from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta

from . import store

STATE_MINUTES = 15
REFRESH_BEFORE = timedelta(minutes=10)


def _row(r) -> dict | None:
    if not r:
        return None
    d = dict(r)
    d["settings"] = json.loads(d.get("settings") or "{}")
    return d


def get(desk, platform: str) -> dict | None:
    store.migrate(desk)
    return _row(desk.execute("SELECT * FROM social_accounts WHERE platform=?", (platform,)).fetchone())


def save(desk, now: datetime, platform: str, *, name=None, external_id=None, access_token=None, refresh_token=None, expires_in=None,
         refresh_expires_in=None, scopes="", settings=None) -> None:
    store.migrate(desk)
    exp = store.stamp(now + timedelta(seconds=int(expires_in))) if expires_in else None
    rexp = store.stamp(now + timedelta(seconds=int(refresh_expires_in))) if refresh_expires_in else None
    old = get(desk, platform)
    merged = {**(old["settings"] if old else {}), **(settings or {})}
    # A replacement login must pass its own live check, even during an old hold.
    if platform in ("facebook", "threads"):
        merged.pop("meta_access", None)
    if old and "choice" in old["settings"] and "choice" in merged and merged["choice"] not in [c["id"] for c in merged.get("choices", [])]:
        merged["choice"] = (merged.get("choices") or [{}])[0].get("id", "")
    desk.execute("INSERT OR REPLACE INTO social_accounts (platform, status, name, external_id, access_token, refresh_token, expires_at, refresh_expires_at, scopes, settings,"
                 " connected_at, updated_at, tried_at, error) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
                 (platform, "connected", name, external_id, access_token, refresh_token, exp, rexp, scopes, json.dumps(merged),
                  old["connected_at"] if old and old["connected_at"] else store.stamp(now), store.stamp(now)))


def refresh_lifetime(tokens: dict):
    """Pinterest uses refresh_token_expires_in on both login and rotation."""
    return tokens.get("refresh_expires_in") or tokens.get("refresh_token_expires_in")


def update_tokens(desk, now: datetime, platform: str, tokens: dict) -> None:
    """After a refresh: new access token, and a new refresh token if the network rotated it."""
    old = get(desk, platform)
    lifetime = refresh_lifetime(tokens)
    desk.execute("UPDATE social_accounts SET access_token=?, refresh_token=?, expires_at=?, refresh_expires_at=COALESCE(?, refresh_expires_at), status='connected', error=NULL,"
                 " updated_at=?, tried_at=? WHERE platform=?",
                 (tokens["access_token"], tokens.get("refresh_token") or old["refresh_token"],
                  store.stamp(now + timedelta(seconds=int(tokens["expires_in"]))) if tokens.get("expires_in") else None,
                  store.stamp(now + timedelta(seconds=int(lifetime))) if lifetime else None,
                  store.stamp(now), store.stamp(now), platform))


def mark_error(desk, now: datetime, platform: str, error: str, needs_reconnect: bool = False) -> None:
    store.migrate(desk)
    desk.execute("UPDATE social_accounts SET error=?, tried_at=?, status=CASE WHEN ? THEN 'reconnect' ELSE status END WHERE platform=?",
                 (error[:300], store.stamp(now), 1 if needs_reconnect else 0, platform))


def set_settings(desk, platform: str, patch: dict) -> None:
    a = get(desk, platform)
    if not a:
        raise ValueError("Connect that network first.")
    s = {**a["settings"], **patch}
    desk.execute("UPDATE social_accounts SET settings=? WHERE platform=?", (json.dumps(s), platform))


def disconnect(desk, platform: str) -> None:
    store.migrate(desk)
    desk.execute("DELETE FROM social_accounts WHERE platform=?", (platform,))


def selected(acct: dict) -> dict:
    """The page, board or channel in use: {id, name, token}; token falls back to the account's own."""
    s = acct["settings"]
    pick = next((c for c in s.get("choices", []) if c["id"] == s.get("choice")), None) or (s.get("choices") or [None])[0]
    if not pick:
        return {"id": acct.get("external_id"), "name": acct.get("name"), "token": acct.get("access_token")}
    return {"id": pick["id"], "name": pick.get("name"), "token": pick.get("token") or acct.get("access_token"), **{k: v for k, v in pick.items() if k not in ("id", "name", "token")}}


def new_state(desk, now: datetime, platform: str, verifier: str | None) -> str:
    store.migrate(desk)
    desk.execute("DELETE FROM social_oauth WHERE created_at<?", (store.stamp(now - timedelta(minutes=STATE_MINUTES)),))
    state = secrets.token_urlsafe(24)
    desk.execute("INSERT INTO social_oauth (state, platform, verifier, created_at) VALUES (?,?,?,?)", (state, platform, verifier, store.stamp(now)))
    return state


def take_state(desk, now: datetime, state: str):
    """(platform, verifier) for a state we issued in the last 15 minutes; it works once."""
    store.migrate(desk)
    r = desk.execute("SELECT * FROM social_oauth WHERE state=?", (state or "",)).fetchone()
    if not r:
        return None
    desk.execute("DELETE FROM social_oauth WHERE state=?", (state,))
    if store.parse(r["created_at"]) < now - timedelta(minutes=STATE_MINUTES):
        return None
    return r["platform"], r["verifier"]
