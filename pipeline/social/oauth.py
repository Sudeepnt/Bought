"""Signing in to the networks that use OAuth. App ids and secrets come from the
server's settings files (names in APPS). Tokens go to accounts.py.

The legacy Meta login can serve both networks. A dedicated Instagram configuration
uses Unified Login independently of the Facebook Page and its credentials.
Callback addresses (register these exactly): {site}/oauth/<login>/callback, e.g. https://bought.media/oauth/x/callback."""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
import urllib.parse
from dataclasses import dataclass

from . import accounts, brand
from .platforms import PostError, env, http, instagram_publish_access

GRAPH = (env("BOUGHT_META_GRAPH_VERSION") or "v23.0")
INSTAGRAM_GRAPH = "https://graph.facebook.com/v27.0"
THREADS_GRAPH = "https://graph.threads.com"
FACEBOOK_PAGE_SCOPES = ("pages_show_list", "pages_manage_posts", "pages_read_engagement")
REDDIT_UA = env("BOUGHT_REDDIT_USER_AGENT") or f"web:media.bought.publisher:1.0 (by /u/{brand.REDDIT_PROFILE})"


@dataclass(frozen=True)
class Login:
    key: str
    label: str
    authorize: str
    token: str
    scopes: tuple
    id_env: str
    secret_env: str
    sep: str = " "
    id_param: str = "client_id"
    pkce: bool = False
    basic: bool = False
    extra: tuple = ()
    networks: tuple = ()
    note: str = ""


LOGINS = {l.key: l for l in (
    Login("x", "X", "https://x.com/i/oauth2/authorize", "https://api.x.com/2/oauth2/token", ("tweet.read", "tweet.write", "media", "users.read", "offline.access"),
          "BOUGHT_X_CLIENT_ID", "BOUGHT_X_CLIENT_SECRET", pkce=True, basic=True, networks=("x",),
          note="Paid per post. Callback must be saved in the X developer console exactly."),
    Login("linkedin", "LinkedIn", "https://www.linkedin.com/oauth/v2/authorization", "https://www.linkedin.com/oauth/v2/accessToken", ("w_organization_social",),
          "BOUGHT_LINKEDIN_CLIENT_ID", "BOUGHT_LINKEDIN_CLIENT_SECRET", networks=("linkedin",),
          note="A LinkedIn Super Admin can connect the Bought Media company Page in Buffer. Personal profiles are blocked."),
    Login("youtube", "YouTube", "https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token",
          ("https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"),
          "BOUGHT_GOOGLE_CLIENT_ID", "BOUGHT_GOOGLE_CLIENT_SECRET",
          extra=(("access_type", "offline"), ("prompt", "consent"), ("login_hint", brand.YOUTUBE_LOGIN)), networks=("youtube",),
          note="Connect only @Bought.media.global. Google testing grants can expire after seven days."),
    Login("pinterest", "Pinterest", "https://www.pinterest.com/oauth/", "https://api.pinterest.com/v5/oauth/token", ("boards:read", "boards:write", "pins:read", "pins:write", "user_accounts:read"),
          "BOUGHT_PINTEREST_APP_ID", "BOUGHT_PINTEREST_APP_SECRET", sep=",", basic=True, networks=("pinterest",),
          note="Use the Bought Daily board. Public posting through the direct app requires Standard access."),
    Login("meta", "Facebook and Instagram", f"https://www.facebook.com/{GRAPH}/dialog/oauth", f"https://graph.facebook.com/{GRAPH}/oauth/access_token",
          FACEBOOK_PAGE_SCOPES + ("instagram_basic", "instagram_content_publish", "instagram_manage_insights", "business_management"),
          "BOUGHT_META_APP_ID", "BOUGHT_META_APP_SECRET", sep=",", networks=("facebook", "instagram"),
          note="Connect the selected Facebook Page." if env("BOUGHT_META_FACEBOOK_CONFIG_ID") else "Connect the Page and its linked Instagram account."),
    Login("instagram", "Instagram", "https://www.facebook.com/dialog/oauth", INSTAGRAM_GRAPH + "/oauth/access_token",
          ("instagram_basic", "instagram_content_publish", "instagram_manage_insights"),
          "BOUGHT_META_APP_ID", "BOUGHT_META_APP_SECRET", sep=",",
          networks=("instagram",) if env("BOUGHT_META_INSTAGRAM_CONFIG_ID") else (),
          note="Connect the designated professional Instagram profile through Meta Unified Login."),
    Login("threads", "Threads", "https://threads.com/oauth/authorize", THREADS_GRAPH + "/oauth/access_token", ("threads_basic", "threads_content_publish", "threads_manage_insights"),
          "BOUGHT_THREADS_APP_ID", "BOUGHT_THREADS_APP_SECRET", sep=",", networks=("threads",)),
    Login("reddit", "Reddit", "https://www.reddit.com/api/v1/authorize", "https://www.reddit.com/api/v1/access_token", ("identity", "submit", "read"),
          "BOUGHT_REDDIT_CLIENT_ID", "BOUGHT_REDDIT_CLIENT_SECRET", basic=True, extra=(("duration", "permanent"),), networks=("reddit",),
          note="Reddit requires approval. Link submissions cannot deliver the three native videos."),
    Login("tiktok", "TikTok", "https://www.tiktok.com/v2/auth/authorize/", "https://open.tiktokapis.com/v2/oauth/token/", ("user.info.basic", "video.publish", "video.list"),
          "BOUGHT_TIKTOK_CLIENT_KEY", "BOUGHT_TIKTOK_CLIENT_SECRET", sep=",", id_param="client_key", networks=("tiktok",),
          note="An approved partner and verified Bought channel are required for automatic public videos."),
)}
NETWORK_LOGIN = {n: l.key for l in LOGINS.values() for n in l.networks}
APPS = {l.key: (l.id_env, l.secret_env) for l in LOGINS.values()}
APPS["instagram"] += ("BOUGHT_META_INSTAGRAM_CONFIG_ID", "BOUGHT_INSTAGRAM_USERNAME")


def creds(login: str) -> tuple[str, str]:
    l = LOGINS[login]
    return env(l.id_env), env(l.secret_env)


def app_ready(login: str) -> bool:
    if login == "reddit":
        from .reddit_video import approved
        if not approved():
            return False
    if login == "linkedin":  # Browser authorization is always via an individual member.
        return False
    return all(env(key) for key in APPS[login])


def callback_uri(site: str, login: str) -> str:
    return f"{site.rstrip('/')}/oauth/{login}/callback"


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def form(d: dict) -> bytes:
    return urllib.parse.urlencode({k: v for k, v in d.items() if v is not None}).encode()


def _basic(cid: str, secret: str) -> dict:
    return {"Authorization": "Basic " + base64.b64encode(f"{cid}:{secret}".encode()).decode()}


def authorize_url(login: str, site: str, state: str, challenge: str | None) -> str:
    l = LOGINS[login]
    cid, _ = creds(login)
    q = {l.id_param: cid, "redirect_uri": callback_uri(site, login), "response_type": "code", "scope": l.sep.join(l.scopes), "state": state, **dict(l.extra)}
    if login == "meta" and (config_id := env("BOUGHT_META_FACEBOOK_CONFIG_ID")):
        del q["scope"]
        q["config_id"] = config_id
    if login == "instagram":
        if not app_ready(login):
            raise PostError("Instagram Unified Login needs a configuration and the intended profile.")
        del q["scope"]
        q.update(config_id=env("BOUGHT_META_INSTAGRAM_CONFIG_ID"), prompt="login",
                 display="popup", override_default_response_type="true")
    if l.pkce:
        q.update(code_challenge=challenge, code_challenge_method="S256")
    return l.authorize + "?" + urllib.parse.urlencode(q)


def _tok(status: int, body: dict, what: str) -> dict:
    if status >= 300 or not body.get("access_token"):
        raise PostError(f"{what}: {status} {str(body.get('error_description') or body.get('error') or body.get('message') or body)[:160]}")
    return body


def exchange(login: str, site: str, code: str, verifier: str | None, request=http) -> dict:
    """The code the network sent back, for tokens: {access_token, refresh_token?, expires_in?, refresh_expires_in?, scope?}."""
    l = LOGINS[login]
    cid, secret = creds(login)
    ru = callback_uri(site, login)
    if login in ("meta", "instagram"):
        q = urllib.parse.urlencode({"client_id": cid, "client_secret": secret, "redirect_uri": ru, "code": code})
        t = _tok(*request("GET", f"{l.token}?{q}")[:2], "Meta sign-in")
        if login == "instagram":
            # Unified Login already issued a business integration system user token.
            return t
        q = urllib.parse.urlencode({"grant_type": "fb_exchange_token", "client_id": cid, "client_secret": secret, "fb_exchange_token": t["access_token"]})
        return _tok(*request("GET", f"{l.token}?{q}")[:2], "Meta long-lived token")
    if login == "threads":
        s, b, _ = request("POST", l.token, headers={"Content-Type": "application/x-www-form-urlencoded"},
                          raw=form({"client_id": cid, "client_secret": secret, "grant_type": "authorization_code", "redirect_uri": ru, "code": code}))
        t = _tok(s, b, "Threads sign-in")
        q = urllib.parse.urlencode({"grant_type": "th_exchange_token", "client_secret": secret, "access_token": t["access_token"]})
        return _tok(*request("GET", f"{THREADS_GRAPH}/access_token?{q}")[:2], "Threads long-lived token")
    body = {"grant_type": "authorization_code", "code": code, "redirect_uri": ru}
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if l.basic:
        headers.update(_basic(cid, secret))
        if login == "x":
            body["client_id"] = cid
            body["code_verifier"] = verifier
    else:
        body[l.id_param] = cid
        body["client_secret"] = secret
    if login == "reddit":
        headers["User-Agent"] = REDDIT_UA
    s, b, _ = request("POST", l.token, headers=headers, raw=form(body))
    return _tok(s, b, f"{l.label} sign-in")


def can_refresh(login: str) -> bool:
    return login in ("x", "youtube", "pinterest", "threads", "reddit", "tiktok")


def refresh(login: str, refresh_token: str | None, access_token: str | None, request=http) -> dict:
    """New tokens from a refresh token (Threads: from the current long-lived token)."""
    l = LOGINS[login]
    cid, secret = creds(login)
    if login == "threads":
        q = urllib.parse.urlencode({"grant_type": "th_refresh_token", "access_token": access_token})
        return _tok(*request("GET", f"{THREADS_GRAPH}/refresh_access_token?{q}")[:2], "Threads refresh")
    body = {"grant_type": "refresh_token", "refresh_token": refresh_token}
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if l.basic:
        headers.update(_basic(cid, secret))
    else:
        body[l.id_param] = cid
        body["client_secret"] = secret
    if login == "reddit":
        headers["User-Agent"] = REDDIT_UA
    s, b, _ = request("POST", l.token, headers=headers, raw=form(body))
    return _tok(s, b, f"{l.label} refresh")


def _get(request, url, token, what, headers=None):
    s, b, _ = request("GET", url, headers={"Authorization": "Bearer " + token, **(headers or {})})
    if s >= 300:
        raise PostError(f"{what}: {s} {str(b.get('detail') or b.get('error') or b.get('message') or b)[:160]}")
    return b


class InstagramConnectionError(PostError):
    """Only fixed, credential-free descriptions may be shown on the callback page."""


def _instagram_profiles(request, token):
    """A failed asset lookup must not replace the working grant or leak the OAuth response."""
    auth = {"Authorization": "Bearer " + token}
    status, result, _ = request("GET", INSTAGRAM_GRAPH + "/me/assigned_instagram_accounts?fields=id,username",
                                headers=auth)
    if status == 200 and isinstance(result, dict) and isinstance(result.get("data"), list):
        return result
    reason = result.get("error") if isinstance(result, dict) else {}
    code = reason.get("code") if isinstance(reason, dict) else None
    if code == 100:
        # A portfolio integration can be listed in Business Suite without
        # the actual grant containing the permissions checked at consent.
        app, secret = creds("instagram")
        check, details, _ = request("POST", INSTAGRAM_GRAPH + "/debug_token",
            headers={"Authorization": "Bearer " + app + "|" + secret,
                     "Content-Type": "application/x-www-form-urlencoded"},
            raw=form({"method": "GET", "input_token": token}))
        data = details.get("data") if isinstance(details, dict) else None
        if check == 200 and isinstance(data, dict) and data.get("app_id") == app:
            if data.get("is_valid") is not True or data.get("type") != "SYSTEM_USER":
                raise InstagramConnectionError("Meta did not issue a valid Instagram business integration grant.")
            granted = data.get("scopes")
            if isinstance(granted, list):
                missing = [scope for scope in LOGINS["instagram"].scopes if scope not in granted]
                if missing:
                    raise InstagramConnectionError("Meta did not grant " + ", ".join(missing) + ". Check the Instagram business integration.")
                if any(scope not in LOGINS["instagram"].scopes + ("public_profile",) for scope in granted):
                    raise InstagramConnectionError("Use only the Bought Instagram profile, publishing and insights permissions.")
                # A verified, explicitly pinned asset is enough for a single-account publisher.
                # Still require the profile ID, handle and publishing access before saving.
                profile_id = brand.IDS["instagram"]
                response, profile, _ = request("GET", f"{INSTAGRAM_GRAPH}/{profile_id}?fields=id,username", headers=auth)
                if response == 200 and isinstance(profile, dict) and profile.get("id") == profile_id:
                    return {"data": [profile]}
                raise InstagramConnectionError("Meta lists the requested scopes but did not grant access to @boughtmediahq.")
    raise InstagramConnectionError("Meta could not list the Instagram profiles assigned to this app.")


def discover(login: str, tokens: dict, request=http) -> list[dict]:
    """Who signed in, and where we can post: a list of {platform, name, external_id, settings} (tokens added by the caller unless the entry carries its own)."""
    t = tokens["access_token"]
    if login == "x":
        d = _get(request, "https://api.x.com/2/users/me", t, "X account")["data"]
        return [{"platform": "x", "name": "@" + d["username"], "external_id": d["id"], "settings": {}}]
    if login == "linkedin":
        raise PostError("LinkedIn personal sign-in is disabled. Use a verified Bought Media organization grant.")
    if login == "youtube":
        items = _get(request, "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true", t, "YouTube channel").get("items") or []
        if not items:
            raise PostError("That Google account has no YouTube channel. Create the channel first, then connect again.")
        if len(items) != 1 or items[0].get("id") != brand.IDS["youtube"]:
            raise PostError(brand.reason("youtube"))
        return [{"platform": "youtube", "name": items[0]["snippet"]["title"], "external_id": items[0]["id"], "settings": {}}]
    if login == "pinterest":
        u = _get(request, "https://api.pinterest.com/v5/user_account", t, "Pinterest account")
        if (brand.handle(u.get("username")) != brand.HANDLES["pinterest"]
                or str(u.get("id")) != brand.PINTEREST_ACCOUNT):
            raise PostError(brand.reason("pinterest"))
        boards = _get(request, "https://api.pinterest.com/v5/boards?page_size=100", t, "Pinterest boards").get("items") or []
        choices = [{"id": b["id"], "name": b.get("name", b["id"])} for b in boards
                   if b["id"] == brand.PINTEREST_BOARD and b.get("privacy") == "PUBLIC"
                   and brand.handle((b.get("owner") or {}).get("username")) == brand.HANDLES["pinterest"]]
        return [{"platform": "pinterest", "name": "@" + u.get("username", ""), "external_id": u.get("username"), "settings": {"choices": choices, "choice": choices[0]["id"] if choices else ""}}]
    if login == "instagram":
        expected = env("BOUGHT_INSTAGRAM_USERNAME").lstrip("@").casefold()
        result = _instagram_profiles(request, t)
        matches = [a for a in result.get("data") or [] if a.get("id") and (a.get("username") or "").casefold() == expected]
        if not expected or len(matches) != 1:
            raise PostError("Grant access to the configured Instagram profile and connect again.")
        ig = matches[0]
        choice = {"id": ig["id"], "name": "@" + ig["username"]}
        return [{"platform": "instagram", "name": choice["name"], "external_id": choice["id"],
                 "settings": {"choices": [choice], "choice": choice["id"], "unified_login": True}}]
    if login == "threads":
        d = _get(request, f"{THREADS_GRAPH}/v1.0/me?fields=id,username", t, "Threads account")
        expected = env("BOUGHT_THREADS_USERNAME").lstrip("@").casefold()
        if expected and (d.get("username") or "").casefold() != expected:
            raise PostError("Sign in with the configured Threads profile and connect again.")
        return [{"platform": "threads", "name": "@" + d.get("username", ""), "external_id": d["id"], "settings": {}}]
    if login == "reddit":
        d = _get(request, "https://oauth.reddit.com/api/v1/me", t, "Reddit account", {"User-Agent": REDDIT_UA})
        return [{"platform": "reddit", "name": "u/" + d["name"], "external_id": d["name"], "settings": {"subreddit": "u_" + d["name"]}}]
    if login == "tiktok":
        d = _get(request, "https://open.tiktokapis.com/v2/user/info/?fields=open_id,display_name,username", t, "TikTok account").get("data", {}).get("user", {})
        return [{"platform": "tiktok", "name": d.get("display_name") or d.get("username") or "TikTok account", "external_id": d.get("open_id"), "settings": {}}]
    if login == "meta":
        facebook_only = bool(env("BOUGHT_META_FACEBOOK_CONFIG_ID"))
        fields = "id,name,access_token" if facebook_only else "id,name,access_token,instagram_business_account{id,username}"
        query = urllib.parse.urlencode({"fields": fields, "limit": 25}, safe=",")
        pages = _get(request, f"https://graph.facebook.com/{GRAPH}/me/accounts?{query}", t, "Facebook Pages").get("data") or []
        pages = [p for p in pages if p["id"] == brand.IDS["facebook"]]
        if not pages:
            raise PostError("Allow access to the Bought Media Page, then connect again.")
        if len(pages) != 1 or not pages[0].get("access_token") or pages[0]["access_token"] == t:
            raise PostError("Meta did not return a separate Bought Media Page credential.")
        fb = [{"id": p["id"], "name": p["name"], "token": p["access_token"]} for p in pages]
        ig = [{"id": p["instagram_business_account"]["id"], "name": "@" + p["instagram_business_account"].get("username", ""), "token": p["access_token"], "page_id": p["id"]}
              for p in pages if p.get("instagram_business_account")]
        out = [{"platform": "facebook", "name": fb[0]["name"], "external_id": fb[0]["id"], "settings": {"choices": fb, "choice": fb[0]["id"]}}]
        if ig and not facebook_only and not env("BOUGHT_META_INSTAGRAM_CONFIG_ID"):
            out.append({"platform": "instagram", "name": ig[0]["name"], "external_id": ig[0]["id"], "settings": {"choices": ig, "choice": ig[0]["id"]}})
        return out
    raise PostError("Unknown network.")


def connect(desk, now, login: str, site: str, code: str, verifier: str | None, request=http) -> list[str]:
    """The whole callback: code to tokens, who signed in, save. Returns the networks now connected."""
    if login == "linkedin":
        raise PostError("Personal LinkedIn sign-in is disabled.")
    if login == "reddit" and not app_ready("reddit"):
        raise PostError("Reddit publishing needs approval for Bought’s own profile.")
    tokens = exchange(login, site, code, verifier, request)
    business = None
    if login == "instagram" and env("BOUGHT_INSTAGRAM_VERIFY_PORTFOLIO") == "1":
        from . import instagram_service
        try:
            business = instagram_service.verify_business_login(now, tokens["access_token"], request)
        except instagram_service.GrantProblem as exc:
            raise InstagramConnectionError(str(exc)) from None
        except (PostError, TypeError, ValueError, KeyError, AttributeError, OSError):
            raise InstagramConnectionError("The Instagram business login check failed.") from None
        tokens["expires_in"] = business["expires_in"]
        tokens["scope"] = " ".join(business["granted"])
    found = discover(login, tokens, request)
    # Check the entire grant before replacing any working account.
    for f in found:
        if not brand.matches(f["platform"], f):
            raise PostError(brand.reason(f["platform"]))
    scopes = FACEBOOK_PAGE_SCOPES if login == "meta" and env("BOUGHT_META_FACEBOOK_CONFIG_ID") else LOGINS[login].scopes
    scope = str(tokens.get("scope") or " ".join(scopes))
    if login == "instagram":
        instagram_publish_access(request, INSTAGRAM_GRAPH, {"id": found[0]["external_id"], "token": tokens["access_token"]})
    if login == "reddit" and (not tokens.get("refresh_token") or not set(scopes).issubset(scope.replace(",", " ").split())):
        raise PostError("Connect the approved Reddit account with ongoing identity, submit and read access.")
    if login == "youtube":
        # Google's granular approval can succeed even with upload unchecked.
        # Keep the previous grant untouched if daily posting would fail.
        if not set(scopes).issubset(scope.split()):
            raise PostError("Allow both YouTube uploads and read access to verify the Bought channel and its videos.")
        if not tokens.get("refresh_token"):
            raise PostError("Google did not grant offline access. Reconnect the Bought channel for daily publishing.")
    for f in found:
        # Long-lived Page grants have their own lifetime. Do not persist the parent login for Facebook.
        if f["platform"] == "instagram":
            f["settings"]["system_user_id"] = None
            if business:
                f["settings"].update(client_business_id=business["client_business_id"],
                                     config_id=env("BOUGHT_META_INSTAGRAM_CONFIG_ID"), service_retry_at=None)
        grant = {"access_token": brand.facebook_page_token(f)} if f["platform"] == "facebook" else tokens
        accounts.save(desk, now, f["platform"], name=f["name"], external_id=f["external_id"], access_token=grant["access_token"], refresh_token=grant.get("refresh_token"),
                      expires_in=grant.get("expires_in"), refresh_expires_in=accounts.refresh_lifetime(grant),
                      scopes=scope, settings=f["settings"])
    return [f["platform"] for f in found]


def start(desk, now, login: str, site: str) -> str:
    """The address to send the owner to. Raises PostError when the app id and secret are not on the server yet."""
    if login == "linkedin":
        raise PostError("Personal LinkedIn sign-in is disabled.")
    if not app_ready(login):
        raise PostError(f"{LOGINS[login].label} app keys are not on the server yet ({', '.join(APPS[login])}).")
    verifier, challenge = pkce_pair() if LOGINS[login].pkce else (None, None)
    return authorize_url(login, site, accounts.new_state(desk, now, login, verifier), challenge)
