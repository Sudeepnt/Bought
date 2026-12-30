"""Keep the website MP4 intact. Fit a complete portrait film to a Discord upload."""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import subprocess
import tempfile
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

from .. import desk as dk
from . import store

log = logging.getLogger("bought.social")
# Leave room for the multipart body. The live hook accepted a 19,857,295-byte MP4.
NORMAL_LIMIT = 20_700_000
SMALL_LIMIT = 10_300_000


def _run(*args, timeout=60):
    try:
        return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, check=True,
                              timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"Discord 1080p {args[0]} failed ({type(exc).__name__})") from None


def _inspect(path):
    streams = json.loads(_run("ffprobe", "-v", "error", "-protocol_whitelist", "file",
                              "-show_streams", "-of", "json", str(path))).get("streams", [])
    try:
        video = next(s for s in streams if s["codec_type"] == "video")
        audio = next(s for s in streams if s["codec_type"] == "audio")
        seconds, sound = float(video["duration"]), float(audio["duration"])
        frames = int(video["nb_frames"])
        if ((video["width"], video["height"], video["codec_name"], audio["codec_name"])
                != (1080, 1920, "h264", "aac") or frames < 1 or min(seconds, sound) <= 0
                or not math.isfinite(seconds + sound)):
            raise ValueError
        return seconds, sound, frames
    except (KeyError, ValueError, TypeError, StopIteration):
        raise ValueError("Discord requires a full 1080x1920 H.264 film with AAC narration") from None


def _validate_copy(path, original, limit):
    if not 0 < path.stat().st_size <= limit:
        raise ValueError("Discord 1080p copy exceeds the attachment budget")
    seconds, sound, frames = _inspect(path)
    if frames != original[2] or abs(seconds - original[0]) > 0.05 or abs(sound - original[1]) > 0.12:
        raise ValueError("Discord 1080p copy lost frames or changed duration")
    _run("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
         "-i", str(path), "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-", timeout=240)


def _encode(source, output, seconds, limit):
    # A two-pass budget preserves the full frame rate, with a reserve for AAC + MP4 headers.
    kbps = int((limit * 0.965 - 200_000) * 8 / seconds / 1000) - 64
    if kbps < 120:
        raise ValueError("Discord 1080p film is too long to fit without severe quality loss")
    for phase in ("1", "2"):
        tail = (["-an", "-f", "null", "-"] if phase == "1" else
                ["-map", "0:a:0", "-c:a", "aac", "-ac", "1", "-b:a", "64k",
                 "-movflags", "+faststart", str(output)])
        _run("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
             "-i", str(source), "-map", "0:v:0", "-c:v", "libx264", "-threads", "2",
             "-preset", "medium", "-b:v", f"{kbps}k", "-pix_fmt", "yuv420p", "-g", "96",
             "-pass", phase, "-passlogfile", str(output.parent / "pass"), *tail, timeout=540)


def _cache(url, data, limit):
    match = re.fullmatch(r"/issues/(\d{4}-\d{2}-\d{2})/[^/]+\.mp4", urlsplit(url).path)
    if not match:
        return None
    base = dk.out_dir() / "issues" / match[1] / "discord-copies"
    return base / f"v1-{hashlib.sha256(data).hexdigest()}-{limit}.mp4"


def _read_cached(path, limit):
    if path is None or not path.is_file() or not 0 < path.stat().st_size <= limit:
        return None
    try:
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() == path.with_suffix(".sha256").read_text().strip():
            return data
    except OSError:
        pass
    return None


def attachment(url, data, limit=NORMAL_LIMIT):
    """A cache entry is private and keyed to the exact playback bytes and upload limit."""
    try:
        cache = _cache(url, data, limit) if len(data) > limit else None
        hit = _read_cached(cache, limit)
        if hit is not None:
            return hit
        if cache:
            cache.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache.parent if cache else None) as tmp:
            source, out = Path(tmp) / "source.mp4", Path(tmp) / "discord.mp4"
            source.write_bytes(data)
            original = _inspect(source)
            if len(data) <= limit:
                return data
            _encode(source, out, original[0], limit)
            _validate_copy(out, original, limit)
            result = out.read_bytes()
            if cache:
                checksum = out.with_suffix(".sha256")
                checksum.write_text(hashlib.sha256(result).hexdigest())
                out.replace(cache)
                checksum.replace(cache.with_suffix(".sha256"))
            log.info("Discord 1080p copy verified: %d -> %d bytes, %d frames", len(data), len(result), original[2])
            return result
    except OSError as exc:
        raise ValueError(f"Discord could not prepare the 1080p copy ({type(exc).__name__})") from None


def warm_next(desk, now, site, public_dir):
    """Use the existing social worker's idle time. Only read a released film on this server."""
    cfg = store.settings(desk)
    if cfg["auto_post"] != "1" or cfg["enabled_discord"] != "1":
        return
    row = desk.execute("""SELECT p.media, p.issue FROM social_posts p JOIN issues i ON i.date=p.issue
                         WHERE i.state='live' AND p.platform='discord' AND p.kind='roundup'
                         AND p.status='planned' AND p.scheduled_at BETWEEN ? AND ?
                         ORDER BY p.scheduled_at LIMIT 1""",
                       (store.stamp(now + timedelta(minutes=4)), store.stamp(now + timedelta(minutes=15)))).fetchone()
    if not row:
        return
    url = json.loads(row["media"])["video"]
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc != urlsplit(site).netloc:
        return
    if not re.fullmatch(r"/issues/" + re.escape(row["issue"]) + r"/shot-\d+-1080p[-\w]*\.mp4", parsed.path):
        return
    root = Path(public_dir).resolve()
    source = (root / parsed.path[1:]).resolve()
    if not source.is_relative_to(root) or not source.is_file() or not NORMAL_LIMIT < source.stat().st_size <= 100_000_000:
        return
    attachment(url, source.read_bytes())
