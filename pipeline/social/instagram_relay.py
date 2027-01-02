"""VPS-only, Instagram-only Zernio transport for the released Bought videos."""
from __future__ import annotations

import http.client
import json
import os
import re
import stat
from pathlib import Path
from urllib.parse import urlsplit

from .. import desk as dk
from . import brand

HOST = "api.zernio.com"
ID = re.compile(r"[a-f0-9]{24}")
KEY = re.compile(r"[A-Za-z0-9._~-]{30,512}")
DISABLED = frozenset(("engagement", "messages", "contacts", "analytics", "ads", "telephony",
                      "billing", "webhooks", "commerce", "calendar", "files", "creator_campaigns", "money"))
ENABLE = Path("/etc/bought/allow-instagram-setup")
STAGE = dk.ROOT / ".cache" / "instagram-setup"


class RelayError(Exception):
    """Messages here must be safe to display. Never include response bodies or credentials."""


def api(key, method, path, body=None, dedupe=None):
    """Fixed TLS destination, no redirects, retries, request logging or arbitrary URLs."""
    if not KEY.fullmatch(key) or not path.startswith("/") or path.startswith("//"):
        raise RelayError("Invalid publishing configuration.")
    headers = {"Authorization": "Bearer " + key, "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if dedupe:
        headers["Idempotency-Key"] = dedupe
    conn = http.client.HTTPSConnection(HOST, timeout=15)
    try:
        conn.request(method, "/v2" + path, json.dumps(body).encode() if body is not None else None, headers)
        response = conn.getresponse()
        if response.status not in (200, 201, 202):
            raise RelayError(f"Zernio returned HTTP {response.status}.")
        data = json.loads(response.read(1_048_577))
        if not isinstance(data, dict):
            raise RelayError("Zernio did not return an API object.")
        return data
    except (OSError, ValueError, http.client.HTTPException, RecursionError):
        raise RelayError("The Zernio API response could not be verified.") from None
    finally:
        conn.close()


def setup_open(now):
    """An operator on the VPS must open a short, single-use enrollment window."""
    try:
        gate, directory = ENABLE.lstat(), STAGE.lstat()
        return (stat.S_ISREG(gate.st_mode) and gate.st_uid == 0 and not gate.st_mode & 0o022
                and 0 <= now.timestamp() - gate.st_mtime < 1200 and STAGE.resolve() == STAGE
                and stat.S_ISDIR(directory.st_mode) and directory.st_uid == os.getuid()
                and not directory.st_mode & 0o077)
    except OSError:
        return False


def stage_key(now, key):
    """The credential can only go into a new private file, never overwrite the active key."""
    if not setup_open(now) or not KEY.fullmatch(key):
        raise RelayError("Use the new API key during the enrollment window.")
    try:
        fd = os.open(STAGE / "key", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(key)
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        raise RelayError("The temporary credential slot is not available.") from None


def profile(key):
    result = api(key, "GET", "/auth/verify")
    info, user = result.get("key") or {}, result.get("user") or {}
    profiles = info.get("profileIds")
    if (user.get("email") != brand.YOUTUBE_LOGIN or info.get("permission") != "read-write"
            or info.get("scope") != "profiles" or not isinstance(profiles, list) or len(profiles) != 1
            or not ID.fullmatch(profiles[0]) or not DISABLED.issubset(info.get("disabledResourceGroups") or [])):
        raise RelayError("Choose only the Bought profile with Accounts and Publishing enabled.")
    return profiles[0]


def login_url(now):
    if not setup_open(now):
        raise RelayError("The setup window has closed.")
    key = (STAGE / "key").read_text("ascii")
    pid = profile(key)
    answer = api(key, "POST", "/connections", {
        "platform": "instagram", "profileId": pid, "loginMethod": "instagram_login",
        "expectedUsername": brand.HANDLES["instagram"], "scopes": ["posting"]})
    url = answer.get("authUrl") or ""
    parsed = urlsplit(url)
    if (answer.get("platform") != "instagram" or answer.get("profileId") != pid
            or answer.get("status") != "awaiting_authorization" or parsed.scheme != "https"
            or parsed.netloc not in ("www.instagram.com", "instagram.com", "api.instagram.com",
                                    "zernio.com", "api.zernio.com")
            or not url.isascii() or not url.isprintable() or key in url):
        raise RelayError("Zernio did not return an Instagram authorization link.")
    return url
