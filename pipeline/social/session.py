"""A token that is still good: refresh it when it is about to end, and say plainly when it cannot be refreshed."""
from __future__ import annotations

from datetime import timedelta

from . import accounts, oauth, store
from .platforms import PostError, http

RETRY_AFTER = timedelta(minutes=5)


def due(a: dict, now) -> bool:
    return bool(a.get("expires_at")) and now >= store.parse(a["expires_at"]) - accounts.REFRESH_BEFORE


def fresh(desk, platform: str, now, request=http) -> dict | None:
    a = accounts.get(desk, platform)
    if not a:
        return None
    if a["status"] == "reconnect":
        raise PostError(f"{platform} needs to be connected again on the desk: {a.get('error') or 'its sign-in ended'}")
    if not due(a, now):
        return a
    login = oauth.NETWORK_LOGIN[platform]
    if not oauth.can_refresh(login):
        accounts.mark_error(desk, now, platform, "The sign-in ended. Connect it again.", needs_reconnect=True)
        raise PostError(f"{platform} sign-in ended; connect it again on the desk")
    if a.get("tried_at") and a.get("error") and now - store.parse(a["tried_at"]) < RETRY_AFTER:
        raise PostError(a["error"])
    try:
        tokens = oauth.refresh(login, a.get("refresh_token"), a.get("access_token"), request)
    except PostError as e:
        accounts.mark_error(desk, now, platform, str(e), needs_reconnect=a.get("refresh_expires_at") is not None and now >= store.parse(a["refresh_expires_at"]))
        raise
    accounts.update_tokens(desk, now, platform, tokens)
    return accounts.get(desk, platform)


def sweep(desk, now, request=http) -> list[str]:
    """Refresh every account that ends within a day, so a quiet week does not let a sign-in lapse."""
    done = []
    for r in desk.execute("SELECT platform, expires_at, status FROM social_accounts WHERE expires_at IS NOT NULL AND status='connected'").fetchall():
        if now >= store.parse(r["expires_at"]) - timedelta(days=1) and oauth.can_refresh(oauth.NETWORK_LOGIN[r["platform"]]):
            try:
                a = accounts.get(desk, r["platform"])
                accounts.update_tokens(desk, now, r["platform"], oauth.refresh(oauth.NETWORK_LOGIN[r["platform"]], a.get("refresh_token"), a.get("access_token"), request))
                done.append(r["platform"])
            except PostError as e:
                accounts.mark_error(desk, now, r["platform"], str(e))
    return done
