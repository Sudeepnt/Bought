#!/usr/bin/env python3
"""The approved film studio as one versioned, checked folder on the server.

The themes, maps, fonts and renderer the owner approved were made in a folder on a Mac and are not in Git. This file moves them
once and checks them for good. It uses only Python's standard library, so it also runs by itself on that Mac:

  pack    ON THE MAC, once:  python3 studio.py pack FOLDER --voice-reference voice.wav --out bought-studio.tar.gz ...
  install on the server:     python -m pipeline.production studio install bought-studio.tar.gz
  verify / find              on the server: is the installed one whole / where might an older copy be

A version is never edited. Each film works in its own folder made from it (workspace), with the Mac's paths rewritten there.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

MANIFEST = "kit.json"
SOURCE_FILES = {".js", ".cjs", ".mjs", ".ts", ".html", ".css", ".json", ".py", ".sh", ".svg", ".glsl", ".frag", ".vert", ".txt", ".md"}
SKIP_DIRS = {"node_modules", ".git", "__pycache__", "episodes", "checks", "sources", "research", "audio", "quality-2k", "versions", "venv", ".venv"}
SKIP_FILES = re.compile(r"(^\.env|^\.DS_Store$|^\._|\.(mp4|mov|m4a|log|pyc|pem|key|p12)$|^id_(rsa|ed25519)|credentials|auth\.json$)", re.I)
MAC_PATH = re.compile(r"/Users/[^/\s\"'`]+/(?:[^\"'`<>|*?\n\\)]|\\ )+")
MAC_ONLY = {"Apple graphics": re.compile(r"use-angle=metal|angle=metal", re.I), "Mac program": re.compile(r"\.app/Contents/|/opt/homebrew/"),
            "Apple video chip": re.compile(r"videotoolbox", re.I), "Apple AI chip": re.compile(r"""['"]mps['"]""")}
FILMS = ("geopolitics", "technology", "business")
REJECTED_THEMES = {"B6"}                       # Valley Commons: the owner turned it down


class StudioMissing(Exception):
    """The approved studio is not on this server yet."""


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_text(path):
    if Path(path).suffix.lower() not in SOURCE_FILES or Path(path).stat().st_size > 8 << 20:
        return None
    try:
        return Path(path).read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None


# ------------------------------------------------------------------ on the Mac

def theme_groups(themes):
    """Which looks each film may use, from their ids: T for technology, B for business, the maps for geopolitics."""
    ids = [t["id"] for t in themes if t["id"] not in REJECTED_THEMES]
    tech, business = [i for i in ids if re.match(r"T\d", i)], [i for i in ids if re.match(r"B\d", i)]
    return dict(geopolitics=[i for i in ids if i not in tech + business], technology=tech, business=business)


def pack(folder, out, version, render, output, voice, reference, include=(), themes=None):
    root = Path(folder).expanduser().resolve()
    if not (root / "engine/themes.json").is_file():
        raise SystemExit(f"{root} has no engine/themes.json, so it is not the studio folder")
    files, moved, missing = {}, {}, set()

    def take(base, under):
        for path in sorted(base.rglob("*")) if base.is_dir() else [base]:
            rel = path.relative_to(base) if base.is_dir() else Path(path.name)
            if any(p in SKIP_DIRS for p in rel.parts[:-1]) or SKIP_FILES.search(path.name) or not path.is_file():
                continue
            files[str(PurePosixPath(under, *rel.parts))] = path.resolve()

    take(root, "")
    outside = [Path(p).expanduser().resolve() for p in include]
    for path in list(files.values()):                      # files the renderer names by full path somewhere else on the Mac
        for hit in MAC_PATH.findall(read_text(path) or ""):
            there = Path(hit.replace("\\ ", " ").rstrip(" .,;:"))
            if there == root or root in there.parents:
                continue
            (outside.append(there.resolve()) if there.is_file() and not SKIP_FILES.search(there.name) else missing.add(str(there)))
    for n, path in enumerate(dict.fromkeys(outside)):
        under = f"outside/{n:02d}"
        moved[str(path)] = f"{under}/{path.name}" if path.is_file() else under
        take(path, under)
    if reference:
        files["voice/reference.wav"] = Path(reference).expanduser().resolve()
    groups = themes or theme_groups(json.loads((root / "engine/themes.json").read_text()))
    kit = dict(version=version, original_root=str(root), moved=moved, render=render, output=output, voice=voice, themes=groups,
               not_found=sorted(missing), files={name: digest(path) for name, path in sorted(files.items())})
    with tarfile.open(out, "w:gz") as tar:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / MANIFEST
            manifest.write_text(json.dumps(kit, indent=1, ensure_ascii=False))
            tar.add(manifest, MANIFEST)
        for name, path in sorted(files.items()):
            tar.add(path, name)
    size = sum(p.stat().st_size for p in files.values())
    print(f"packed {len(files)} files, {size / 1e6:.0f} MB, as {out}")
    print("themes:", json.dumps(groups))
    if missing:
        print("named by the renderer but not found or not packed (check them):", *sorted(missing), sep="\n  ")
    return kit


# ------------------------------------------------------------------ on the server

def home():
    return Path(os.environ.get("BOUGHT_STUDIO") or Path(os.environ.get("BOUGHT_HOME") or Path.home() / ".cache/bought") / "studio")


def current(where=None):
    link = Path(where or home()) / "current"
    if not (link / MANIFEST).is_file():
        raise StudioMissing("The approved film studio (themes, maps, fonts, renderer, voice sample) is not installed on this server.")
    return link.resolve()


def check_names(names):
    for name in names:
        p = PurePosixPath(name)
        if p.is_absolute() or ".." in p.parts or not p.parts or "\\" in name:
            raise ValueError(f"unsafe path in the studio file: {name}")


def verify(kit_root):
    """Every file is there and unchanged. Returns the manifest."""
    kit_root = Path(kit_root)
    kit = json.loads((kit_root / MANIFEST).read_text())
    check_names(kit["files"])
    for name, want in kit["files"].items():
        path = kit_root / name
        if not path.is_file() or path.is_symlink() or digest(path) != want:
            raise ValueError(f"studio file is missing or changed: {name}")
    for film in FILMS:
        if len(set(kit["themes"].get(film) or [])) < 3:
            raise ValueError(f"the studio needs at least three themes for the {film} film")
    if not kit.get("render") or not kit.get("output"):
        raise ValueError("the studio does not say how a film is rendered (render, output)")
    if not kit.get("voice") or "voice/reference.wav" not in kit["files"]:
        raise ValueError("the studio does not hold the approved voice (voice command and voice/reference.wav)")
    return kit


def install(archive, where=None):
    where = Path(where or home())
    where.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".installing-", dir=where) as tmp:
        stage = Path(tmp) / "kit"
        stage.mkdir()
        with tarfile.open(archive, "r:gz") as tar:
            members = tar.getmembers()
            check_names([m.name for m in members])
            if any(not m.isfile() for m in members):
                raise ValueError("the studio file may only hold ordinary files")
            for m in members:
                target = stage / m.name
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(m) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        kit = verify(stage)
        if {m.name for m in members} != {*kit["files"], MANIFEST}:
            raise ValueError("the studio file holds something its list does not name")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", kit["version"]):
            raise ValueError("the studio version is not a plain name")
        final = where / kit["version"]
        if final.exists():
            if json.loads((final / MANIFEST).read_text()) != kit:
                raise ValueError(f"version {kit['version']} is already installed with other files; pack it under a new version")
        else:
            for path in stage.rglob("*"):
                path.chmod(0o755 if path.is_dir() else 0o444)          # a version is never edited
            os.replace(stage, final)
    link = where / ".current-new"
    link.unlink(missing_ok=True)
    link.symlink_to(kit["version"])
    os.replace(link, where / "current")
    return final, kit


def mac_leftovers(kit_root, kit):
    """What in the packed files still speaks of the Mac, for a person to read. The port handles all but the last kind."""
    found = {}
    for name in kit["files"]:
        text = read_text(Path(kit_root) / name)
        for label, pattern in MAC_ONLY.items():
            if text and pattern.search(text):
                found.setdefault(label, []).append(name)
    return found


def workspace(kit_root, kit, folder):
    """A film's own working copy. Big files are hard links; source files are copies with the Mac's paths rewritten to this folder."""
    kit_root, folder = Path(kit_root), Path(folder).resolve()
    done = folder / ".kit"
    if done.is_file() and done.read_text() == kit["version"]:
        return folder
    changes = {kit["original_root"]: str(folder), **{old: str(folder / new) for old, new in kit["moved"].items()}}
    changes.update({old.replace(" ", "%20"): new.replace(" ", "%20") for old, new in list(changes.items())})
    changes.update({old.replace(" ", "\\ "): new.replace(" ", "\\ ") for old, new in list(changes.items())})
    for name in kit["files"]:
        source, target = kit_root / name, folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)
        text = read_text(source)
        if text is not None:
            for old in sorted(changes, key=len, reverse=True):
                text = text.replace(old, changes[old])
            target.write_text(text, encoding="utf-8")
        else:
            try:
                os.link(source, target)
            except OSError:
                shutil.copyfile(source, target)
    done.write_text(kit["version"])
    return folder


def find(places):
    """Folders on this server that look like (part of) the studio. Names only; nothing is opened or changed."""
    hits = []
    for place in places:
        for folder, dirs, names in os.walk(place):
            dirs[:] = [d for d in dirs if d not in ("node_modules", ".git", "ms-playwright", "hf")]
            here = Path(folder)
            if "themes.json" in names and here.name == "engine":
                hits.append(("studio folder", str(here.parent)))
            hits += [("renderer", str(here / n)) for n in names if n == "render.cjs" and "film3d" not in folder]
            hits += [("voice sample", str(here / n)) for n in names if "chatterbox" in n.lower() and n.endswith(".wav")]
            hits += [("voice script", str(here / n)) for n in names if re.search(r"(nano|chatterbox).*\.py$", n, re.I)]
    return hits


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="do", required=True)
    p = sub.add_parser("pack")
    p.add_argument("folder")
    p.add_argument("--version", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--render", required=True, help='command that renders one film, e.g. "node render.cjs {category}"')
    p.add_argument("--output", required=True, help='the film it writes, e.g. "episodes/{category}/final.mp4"')
    p.add_argument("--voice", required=True, help='command that speaks jobs.json, e.g. "{home}/nano/venv/bin/python voice.py {jobs} {reference} {out}"')
    p.add_argument("--voice-reference", required=True)
    p.add_argument("--include", action="append", default=[])
    p = sub.add_parser("install")
    p.add_argument("archive")
    sub.add_parser("verify")
    p = sub.add_parser("find")
    p.add_argument("places", nargs="*", default=["/srv/bought-archive", "/srv/bought/pipeline/out", "/srv/bought/output", "/srv/bought/models", "/srv/bought/experiments"])
    a = parser.parse_args(argv)
    if a.do == "pack":
        import shlex
        pack(a.folder, a.out, a.version, shlex.split(a.render), a.output, shlex.split(a.voice), a.voice_reference, a.include)
    elif a.do == "install":
        final, kit = install(a.archive)
        print(f"installed {kit['version']} in {final}")
        print("Mac-only parts the Linux port takes care of:", json.dumps(mac_leftovers(final, kit), indent=1))
    elif a.do == "verify":
        root = current()
        kit = verify(root)
        print(f"{kit['version']}: {len(kit['files'])} files, all unchanged")
    else:
        hits = find(a.places)
        print("\n".join(f"{kind}: {path}" for kind, path in sorted(set(hits))) or "nothing that looks like the studio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
