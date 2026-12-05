"""Pictures and videos for posting: fetch from our own storage, pick the shape a network wants, build a multipart body."""
from __future__ import annotations

import secrets
import urllib.error
import urllib.request

VERTICAL = {"youtube", "instagram", "tiktok", "threads", "snapchat", "pinterest"}     # 9:16 networks; the rest get the 16:9 film


def pick_video(platform: str, media: dict) -> str | None:
    vertical, wide = media.get("reel"), media.get("video")
    return (vertical or wide) if platform in VERTICAL else (wide or vertical)


def fetch(url: str | None, limit: int = 60_000_000) -> bytes | None:
    """The file as bytes (https only, capped), or None."""
    if not url or not url.startswith("https://"):
        return None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "BoughtSocial/1.0"}), timeout=60) as r:
            data = r.read(limit + 1)
    except (urllib.error.URLError, TimeoutError, OSError):
        return None
    return data if len(data) <= limit else None


def multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    """(body, content-type) for form fields and files {name: (filename, bytes, content-type)}."""
    boundary = "----bought" + secrets.token_hex(12)
    out = []
    for k, v in fields.items():
        out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for k, (fn, data, ctype) in files.items():
        out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{fn}"\r\nContent-Type: {ctype}\r\n\r\n'.encode() + data + b"\r\n")
    out.append(f"--{boundary}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={boundary}"
