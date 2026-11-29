"""Library images: pictures we may show in any video (CC0, public domain, CC BY, CC BY-SA, or our own), each with one
plain sentence saying what it shows, because the editor plans videos without seeing the pictures.

  python -m pipeline explainer image add FILE --about "Rows of servers in a data hall" --license CC0 \
         --source https://… --credit "Jane Doe" [--tags datacenter,servers] [--id lib-data-hall-01]

library/images/<id>.jpg|png plus <id>.json: id, about, tags, license, source_url, credit, w, h. NC and ND licences are
refused (the paper is a business and a video crops and moves the picture). The credit is shown on the frame.
"""
from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from .portraits import REFUSED, slug

DIR = Path(__file__).resolve().parent / "library" / "images"
ALLOWED = re.compile(r"^(cc0|cc-?0|pd|public domain|public-domain|cc[ -]by(-sa)?([ -]?\d(\.\d)?)?|ours|own|bought)$", re.I)


def licence_ok(lic: str) -> bool:
    lic = (lic or "").strip()
    return bool(ALLOWED.match(lic)) and not REFUSED.search(lic)


def add(file, about: str, license: str, source: str = "", credit: str = "", tags=(), image_id: str = "", out_dir: Path = DIR) -> dict:
    from PIL import Image
    about = " ".join(str(about or "").split())
    if len(about) < 8:
        raise ValueError("--about is required: one plain sentence saying what the picture shows (the editor can't see it)")
    if not licence_ok(license):
        raise ValueError(f"licence {license!r} is not allowed: use CC0, public domain, CC BY, CC BY-SA or ours (no NC, no ND)")
    if license.strip().lower() not in ("ours", "own", "bought") and not str(source).startswith(("https://", "http://")):
        raise ValueError("--source must be the picture's page (where its licence is shown)")
    if license.strip().lower().startswith("cc by") and not credit.strip():
        raise ValueError("--credit is required for a CC BY or CC BY-SA picture")
    file = Path(file)
    with Image.open(file) as im:
        w, h = im.size
        kind = im.format
    if kind not in ("JPEG", "PNG"):
        raise ValueError(f"use a JPEG or PNG file (this is {kind})")
    iid = image_id or "lib-" + slug(about)[:40].strip("-")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,60}", iid):
        raise ValueError("--id must be lower case letters, digits and dashes")
    out_dir.mkdir(parents=True, exist_ok=True)
    if (out_dir / f"{iid}.json").exists():
        raise ValueError(f"{iid} is already in the library")
    ext = "jpg" if kind == "JPEG" else "png"
    shutil.copyfile(file, out_dir / f"{iid}.{ext}")
    meta = {"id": iid, "about": about, "tags": [t.strip() for t in tags if t.strip()], "license": license.strip(), "source_url": source, "credit": credit.strip(),
            "w": w, "h": h, "file": f"{iid}.{ext}", "added": datetime.now(timezone.utc).strftime("%Y-%m-%d")}
    (out_dir / f"{iid}.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n")
    return meta


def all_images(folder: Path = DIR) -> list:
    out = []
    for p in sorted(Path(folder).glob("*.json")):
        meta = json.loads(p.read_text())
        if (Path(folder) / meta.get("file", "")).exists():
            out.append(meta)
    return out


def path_of(image_id: str, folder: Path = DIR):
    for meta in all_images(folder):
        if meta["id"] == image_id:
            return Path(folder) / meta["file"], meta
    return None, None
