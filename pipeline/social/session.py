"""A token that is still good: refresh it when it is about to end, and say plainly when it cannot be refreshed."""
from __future__ import annotations

import json
from datetime import timedelta

from . import accounts, brand, oauth, store
from . import instagram_service
from .platforms import InstagramGrantError, PostError, http

RETRY_AFTER = timedelta(minutes=5)


def meta_ready(net, now, *, due=False, force=False) -> bool:
    """Probe the exact Page or Threads profile before spending a scheduled slot.

    A developer checkpoint can deny access long before the saved token expires.
    Only a read may be retried. Do not infer the fate of a prior upload from it.
    """
    key = net.name
    if key not in ("facebook", "threads"):
        raise ValueError("Use the Facebook Page or Threads profile.")
    a = accounts.get(net.desk, key)
    if not a or a["status"] != "connected" or not brand.matches(key, a):
        return False
    check = a["settings"].get("meta_access")
    if not force and isinstance(check, dict) and check.get("at"):
        try:
            age = now - store.parse(check["at"])
        except (TypeError, ValueError):
            age = timedelta(hours=1)
        if not check.get("ok") and age < timedelta(minutes=15 if due else 60):
            return False
        if check.get("ok") and (check["at"] == store.stamp(now) or (not due and age < timedelta(hours=1))):
            return True
    # The Page credential lives in settings, separate from the parent login.
    # Compare both grants so a slow check cannot overwrite a concurrent sign-in.
    row = net.desk.execute("SELECT settings FROM social_accounts WHERE platform=?", (key,)).fetchone()
    if not row or json.loads(row[0]) != a["settings"]:
        return False
    try:
        ok = bool(net.check())
    except (PostError, AttributeError, KeyError, TypeError, ValueError, OSError):
        ok = False
    updated = net.desk.execute("""UPDATE social_accounts SET settings=json_set(settings, '$.meta_access', json(?))
        WHERE platform=? AND status='connected' AND access_token IS ? AND settings=?""",
        (json.dumps({"at": store.stamp(now), "ok": ok}), key, a["access_token"], row[0])).rowcount
    return bool(updated and ok)


def instagram_ready(net, now, *, due=False) -> bool:
    """Check Unified Login hourly and before dispatch. Never upload on a failed check."""
    a = accounts.get(net.desk, "instagram")
    if not a or not a["settings"].get("unified_login"):
        return True
    if a["status"] != "connected" or not brand.matches("instagram", a):
        return False
    if a["tried_at"]:
        elapsed = now - store.parse(a["tried_at"])
        if a["error"] and elapsed < RETRY_AFTER:
            return False
        if not due and not a["error"] and elapsed < timedelta(hours=1):
            return True
    state, problem = "connected", None
    try:
        net.check()
    except InstagramGrantError as e:
        state, problem = "reconnect", str(e)
    except (PostError, KeyError, TypeError, ValueError):
        problem = "Instagram access check unavailable. The server will check again in five minutes."
    # A simultaneous new sign-in must not be overwritten by the old check.
    updated = net.desk.execute("""UPDATE social_accounts SET status=?, error=?, tried_at=?
        WHERE platform='instagram' AND access_token=? AND status='connected'""",
        (state, problem, store.stamp(now), a["access_token"])).rowcount
    return bool(updated and not problem)


def due(a: dict, now) -> bool:
    return bool(a.get("expires_at")) and now >= store.parse(a["expires_at"]) - accounts.REFRESH_BEFORE


def fresh(desk, platform: str, now, request=http) -> dict | None:
    a = brand.publishing_account(desk, platform)
    if not a:
        return None
    if a["status"] == "reconnect":
        raise PostError(f"{platform} needs to be connected again on the desk: {a.get('error') or 'its sign-in ended'}")
    if (platform == "instagram" and a["settings"].get("system_user_id")
            and a["settings"]["system_user_id"] != instagram_service.operator_id()):
        raise InstagramGrantError("Check the configured Instagram system user before reconnecting.")
    if not due(a, now):
        return a
    if not brand.matches(platform, a):
        raise PostError(brand.reason(platform))
    if platform == "instagram" and a["settings"].get("system_user_id"):
        if a.get("tried_at") and a.get("error") and now - store.parse(a["tried_at"]) < RETRY_AFTER:
            raise PostError(a["error"])
        if not instagram_service.renew(desk, now, a, request):
            raise PostError("Instagram sign-in changed. The next run will use the new grant.")
        return accounts.get(desk, platform)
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
    """Renew short grants shortly before expiry, and long grants within a day."""
    done = []
    for r in desk.execute("SELECT platform, expires_at, status, tried_at, error FROM social_accounts WHERE expires_at IS NOT NULL AND status='connected'").fetchall():
        if r["platform"] == "reddit" and not oauth.app_ready("reddit"):
            continue
        if r["platform"] == "instagram":
            if now < store.parse(r["expires_at"]) - timedelta(days=2):
                continue
            a = accounts.get(desk, "instagram")
            if not a or not a["settings"].get("system_user_id") or a["expires_at"] != r["expires_at"]:
                continue
            retry = a["settings"].get("service_retry_at")
            if retry and now < store.parse(retry) and now < store.parse(a["expires_at"]):
                continue
            try:
                if instagram_service.renew(desk, now, a, request):
                    done.append("instagram")
            except PostError as exc:
                # An early refresh failure must never block an otherwise valid grant.
                desk.execute("""UPDATE social_accounts SET settings=json_set(settings, '$.service_retry_at', ?),
                    error=CASE WHEN expires_at<=? THEN ? ELSE error END,
                    status=CASE WHEN expires_at<=? THEN 'reconnect' ELSE status END
                    WHERE platform='instagram' AND access_token=? AND expires_at=? AND status='connected'""",
                    (store.stamp(now + RETRY_AFTER), store.stamp(now), str(exc), store.stamp(now),
                     a["access_token"], a["expires_at"]))
            continue
        login = oauth.NETWORK_LOGIN.get(r["platform"])
        if not login or not oauth.can_refresh(login):
            continue
        if r["tried_at"] and r["error"] and now - store.parse(r["tried_at"]) < RETRY_AFTER:
            continue
        window = accounts.REFRESH_BEFORE if login in ("youtube", "x", "tiktok") else timedelta(days=1)
        if now >= store.parse(r["expires_at"]) - window:
            try:
                a = accounts.get(desk, r["platform"])
                if not brand.matches(r["platform"], a):
                    continue
                accounts.update_tokens(desk, now, r["platform"], oauth.refresh(login, a.get("refresh_token"), a.get("access_token"), request))
                done.append(r["platform"])
            except PostError as e:
                accounts.mark_error(desk, now, r["platform"], str(e))
    return done
