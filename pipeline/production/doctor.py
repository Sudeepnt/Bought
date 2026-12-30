"""What this server still needs before it can make a whole edition by itself. Changes nothing."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from .. import desk as dk
from . import access, films, studio, switch


def _runs(cmd, **kw):
    try:
        p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=120, **kw)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    return None if p.returncode == 0 else (p.stderr or p.stdout).strip()[-200:] or f"code {p.returncode}"


CHROMIUM = """
const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch({ headless: true, args: ['--use-angle=metal'] });
  const p = await b.newPage();
  const gl = await p.evaluate(() => { const g = document.createElement('canvas').getContext('webgl2'); return g ? g.getParameter(g.VERSION) : ''; });
  await b.close();
  if (!gl) { console.error('no 3D drawing'); process.exit(1); }
})().catch((e) => { console.error(String(e).slice(0, 180)); process.exit(1); });
"""


def checks():
    """[(what, None when fine or one sentence)]"""
    rows = [("AI access", access.problem())]
    try:
        root = studio.current()
        kit = studio.verify(root)
        rows.append(("Film studio", None))
        program = kit["voice"][0].format(home=films.models(), studio=root, root=films.ROOT, jobs="", reference="", out="")
        rows.append(("Approved voice", None if shutil.which(program) or (root / program).exists() else f"{program} is not installed"))
    except (studio.StudioMissing, ValueError) as exc:
        rows.append(("Film studio", str(exc)))
    rows.append(("Caption timing", _runs([films.whisper_python(), "-c", "from faster_whisper import WhisperModel as W; W('base', device='cpu', compute_type='int8', local_files_only=True)"], env=films.tool_env())))
    rows.append(("Sound tools", _runs([films.sound_python(), "-c", "import numpy, soundfile"])))
    env = films.tool_env(NODE_OPTIONS=f"--require={films.ROOT / 'pipeline/production/linux_port.cjs'}", NODE_PATH=str(films.ROOT / "node_modules"))
    rows.append(("Chromium with 3D", _runs(["node", "-e", CHROMIUM], env=env, cwd=films.ROOT)))
    rows.append(("ffmpeg", None if shutil.which("ffmpeg") and shutil.which("ffprobe") else "ffmpeg is not installed"))
    free = shutil.disk_usage(dk.out_dir() if dk.out_dir().exists() else films.ROOT).free / 1e9
    rows.append(("Disk space", None if free > 15 else f"only {free:.0f} GB free; an edition and a private copy need about 15"))
    if shutil.which("systemctl"):
        rows.append(("Server timer", _runs(["systemctl", "is-active", "--quiet", "bought-production.timer"]) and "bought-production.timer is not running"))
    return rows


def report():
    rows = checks()
    for what, problem in rows:
        print(f"{'ok     ' if not problem else 'MISSING'}  {what}{': ' + problem if problem else ''}")
    print("Real editions are made by", "this server." if switch.on() else "the desktop automation still (python -m pipeline.production on, after a passed private run).")
    return 0 if not any(p for _, p in rows) else 1
