"""Prepare a full-length Reels copy from a released master on the VPS.

Only the social worker publishes, using instagram_delivery.finish after
Meta returns a ready upload. The public newspaper files are read-only.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
import tempfile
from datetime import timedelta
from pathlib import Path

from .. import desk as dk
from . import accounts, brand, platforms as pf, store

PROFILE = "1080p-no-edit-list-v1"


def _sha(path):
    value = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def released_master(issue, position, url):
    """Bind the queue entry to the exact master used for the website copy."""
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", issue) or position not in ("1", "2", "3"):
        raise ValueError
    root = dk.public_dir().resolve()
    folder = root / "issues" / issue
    manifest = json.loads((folder / "issue.json").read_bytes())
    if (manifest["issue"] != issue or manifest.get("review_only") or manifest.get("private_review")
            or len(manifest["videos"]) != 3):
        raise ValueError
    entry = manifest["videos"][int(position) - 1]
    rel = entry["playback"]
    match = re.fullmatch(rf"issues/{issue}/shot-{position}-1080p-([a-f0-9]{{12}})\.mp4", rel)
    if (not match or url != "https://bought.media/" + rel or
            entry["video"] != f"issues/{issue}/shot-{position}.mp4"):
        raise ValueError
    path = root / entry["video"]
    if path.resolve() != path or not path.is_file():
        raise ValueError
    digest = _sha(path)
    if not digest.startswith(match[1]):
        raise ValueError
    return path, digest


def _run(*args, timeout=60):
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, check=True).stdout


def _streams(path):
    data = json.loads(_run("ffprobe", "-v", "error", "-protocol_whitelist", "file",
                           "-show_streams", "-of", "json", str(path)))
    return {s["codec_type"]: s for s in data["streams"]}


def _verify(source, target):
    streams, result = _streams(source), _streams(target)
    video, audio = result["video"], result["audio"]
    expected = streams["video"]
    duration = float(video["duration"])
    if (not 0 < target.stat().st_size <= 300_000_000 or not 3 <= duration <= 900 or
            (video["width"], video["height"], video["codec_name"], video["pix_fmt"],
             audio["codec_name"], audio["channels"], audio["sample_rate"]) !=
            (1080, 1920, "h264", "yuv420p", "aac", 2, "48000") or
            not 0 < int(video["nb_frames"]) == int(expected["nb_frames"]) or
            not math.isclose(duration, float(expected["duration"]), abs_tol=0.05) or
            not math.isclose(float(audio["duration"]), float(streams["audio"]["duration"]), abs_tol=0.10)):
        raise ValueError
    with target.open("rb") as src:
        header = src.read(4 * 1024 * 1024)
    if not 0 < header.find(b"moov") < header.find(b"mdat") or b"elst" in header[:header.find(b"mdat")]:
        raise ValueError
    _run("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file", "-threads", "1",
         "-i", str(target), "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-", timeout=300)


def _encode(source, target):
    _run("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file", "-threads", "1",
         "-i", str(source), "-map", "0:v:0", "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
         "-vf", "scale=1080:1920:flags=lanczos,setsar=1,format=yuv420p",
         "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "20",
         "-profile:v", "high", "-level", "4.1", "-g", "48", "-keyint_min", "48", "-sc_threshold", "0",
         "-bf", "0", "-flags", "+cgop", "-maxrate", "6M", "-bufsize", "12M",
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "48000",
         "-movflags", "+faststart", "-use_editlist", "0", "-avoid_negative_ts", "make_zero",
         "-video_track_timescale", "24000", "-n", str(target), timeout=600)


def video_url(desk, issue, position, url, now):
    """No drafts. Only make verified derived files available alongside the live issue."""
    live = desk.execute("SELECT date FROM issues WHERE state='live' AND live_at<=? ORDER BY live_at DESC LIMIT 1",
                        (store.stamp(now),)).fetchone()
    if not live or live["date"] != issue:
        raise pf.PostError("Only the current released edition can supply an Instagram video.")
    try:
        source, digest = released_master(issue, position, url)
        rel = f"instagram-reels/{issue}-{position}-{PROFILE}-{digest[:12]}.mp4"
        target = dk.public_dir().resolve() / rel
        if target.resolve() != target:
            raise ValueError
        folder = dk.out_dir() / "issues" / issue / "instagram"
        folder.mkdir(parents=True, exist_ok=True)
        marker = folder / (target.name + ".sha256")
        if not target.is_file() or not marker.is_file() or marker.read_text().strip() != _sha(target):
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                output = Path(tmp) / "reel.mp4"
                _encode(source, output)
                _verify(source, output)
                checksum = output.with_suffix(".sha256")
                checksum.write_text(_sha(output))
                target.parent.mkdir(parents=True, exist_ok=True)
                output.chmod(0o644)
                output.replace(target)
                checksum.replace(marker)
        return "https://bought.media/" + rel
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, subprocess.SubprocessError):
        raise pf.PostError("Instagram could not verify the full-length 1080p copy. No upload was sent.") from None


def create(net, post):
    net.require_brand()
    selected = net.sel()
    url, vertical = net.video(post)
    if (selected["id"] != brand.IDS["instagram"] or net.name != "instagram" or not vertical or not url
            or post.get("kind") != "roundup" or net.desk is None):
        raise pf.PostError("Instagram needs the released portrait video and the Bought Media account.")
    hosted = video_url(net.desk, post["issue"], post["position"], url, net.now)
    code, data, _ = net.http("POST", f"{net.graph()}/{selected['id']}/media",
        headers={"Authorization": "Bearer " + selected["token"]},
        body={"media_type": "REELS", "video_url": hosted, "share_to_feed": False,
              "caption": pf.with_link(post["text"], post["link"])[:2200]})
    if (code != 200 or not isinstance(data, dict) or data.get("error")
            or not re.fullmatch(r"[1-9][0-9]{0,23}", str(data.get("id") or ""))):
        raise pf.PostError("Instagram did not create an upload. No publish request was sent.")
    return {"id": str(data["id"]), "pending": True, "instagram_account": selected["id"],
            "ig_transport": "reels_url"}


def warm_next(desk, now):
    """Use an idle tick of the existing social worker before each daily slot."""
    cfg = store.settings(desk)
    if cfg["auto_post"] != "1" or cfg["enabled_instagram"] != "1":
        return
    account = accounts.get(desk, "instagram")
    if (not account or account["status"] != "connected" or not brand.matches("instagram", account)
            or account["settings"].get("ig_transport") != "reels_url"):
        return
    post = desk.execute("""
        SELECT * FROM social_posts WHERE platform='instagram' AND kind='roundup' AND status='planned'
            AND scheduled_at BETWEEN ? AND ?
            AND issue=(SELECT date FROM issues WHERE state='live' AND live_at<=? ORDER BY live_at DESC LIMIT 1)
        ORDER BY scheduled_at LIMIT 1""",
        (store.stamp(now + timedelta(minutes=6)), store.stamp(now + timedelta(minutes=13)), store.stamp(now))).fetchone()
    if post:
        url = pf.media.pick_video("instagram", json.loads(post["media"]))
        video_url(desk, post["issue"], json.loads(post["features"])["position"], url, now)
