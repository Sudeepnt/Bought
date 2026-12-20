"""The picture library: our own reference copy of every source picture that ran, with its context, kept for future use.

  pipeline/data/library/images/<hash>.<ext>    the picture exactly as the source served it
  pipeline/data/library/images/<hash>.json     what it shows and where it came from, one entry per story that used it

This reference folder stays private (git-ignored, outside public/) and goes into
the desk's "Keep a copy". source_images.py publishes verified newspaper delivery
copies separately, preserving the original URLs, article links and attribution.
Keeping a reference copy does not confer a licence to the publisher's picture.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)
MAX_BYTES = 12_000_000
EXTENSIONS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif", "AVIF": "avif"}
RIGHTS = "publisher's picture, kept for reference; not licensed for reuse"
MIN_WIDTH = 480     # a story's picture frame is about 630 px wide: narrower than this, a picture is a blur (Techmeme's are 117 px)


def folder() -> Path:
    return Path(os.environ.get("BOUGHT_DATA") or Path(__file__).resolve().parent / "data") / "library" / "images"


def hotlink(url) -> str:
    """The address readers load the picture from: the source's own, over https. Empty when there is none."""
    url = str(url or "").strip()
    if url.startswith("http://"):
        url = "https://" + url[7:]
    return url if url.startswith("https://") and not any(c.isspace() for c in url) else ""


def download(url: str, user_agent: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=20) as res:
        data = res.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("picture is too large")
    return data


def _write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def entries(root=None) -> list:
    """Every picture in the library with its context."""
    return [json.loads(p.read_text()) for p in sorted(Path(root or folder()).glob("*.json"))]


def size(url: str, root=None):
    """(width, height) of the picture the library holds for this address, or None when it holds none."""
    for entry in entries(root):
        if url in entry.get("image_urls", []):
            return entry.get("width"), entry.get("height")
    return None


def sharp(url: str, root=None) -> bool:
    """Wide enough to fill a story's frame without a blur. Only a picture the library measured can fail: one it never
    read gets the benefit of the doubt (the site drops a narrow one as it loads, with the same limit)."""
    got = size(url, root)
    return not got or not got[0] or got[0] >= MIN_WIDTH


def keep(url: str, context: dict, user_agent: str, root=None, fetch=download) -> bool:
    """Copy one source picture into the library and note the story it ran with. False when the picture cannot be read:
    the paper then leaves it out rather than link to something broken. A story already noted is not downloaded again."""
    root = Path(root or folder())
    story = (context.get("issue"), context.get("article_id"))
    try:
        known = {}
        for path in root.glob("*.json"):
            entry = json.loads(path.read_text())
            if url in entry.get("image_urls", []) and (root / entry["file"]).exists():
                known = entry
                if any((u.get("issue"), u.get("article_id")) == story for u in entry["uses"]):
                    return True
                break
        if known:
            entry = known
        else:
            from PIL import Image
            data = fetch(url, user_agent)
            with Image.open(io.BytesIO(data)) as im:
                kind, (width, height) = im.format, im.size
                im.verify()
            if kind not in EXTENSIONS:
                raise ValueError(f"not a picture a browser shows: {kind}")
            digest = hashlib.sha256(data).hexdigest()
            name = digest[:20]
            old = root / f"{name}.json"
            entry = json.loads(old.read_text()) if old.exists() else {
                "id": name, "file": f"{name}.{EXTENSIONS[kind]}", "sha256": digest, "width": width, "height": height, "bytes": len(data),
                "rights": RIGHTS, "added": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "image_urls": [], "uses": []}
            root.mkdir(parents=True, exist_ok=True)
            _write(root / entry["file"], data)
        if url not in entry["image_urls"]:
            entry["image_urls"].append(url)
        entry["uses"] = [u for u in entry["uses"] if (u.get("issue"), u.get("article_id")) != story] + [dict(context, image_url=url)]
        _write(root / f"{entry['id']}.json", (json.dumps(entry, indent=1, ensure_ascii=False) + "\n").encode())
        return True
    except Exception as e:
        log.warning("picture not kept %s: %s", url, str(e)[:160])
        return False
