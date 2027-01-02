"""Optional Instagram service identity. Enabled only for a specific Meta system user.

Keep the form and renewal unavailable until a Bought operator has assigned just
the Instagram asset and its publishing app to a non-admin system user.
"""
from __future__ import annotations

from datetime import timedelta
import re

from . import accounts, brand, oauth, platforms as pf, store

PROFILE = "instagram"
SCOPE = frozenset(oauth.LOGINS[PROFILE].scopes)
# Only the owner-approved Instagram business portfolio. This is separate
# from the portfolio that owns the developer app.
BOUGHT_PORTFOLIO = "30302641556090040"


class GrantProblem(pf.PostError):
    """An operator-safe message with no provider response or credential data."""


def operator_id():
    """Meta's app-scoped tester ID, distinct from the Business Suite system-user ID."""
    uid = pf.env("BOUGHT_INSTAGRAM_SYSTEM_USER_ID")
    if (re.fullmatch(r"[1-9][0-9]{5,24}", uid) and all(oauth.creds(PROFILE))
            and brand.handle(pf.env("BOUGHT_INSTAGRAM_USERNAME")) == brand.HANDLES[PROFILE]):
        return uid
    return None


def _verified_app(token, request):
    """Only inspect credentials for this app. No token in a URL or message."""
    uid = operator_id()
    if not uid or not token or not token.isascii() or not token.isprintable() or " " in token:
        raise GrantProblem("Use Bought’s configured Instagram system user.")
    app, secret = oauth.creds(PROFILE)
    graph = oauth.INSTAGRAM_GRAPH
    # Method override keeps both credentials out of the request URL.
    status, payload, _ = request("POST", graph + "/debug_token",
        headers={**pf.FORM, "Authorization": "Bearer " + app + "|" + secret},
        raw=pf.form({"method": "GET", "input_token": token}))
    data = payload.get("data") if isinstance(payload, dict) else None
    if status != 200 or not isinstance(data, dict) or data.get("is_valid") is not True:
        raise GrantProblem("Meta could not validate the Instagram system user token.")
    if data.get("app_id") != app:
        raise GrantProblem("Use a credential issued for the Bought Media Publisher app.")
    return data


def verify_business_login(now, token, request):
    """Verify a server-side Unified Login callback before changing the employee grant."""
    data = _verified_app(token, request)
    uid = str(data.get("user_id") or "")
    if (data.get("type") != "SYSTEM_USER" or not re.fullmatch(r"[1-9][0-9]{5,24}", uid)
            or uid == operator_id()):
        raise GrantProblem("Meta did not return a business integration user for Bought.")
    permissions = data.get("scopes")
    if not isinstance(permissions, list) or not all(isinstance(x, str) for x in permissions):
        raise GrantProblem("Meta could not verify the Instagram permissions.")
    granted = set(permissions)
    if granted - SCOPE - {"business_management", "public_profile"}:
        raise GrantProblem("The business login included unrelated permissions.")
    # Only known permission names and a numeric error may enter a callback
    # message. Never interpolate provider text, IDs or the supplied grant.
    access = "Business management granted." if "business_management" in granted else "No business management grant."
    missing = sorted(SCOPE - granted)
    details = access + (" Missing " + ", ".join(missing) + "." if missing else " All Instagram permissions granted.")
    auth = {"Authorization": "Bearer " + token}
    graph = oauth.INSTAGRAM_GRAPH
    code, who, _ = request("GET", graph + "/me?fields=client_business_id", headers=auth)
    if code != 200 or not isinstance(who, dict):
        error = who.get("error") if isinstance(who, dict) else None
        number = error.get("code") if isinstance(error, dict) else None
        problem = f" (Meta {number})" if type(number) is int and -1 <= number <= 9999999 else ""
        raise GrantProblem(f"Meta could not verify the business integration{problem}. {details}")
    if not who.get("client_business_id"):
        raise GrantProblem(f"Meta did not return a business portfolio. {details}")
    if str(who["client_business_id"]) != BOUGHT_PORTFOLIO:
        raise GrantProblem(f"Meta returned a different portfolio. {details}")
    if str(who.get("id")) != uid:
        raise GrantProblem(f"The integration user does not match the verified grant. {details}")
    code, result, _ = request("GET", graph + "/me/assigned_instagram_accounts?fields=id,username", headers=auth)
    profiles = result.get("data") if code == 200 and isinstance(result, dict) else None
    assigned = (isinstance(profiles, list) and len(profiles) == 1 and isinstance(profiles[0], dict)
                and profiles[0].get("id") == brand.IDS[PROFILE]
                and brand.handle(profiles[0].get("username")) == brand.HANDLES[PROFILE]
                and not (result.get("paging") or {}).get("next"))
    if missing:
        asset = "Instagram asset assigned." if assigned else "Instagram asset assignment unconfirmed."
        raise GrantProblem(f"Bought portfolio verified. {asset} {details}")
    if not assigned:
        raise GrantProblem("Meta must assign only @boughtmediahq to the Bought Media integration.")
    limits = (data.get("expires_at"), data.get("data_access_expires_at", 0))
    if any(type(value) is not int or (value and value < now.timestamp() + 172800) for value in limits):
        raise GrantProblem("The business login expires too soon.")
    pf.instagram_publish_access(request, graph, {"id": brand.IDS[PROFILE], "token": token})
    expires = min((value for value in limits if value), default=0)
    return dict(client_business_id=BOUGHT_PORTFOLIO, granted=sorted(granted),
                expires_in=expires - int(now.timestamp()) if expires else None)


def check_integration(token, request=None):
    """Read-only preflight for a grant produced by the app's Instagram setup.

    It never installs a token. The service identity verifier below still
    requires the configured employee, regardless of this diagnostic.
    """
    request = request or pf.http
    try:
        data = _verified_app(token, request)
        if data.get("type") != "SYSTEM_USER":
            return "Meta did not issue a business system user credential."
        scopes = data.get("scopes")
        if not isinstance(scopes, list) or not all(isinstance(x, str) for x in scopes):
            return "Meta did not provide a usable list of permissions."
        missing = sorted(SCOPE.difference(scopes))
        if missing:
            return "Meta did not grant " + ", ".join(missing) + "."
        if set(scopes) - SCOPE - {"public_profile"}:
            return "The credential has additional permissions. Use an Instagram-only configuration."
        result = oauth._instagram_profiles(request, token)
        profiles = result.get("data")
        if (not isinstance(profiles, list) or len(profiles) != 1 or profiles[0].get("id") != brand.IDS[PROFILE]
                or brand.handle(profiles[0].get("username")) != brand.HANDLES[PROFILE]):
            return "The grant does not identify only @boughtmediahq."
        pf.instagram_publish_access(request, oauth.INSTAGRAM_GRAPH, {"id": brand.IDS[PROFILE], "token": token})
        if data.get("user_id") == operator_id():
            return "The configured Instagram system user has access to @boughtmediahq and its publishing quota."
        code, info, _ = request("GET", oauth.INSTAGRAM_GRAPH + "/me?fields=client_business_id",
                                headers={"Authorization": "Bearer " + token})
        if code == 200 and isinstance(info, dict) and info.get("client_business_id"):
            return "Business integration verified for @boughtmediahq. Publishing quota is accessible."
        return "The permissions work, but the identity is not the configured system user or a business integration."
    except GrantProblem as exc:
        return str(exc)
    except (pf.PostError, AttributeError, OSError, TypeError, ValueError, KeyError):
        return "Meta could not verify the Instagram profile and publishing access."


def verify(now, token, request):
    """Check the app, operator, scopes, lifetime, destination and publishing ability before saving."""
    data = _verified_app(token, request)
    graph = oauth.INSTAGRAM_GRAPH
    if data.get("user_id") != operator_id():
        raise GrantProblem("The Instagram credential does not match Bought’s app-scoped system user ID.")
    if data.get("type") != "SYSTEM_USER":
        raise GrantProblem("Meta did not identify this as a system user credential.")
    if not isinstance(data.get("scopes"), list) or frozenset(data["scopes"]) - {"public_profile"} != SCOPE:
        raise GrantProblem("Select only Instagram basic access, content publishing and insights.")
    lifetime = data.get("expires_at")
    access = data.get("data_access_expires_at", 0)
    if any(type(x) is not int or (x and x < now.timestamp() + 172800) for x in (lifetime, access)):
        raise GrantProblem("This Instagram grant has no usable lifetime.")
    lifetime = min((n for n in (lifetime, access) if n), default=0)
    key = brand.IDS[PROFILE]
    status, ig, _ = request("GET", f"{graph}/{key}?fields=id,username",
                            headers={"Authorization": "Bearer " + token})
    if (status != 200 or not isinstance(ig, dict) or ig.get("id") != key
            or brand.handle(ig.get("username")) != brand.HANDLES[PROFILE]):
        raise GrantProblem("Meta did not verify the Bought Instagram account.")
    try:
        pf.instagram_publish_access(request, graph, {"id": key, "token": token})
    except pf.PostError:
        raise GrantProblem("Meta did not confirm access to publish videos on @boughtmediahq.") from None
    return {"access_token": token, "expires_in": lifetime - int(now.timestamp()) if lifetime else None}


def connect(desk, now, token, request=None):
    try:
        grant = verify(now, token, request or pf.http)
    except GrantProblem as exc:
        raise ValueError(str(exc)) from None
    except (pf.PostError, AttributeError, OSError, TypeError, ValueError, KeyError):
        # Never send a provider message or a credential to a redirect or a log.
        raise ValueError("Instagram system user could not be verified. Check the app, profile and permissions.") from None
    key, name = brand.IDS[PROFILE], "@" + brand.HANDLES[PROFILE]
    accounts.save(desk, now, PROFILE, name=name, external_id=key, **grant, scopes=" ".join(sorted(SCOPE)),
                  settings={"choices": [{"id": key, "name": name}], "choice": key, "unified_login": True,
                            "system_user_id": operator_id(), "service_retry_at": None})


def renew(desk, now, account, request):
    """Refresh only expiring system tokens. A concurrent operator sign-in always wins."""
    if (not account.get("expires_at") or not operator_id() or account["status"] != "connected"
            or account["settings"].get("system_user_id") != operator_id()
            or not brand.matches(PROFILE, account) or store.parse(account["expires_at"]) <= now):
        raise pf.PostError("Reconnect the designated Instagram system user.")
    app, secret = oauth.creds(PROFILE)
    token = account["access_token"]
    try:
        code, payload, _ = request("POST", oauth.INSTAGRAM_GRAPH + "/oauth/access_token",
            headers=pf.FORM, raw=pf.form({"method": "GET", "grant_type": "fb_exchange_token",
                "fb_exchange_token": token, "set_token_expires_in_60_days": "true",
                "client_id": app, "client_secret": secret}))
        if code != 200:
            raise pf.PostError("Renewal unavailable")
        grant = verify(now, payload["access_token"], request)
        expires = store.stamp(now + timedelta(seconds=grant["expires_in"]))
        if expires <= account["expires_at"]:
            raise pf.PostError("Lifetime not extended")
    except (pf.PostError, AttributeError, OSError, TypeError, ValueError, KeyError):
        raise pf.PostError("Instagram renewal failed. Check the system user and its permissions.") from None
    return bool(desk.execute("""UPDATE social_accounts SET settings=json_remove(settings, '$.service_retry_at'),
        access_token=?, expires_at=?, updated_at=?,
        tried_at=?, error=NULL WHERE platform='instagram' AND status='connected' AND access_token=?
        AND expires_at=?""", (grant["access_token"], expires, store.stamp(now), store.stamp(now),
                              token, account["expires_at"])).rowcount)
