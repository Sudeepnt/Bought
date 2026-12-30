"""Voice, caption times and the three films, with the approved studio on this server.

One heavy program runs at a time. Every line of speech and every film is kept under the hash of what it was made from, so a
restart continues with the next missing piece, and a changed article redoes only what it touches.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
from datetime import date
from pathlib import Path

from . import studio

ROOT = Path(__file__).resolve().parents[2]
SIZE, FPS = (1440, 2560), 24
SPOKEN = dict(geopolitics="technology and geopolitics", technology="technology and launches", business="business and founders")
INTRO = {
    "geopolitics": ("TECH + GEOPOLITICS", "IN TECH AND", "GEOPOLITICS"),
    "technology": ("TECHNOLOGY + LAUNCHES", "IN TECHNOLOGY", "AND LAUNCHES"),
    "business": ("BUSINESS + FOUNDERS", "IN BUSINESS", "AND FOUNDERS"),
}
WORLD_VIEW = [0, 25, 330]
EU_VIEW = [13, 51, 140]


def models():
    return Path(os.environ.get("BOUGHT_HOME") or Path.home() / ".cache/bought")


def whisper_python():
    return os.environ.get("BOUGHT_FW_PYTHON") or str(models() / "fw/bin/python")


def sound_python():
    return os.environ.get("BOUGHT_SOUND_PYTHON") or str(models() / "tts/venv/bin/python")


def key_of(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def load(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def tool_env(**extra):
    """The film tools read no news, mail or AI keys."""
    keep = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "LC_ALL", "TZ", "TMPDIR", "PLAYWRIGHT_BROWSERS_PATH", "HF_HOME", "BOUGHT_HOME", "BOUGHT_CHROMIUM")}
    keep.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(models() / "ms-playwright"))
    keep.setdefault("HF_HOME", str(models() / "hf"))
    return {**keep, "HF_HUB_OFFLINE": "1", "OMP_NUM_THREADS": "2", "PYTHONUNBUFFERED": "1", **extra}


def run(cmd, log, cwd=ROOT, timeout=3 * 3600, env=None):
    """Run one program with its output in a log file. On any trouble its whole family is stopped."""
    log = Path(log)
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as out:
        out.write(f"\n$ {' '.join(map(str, cmd))}\n".encode())
        out.flush()
        p = subprocess.Popen([str(c) for c in cmd], cwd=cwd, env=env or tool_env(), stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)
        try:
            code = p.wait(timeout=timeout)
        except BaseException:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
            raise
    if code:
        tail = log.read_text(errors="replace")[-600:]
        raise RuntimeError(f"{Path(str(cmd[0])).name} stopped with code {code}: {tail.strip()[-400:]}")


def lines_of(film, rows):
    """[(slug, text)]: the opening line, then the ten stories."""
    return [(f"{film}-intro", f"Here's what happened in the last 24 hours in {SPOKEN[film]}."), *[(r["id"], r["text"]) for r in rows]]


def map_views(path):
    """Frame the first verified country using the approved map geometry."""
    views = {"EU": EU_VIEW}
    for shape in load(path, []):
        rings = [polygon[0] for polygon in shape["polygons"] if polygon and polygon[0]]
        if not rings:
            continue
        ring = max(rings, key=len)
        longitudes = [math.radians(lon) for lon, _ in ring]
        lon = math.degrees(math.atan2(sum(math.sin(x) for x in longitudes),
                                      sum(math.cos(x) for x in longitudes)))
        latitudes = [lat for _, lat in ring]
        span = max(latitudes) - min(latitudes)
        views[shape["code"]] = [lon, (max(latitudes) + min(latitudes)) / 2, max(58, min(200, span * 4))]
    return views


def renderer_rows(rows, worlds, stories, views):
    for row, world in zip(rows, worlds, strict=True):
        story = stories[row["id"]]
        countries = [code for code in row["country"] if code in views]
        yield dict(
            id=row["id"], subject=story["subject"], title=story["title"], headline=story["title"],
            publisher=story["publisher"], date=story["source_date"][:10], location=story["geography"].upper(),
            world_id=world, country=countries, country_words=row["country_words"],
            focus=views[countries[0]] if countries else WORLD_VIEW, fact=row["fact"], caveat=row["caveat"],
            image_credit=[(story.get("image_credit") or story["publisher"]).upper() + " · SOURCE IMAGE"]
            if story.get("local_image") else None,
            supporting_video=story.get("supporting_video"),
        )


class Film:
    def __init__(self, folder, film, kit_root, kit):
        self.dir, self.film, self.kit_root, self.kit = Path(folder) / film, film, kit_root, kit
        self.voice_dir = self.dir / "voice"

    # -------------------------------------------------- speech
    def paths(self, slug, text):
        stem = self.voice_dir / f"{slug}-{key_of(text, self.kit['voice'], self.kit['files']['voice/reference.wav'])}"
        return Path(f"{stem}.raw.wav"), Path(f"{stem}.wav"), Path(f"{stem}.json")

    def lines(self, rows):
        return [(slug, text, *self.paths(slug, text)) for slug, text in lines_of(self.film, rows)]

    def unspoken(self, rows):
        return [x for x in self.lines(rows) if not x[2].is_file() and (load(x[4]) or {}).get("status") != "passed"]

    def untimed(self, rows):
        return [x for x in self.lines(rows) if (load(x[4]) or {}).get("status") != "passed"]

    def speak(self, rows):
        """The approved voice reads the lines that are still missing. One model load for all of them."""
        todo = self.unspoken(rows)
        work = studio.workspace(self.kit_root, self.kit, self.dir / "voice-studio")
        out, jobs = work / "production-voice", work / "production-jobs.json"
        shutil.rmtree(out, ignore_errors=True)              # half-written speech of an interrupted run
        out.mkdir()
        write(jobs, [dict(slug=slug, text=text) for slug, text, *_ in todo])
        names = dict(jobs=jobs, reference=work / "voice/reference.wav", out=out, home=models(), studio=work, root=ROOT)
        run([part.format(**names) for part in self.kit["voice"]], self.dir / "voice.log", cwd=work, timeout=2 * 3600)
        self.voice_dir.mkdir(parents=True, exist_ok=True)
        for slug, _, raw, *_ in todo:
            made = out / f"{slug}.wav"
            if not made.is_file() or made.stat().st_size < 10_000:
                raise RuntimeError(f"the voice wrote nothing for {slug}")
            os.replace(made, raw)

    def time_words(self, rows):
        """Pauses and word times. A line that fails its check is spoken again."""
        todo = self.untimed(rows)
        jobs = self.dir / "align-jobs.json"
        write(jobs, [dict(raw=str(raw), wav=str(wav), script=text, out=str(out)) for _, text, raw, wav, out in todo])
        run([whisper_python(), ROOT / "pipeline/production/align_words.py", jobs], self.dir / "captions.log", timeout=3600)
        failed = [x for x in todo if (load(x[4]) or {}).get("status") != "passed"]
        for _, _, raw, *_ in failed:
            raw.unlink(missing_ok=True)
        if failed:
            raise RuntimeError("Speech did not match its script and will be read again: " + ", ".join(x[0] for x in failed))

    # -------------------------------------------------- picture
    def worlds(self, issue, count=10):
        """The approved looks in turn, starting one further every day, never the same one twice in a row."""
        looks = self.kit["themes"][self.film]
        start = date.fromisoformat(issue).toordinal() % len(looks)
        return [looks[(start + n) % len(looks)] for n in range(count)]

    def key(self, issue, rows, stories):
        used = [[stories[r["id"]].get(k) for k in (
            "title", "subject", "publisher", "source_date", "geography", "local_image", "image_url",
            "image_credit", "supporting_video",
        )] for r in rows]
        return key_of(issue, lines_of(self.film, rows), rows, used, self.kit["version"])

    def finished(self, issue, rows, stories):
        done = load(self.dir / "film.json", {})
        if done.get("key") == self.key(issue, rows, stories) and Path(done["video"]).is_file() and Path(done["timeline"]).is_file():
            return done
        return None

    def render(self, issue, rows, plan):
        stories = {s["id"]: s for s in plan["stories"]}
        key = self.key(issue, rows, stories)
        work = studio.workspace(self.kit_root, self.kit, self.dir / f"studio-{key}")
        worlds = self.worlds(issue)
        label, first, second = INTRO[self.film]
        issue_day = date.fromisoformat(issue)
        labels = dict(category_label=label, intro_top="THE LAST 24 HOURS", intro_line1=first, intro_line2=second,
                      footer_label=f"ISSUE {issue_day:%d %b %Y}".upper())
        labels.update(self.kit.get("labels", {}).get(self.film, {}))
        write(work / "plan.json", plan)
        write(work / "jobs.json", [dict(slug=slug, text=text) for slug, text in lines_of(self.film, rows)])
        write(work / "edition.json", dict(issue=issue, labels=labels))
        views = map_views(work / "engine/assets/world.json") if self.film == "geopolitics" else {}
        write(work / "editorial.json", list(renderer_rows(rows, worlds, stories, views)))
        (work / "audio").mkdir(exist_ok=True)
        for slug, _, _, wav, times in self.lines(rows):
            shutil.copyfile(wav, work / "audio" / f"{slug}.wav")
            shutil.copyfile(times, work / "audio" / f"{slug}-alignment.json")
        log = self.dir / "render.log"
        run([sound_python(), "-m", "pipeline.prepare_roundup", work, "--category", self.film, "--intro", f"{self.film}-intro"], log, timeout=1800, env=tool_env(PYTHONPATH=str(ROOT)))
        episode = work / "episodes" / self.film
        names = dict(category=self.film, studio=work, home=models(), root=ROOT)
        output = work / self.kit["output"].format(**names)
        output.unlink(missing_ok=True)
        env = tool_env(NODE_OPTIONS=f"--require={ROOT / 'pipeline/production/linux_port.cjs'}", NODE_PATH=str(ROOT / "node_modules"))
        run([part.format(**names) for part in self.kit["render"]], log, cwd=work, env=env)
        if not output.is_file():
            raise RuntimeError("the renderer finished without a film")
        timeline = load(episode / "timeline.json")
        partial = self.dir / ".film.mp4"
        run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", output, "-i", episode / "soundtrack.m4a", "-map", "0:v:0", "-map", "1:a:0", "-c", "copy",
             "-movflags", "+faststart", partial], log, timeout=900)
        check_film(partial, timeline["duration"])
        final, times = self.dir / f"film-{key}.mp4", self.dir / f"timeline-{key}.json"
        os.replace(partial, final)
        shutil.copyfile(episode / "timeline.json", times)
        write(self.dir / "film.json", dict(key=key, video=str(final), timeline=str(times), worlds=worlds, duration=timeline["duration"], sha256=studio.digest(final)))


def check_film(path, seconds):
    """Size, speed, sound and length are right, every frame decodes, and the picture is not blank."""
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    info = json.loads(out)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    num, den = map(int, video["avg_frame_rate"].split("/"))
    if (video["width"], video["height"]) != SIZE or video["codec_name"] != "h264" or abs(num / den - FPS) > 0.05:
        raise ValueError(f"the film is {video['width']}x{video['height']} {video['codec_name']} at {num / den:.2f} frames, not 1440x2560 h264 at 24")
    if not audio or audio["codec_name"] != "aac" or audio["sample_rate"] != "48000":
        raise ValueError("the film has no 48 kHz AAC sound")
    if abs(float(info["format"]["duration"]) - seconds) > 0.1:
        raise ValueError(f"the film lasts {info['format']['duration']} s, its narration {seconds:.2f} s")
    from ..roundups import probe
    probe(Path(path))                                       # the publisher's own check: picture and sound end together
    # A dead 3D picture is still a valid film, so look at the picture: a frame every ten seconds must hold light and dark.
    look = subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", str(path), "-vf",
                           f"select='not(mod(n,{FPS * 10}))',scale=180:-1,signalstats,metadata=print:file=-", "-an", "-f", "null", "-"],
                          capture_output=True, text=True)
    if look.returncode:
        raise ValueError(f"the film does not decode: {look.stderr[-200:]}")
    low = [float(v) for v in re.findall(r"signalstats\.YMIN=([\d.]+)", look.stdout)]
    high = [float(v) for v in re.findall(r"signalstats\.YMAX=([\d.]+)", look.stdout)]
    if not high or any(b - a < 40 for a, b in zip(low, high)):
        raise ValueError("the film has blank pictures")
