"""The paper file on the desk: export, import, holds, and applying it to the issue.

Desk database (desk.db):
  video_picks  (date, article_id)       the owner's Video toggles; no toggles, no videos (unless the setting video_auto is on)
  briefings    (sha, date, part, json)  every briefing exported, so a returned file can be matched to the one it answers
  editorial    (date, briefing_sha, status, paper_json, report_json, holds, updated_at)
               status: exported | checked | skipped (the owner clicked "Publish without editor file")

How a paper file reaches readers (the issue is cut after the import, so the freeze rule holds):
  lay_out()      the editor's front (lead, top) and rank, when the file's layout passed; else today's rules
  story_entry()  the editor's kick, t, dek, gist, body, why; quotes inserted by code from their quote_id (exact by construction)
  videos         the editor's plan (paper file -> Haiku only without one -> the rules' plan) in the editor's theme recipe
A story with a hard error, or held by the owner, keeps the rule-made text and gets no editor video. The rest goes ahead.
"""
from __future__ import annotations

import base64
import io
import json
from datetime import datetime, timezone
from pathlib import Path

from .. import desk as dk
from . import briefing as bf, check, store

SCHEMA = """
CREATE TABLE IF NOT EXISTS video_picks (date TEXT NOT NULL, article_id TEXT NOT NULL, PRIMARY KEY (date, article_id));
CREATE TABLE IF NOT EXISTS briefings (sha TEXT PRIMARY KEY, date TEXT NOT NULL, part_index INTEGER NOT NULL, part_of INTEGER NOT NULL, export_id TEXT NOT NULL,
    json TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS editorial (date TEXT PRIMARY KEY, briefing_sha TEXT, export_id TEXT, status TEXT NOT NULL DEFAULT 'exported',
    paper_json TEXT, report_json TEXT, holds TEXT NOT NULL DEFAULT '[]', updated_at TEXT NOT NULL);
"""
NAMES = {v: k for k, v in bf.SECTION_IDS.items()}


def connect(desk):
    desk.executescript(SCHEMA)
    return desk


def now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

# ---------------------------------------------------------------- the owner's Video toggles


def picks(desk, date: str) -> list:
    connect(desk)
    return [r[0] for r in desk.execute("SELECT article_id FROM video_picks WHERE date=? ORDER BY rowid", (date,))]


def set_pick(desk, date: str, article_id: str, on: bool, limit: int) -> list:
    connect(desk)
    if dk.stage(desk, date) not in ("finalized", "failed"):
        raise PermissionError("videos are chosen on the finalized list, before Publish")
    if article_id not in dk.final_list(desk, date):
        raise KeyError(article_id)
    if on:
        if article_id not in picks(desk, date) and len(picks(desk, date)) >= limit:
            raise ValueError(f"at most {limit} videos per issue")
        desk.execute("INSERT OR IGNORE INTO video_picks VALUES (?,?)", (date, article_id))
    else:
        desk.execute("DELETE FROM video_picks WHERE date=? AND article_id=?", (date, article_id))
    return picks(desk, date)


def video_ids(desk, date: str, cfg) -> list:
    """The stories that get a video: the owner's toggles. None means none, unless the setting video_auto is on (then
    the first funnel_video_count of the list, the old rule)."""
    chosen = picks(desk, date)
    if chosen:
        return chosen[:cfg.funnel_video_count]
    if dk.get_settings(desk).get("video_auto") == "1":
        return dk.final_list(desk, date)[:cfg.funnel_video_count]
    return []

# ---------------------------------------------------------------- export


def export(desk, news, cfg, date: str, parts: int = 1) -> tuple:
    """(zip path, [briefings]). Raises ValueError with every reason when the briefing would be incomplete."""
    connect(desk)
    ids = dk.final_list(desk, date)
    vids = set(video_ids(desk, date, cfg))
    why = bf.blockers(news, cfg, date, ids, vids)
    if why:
        raise ValueError("Export is blocked: " + "; ".join(why) + ".")
    cat = bf.catalogue(cfg)
    hist = store.history(news, date, accepted_papers(desk, date))
    full = bf.build(news, cfg, date, ids, vids, (1, 1), cat=cat, hist=hist)
    out = [full] if parts == 1 else [bf.build(news, cfg, date, ids, vids, (i, parts), cat=cat, hist=hist) for i in range(1, parts + 1)]
    export_id = full["sha"][:16] + f"-{parts}"
    for b in {x["sha"]: x for x in [full] + out}.values():
        desk.execute("INSERT OR REPLACE INTO briefings VALUES (?,?,?,?,?,?,?)", (b["sha"], date, b["part"]["index"], b["part"]["of"], export_id, json.dumps(b, ensure_ascii=False), now_stamp()))
    desk.execute("INSERT INTO editorial (date, briefing_sha, export_id, status, updated_at) VALUES (?,?,?,'exported',?) "
                 "ON CONFLICT(date) DO UPDATE SET briefing_sha=excluded.briefing_sha, export_id=excluded.export_id, "
                 "status=CASE WHEN editorial.status='checked' THEN 'checked' ELSE 'exported' END, updated_at=excluded.updated_at", (date, full["sha"], export_id, now_stamp()))
    return bf.write_bundle(date, out, news), out


def state(desk, date: str):
    connect(desk)
    return desk.execute("SELECT * FROM editorial WHERE date=?", (date,)).fetchone()


def full_briefing(desk, date: str):
    """The whole briefing of the latest export, with every sha a returned file may carry (the parts')."""
    st = state(desk, date)
    if not st or not st["briefing_sha"]:
        return None
    row = desk.execute("SELECT json FROM briefings WHERE sha=?", (st["briefing_sha"],)).fetchone()
    if not row:
        return None
    b = json.loads(row["json"])
    b["accepted_shas"] = [r[0] for r in desk.execute("SELECT sha FROM briefings WHERE date=? AND export_id=?", (date, st["export_id"]))]
    return b


def accepted_papers(desk, before: str) -> dict:
    connect(desk)
    return {r["date"]: json.loads(r["paper_json"]) for r in desk.execute("SELECT date, paper_json FROM editorial WHERE status='checked' AND paper_json IS NOT NULL AND date<?", (before,))}

# ---------------------------------------------------------------- import


def merge(old: dict, files: list) -> dict:
    """Several files into one, merged by story id: a later file wins for the stories it has (a fix file replaces only
    the stories it lists). Requests and notes are added up."""
    base = json.loads(json.dumps(old)) if old else {}
    stories = {s["id"]: s for s in base.get("stories", []) if isinstance(s, dict) and s.get("id")}
    order = [s["id"] for s in base.get("stories", []) if isinstance(s, dict) and s.get("id")]
    requests, notes = list(base.get("library_requests", [])), list(base.get("notes_for_editor", []))
    for f in files:
        for k in ("format", "date", "briefing_sha"):
            if k in f:
                base[k] = f[k]
        for s in f.get("stories", []) if isinstance(f.get("stories"), list) else []:
            if isinstance(s, dict) and isinstance(s.get("id"), str):
                if s["id"] not in stories:
                    order.append(s["id"])
                stories[s["id"]] = s
        for r in f.get("library_requests", []) or []:
            if r not in requests:
                requests.append(r)
        for n in f.get("notes_for_editor", []) or []:
            if n not in notes:
                notes.append(n)
    base["stories"] = [stories[i] for i in order]
    base["library_requests"], base["notes_for_editor"] = requests, notes
    return base


def import_files(desk, date: str, blobs: list, replace: bool = False) -> dict:
    """Check one or more uploaded files (merged with what was imported before, unless replace) and keep the result.
    Returns the report. Raises ValueError for a file that is not JSON or answers another briefing."""
    connect(desk)
    b = full_briefing(desk, date)
    if not b:
        raise ValueError("export the bundle first: there is no briefing for this issue to check the file against")
    files = []
    for name, data in blobs:
        try:
            f = json.loads(data.decode("utf-8-sig") if isinstance(data, bytes) else data)
        except ValueError as e:
            raise ValueError(f"{name} is not valid JSON: {e}") from None
        if not isinstance(f, dict):
            raise ValueError(f"{name} is not a paper file (it is not a JSON object)")
        if f.get("briefing_sha") not in b["accepted_shas"]:
            raise ValueError(f"{name} answers another briefing (its briefing_sha is not from this issue's latest export). Export again and send that bundle")
        files.append(f)
    st = state(desk, date)
    old = json.loads(st["paper_json"]) if st and st["paper_json"] and not replace else None
    merged = merge(old, files)
    merged["briefing_sha"] = b["sha"]
    report = check.check(b, merged)
    paper = report.pop("paper", merged)
    desk.execute("UPDATE editorial SET status='checked', paper_json=?, report_json=?, updated_at=? WHERE date=?",
                 (json.dumps(paper, ensure_ascii=False), json.dumps(report, ensure_ascii=False), now_stamp(), date))
    return report


def holds(desk, date: str) -> list:
    st = state(desk, date)
    return json.loads(st["holds"]) if st else []


def set_hold(desk, date: str, article_id: str, on: bool) -> list:
    st = state(desk, date)
    if not st:
        raise ValueError("nothing imported for this issue yet")
    h = [x for x in json.loads(st["holds"]) if x != article_id] + ([article_id] if on else [])
    desk.execute("UPDATE editorial SET holds=?, updated_at=? WHERE date=?", (json.dumps(h), now_stamp(), date))
    return h


def skip(desk, date: str) -> None:
    """The owner's explicit "Publish without editor file": the issue goes out with the rule-made text."""
    connect(desk)
    desk.execute("INSERT INTO editorial (date, status, updated_at) VALUES (?,'skipped',?) ON CONFLICT(date) DO UPDATE SET status='skipped', updated_at=excluded.updated_at", (date, now_stamp()))


def clear(desk, date: str) -> None:
    """Back to review: the editorial state and the Video toggles go (the exported briefings stay, for the record)."""
    connect(desk)
    desk.execute("DELETE FROM editorial WHERE date=?", (date,))
    desk.execute("DELETE FROM video_picks WHERE date=?", (date,))


def publish_ok(desk, date: str) -> tuple:
    """(ok, reason). Publish needs an imported (checked) paper file, or the owner's explicit click to go without one."""
    st = state(desk, date)
    if st and st["status"] == "skipped":
        return True, "without an editor file: the rule-made text"
    if st and st["status"] == "checked":
        rep = json.loads(st["report_json"] or "{}")
        good = sum(1 for r in rep.get("stories", {}).values() if r["status"] != "needs_fix")
        if not good:
            return False, "no story in the imported file passed the checks: fix it, or publish without the editor file"
        return True, f"with the editor file ({good} stories ready)"
    return False, "import the editor's paper file, or click \"Publish without editor file\""

# ---------------------------------------------------------------- applying it to the issue


def usable(desk, date: str) -> dict:
    """What can reach readers: {"layout": bool, "stories": {id: paper story}} (stories that passed and are not held)."""
    st = state(desk, date)
    if not st or st["status"] != "checked" or not st["paper_json"]:
        return {"layout": False, "stories": {}}
    paper, rep = json.loads(st["paper_json"]), json.loads(st["report_json"] or "{}")
    held = set(json.loads(st["holds"]))
    ok = {sid for sid, r in rep.get("stories", {}).items() if r["status"] != "needs_fix" and sid not in held}
    stories = {s["id"]: s for s in paper.get("stories", []) if isinstance(s, dict) and s.get("id") in ok}
    layout_ok = not rep.get("issue", {}).get("errors") and len(stories) == len(rep.get("stories", {})) and not held
    return {"layout": layout_ok, "stories": stories, "briefing_sha": paper.get("briefing_sha")}


def quote_text(briefing_story: dict, qid: str):
    return next((q for q in briefing_story.get("quote_candidates", []) if q["id"] == qid), None)


def editor_fields(ps: dict, bs: dict, images: dict) -> dict:
    """The fields story_entry() and lay_out() read. Quotes are inserted from the briefing, word for word."""
    body = list(ps.get("body") or [])
    for qid in ps.get("quote_ids") or []:
        q = quote_text(bs, qid)
        if q:
            body.append(f"“{q['text']}” — {q['speaker'] or bs['source']['name']}")
    ci = ps.get("card_image") or {"use": "none"}
    card = {"use": ci.get("use", "none")}
    if card["use"] == "source" and images.get(ci.get("id"), {}).get("url"):
        card.update(url=images[ci["id"]]["url"], credit=images[ci["id"]].get("credit", ""))
    elif card["use"] == "source":
        card = {"use": "none"}
    elif card["use"] == "library":
        from ..explainer import images as libimg
        path, meta = libimg.path_of(ci.get("id", ""))
        if path:
            card.update(path=str(path), credit=meta.get("credit", ""), id=meta["id"])
        else:
            card = {"use": "none"}
    return {"section": NAMES.get(ps["section"], "Technology"), "front": ps.get("front"), "rank": ps.get("rank", 999), "kick": ps.get("kick", ""),
            "t": ps["t"], "dek": ps.get("dek", ""), "gist": list(ps.get("gist") or []), "body": body[:4], "why": ps.get("why", ""), "card_image": card,
            "geography": ps.get("geography", [])}


def engine_plan(video: dict, bs: dict, cat: dict) -> dict:
    """The editor's video in the explainer engine's own scene format. Pictures are references ("lib:<id>",
    "story:<id>") that the build turns into files."""
    portraits = {p["id"]: p for p in cat.get("portraits", [])}
    libs = {i["id"]: i for i in cat.get("library_images", [])}
    imgs = {i["id"]: i for i in bs.get("images", [])}
    scenes = []
    for sc in video.get("scenes", []):
        k = sc.get("kind")
        base = {"narration": sc.get("narration", ""), "priority": sc.get("priority", "essential")}
        if k == "explain2d":
            scenes.append({"template": sc["template"], **(sc.get("data") or {}), **base})
        elif k == "image":
            meta = libs.get(sc["id"]) if sc.get("source") == "library" else imgs.get(sc["id"], {})
            credit = (meta or {}).get("credit") or (bs["source"]["name"] if sc.get("source") == "story" else "")
            scenes.append({"template": "photo", "src": f"{'lib' if sc.get('source') == 'library' else 'story'}:{sc['id']}", "motion": sc.get("motion", "push_in"),
                           "caption": sc.get("caption", ""), "credit": credit, **base})
        elif k == "portrait":
            p = portraits.get(sc["id"], {"name": sc["id"]})
            scenes.append({"template": "object", "object": "avatar", "person": {"name": p["name"]}, "highlight": ["ring"], **base})
        elif k == "quote":
            q = quote_text(bs, sc["quote_id"]) or {"text": "", "speaker": ""}
            scenes.append({"template": "source_quote", "quote": q["text"], "source": " · ".join(x for x in (q["speaker"], bs["source"]["name"]) if x) if q["speaker"] != bs["source"]["name"] else bs["source"]["name"], **base})
        elif k == "end_card":
            scenes.append({"template": "end_card"})
    return {"story_id": bs["id"], "section": bs.get("section_hint", "Technology"), "duration_target_s": 75, "scenes": scenes, "source": "editor"}


def apply_to_issue(desk, date: str, issue: dict, cfg, news=None) -> dict:
    """The frozen issue with the editor's work attached (item["editor"], item["editor_video"]) and the owner's videos
    (issue["videos"]). Without an imported file the issue only gains the video list: everything else is today's."""
    connect(desk)
    issue["videos"] = video_ids(desk, date, cfg)
    use = usable(desk, date)
    b = full_briefing(desk, date)
    if not use["stories"] or not b:
        return issue
    by_id = {s["id"]: s for s in b["stories"]}
    images = {i["id"]: dict(i) for s in b["stories"] for i in s.get("images", [])}
    if news is not None:                                   # the briefing leaves addresses out; the store has them
        store.migrate(news)
        for r in news.execute("SELECT id, url FROM story_images"):
            if r["id"] in images:
                images[r["id"]]["url"] = r["url"]
    store_images = {}
    for slot in ("prime", "cards", "glance"):
        for item in issue.get(slot, []):
            ps = use["stories"].get(item["id"])
            bs = by_id.get(item["id"])
            if not ps or not bs:
                continue
            item["editor"] = editor_fields(ps, bs, {**images, **store_images})
            if ps.get("video") and item["id"] in issue["videos"]:
                item["editor_video"] = {"plan": engine_plan(ps["video"], bs, b["catalogue"]), "theme": ps["video"]["theme"], "music": ps["video"].get("music", "standard")}
    issue["editor_layout"] = bool(use["layout"])
    issue["editor_sha"] = use.get("briefing_sha")
    return issue

# ---------------------------------------------------------------- pictures in videos


def picture_file(ref: str, news, work: Path, mode: str = "file"):
    """The address a photo scene loads: file:// for the renderer, a small data: URI for the desk's preview. None if it
    cannot be had (the scene then shows an empty frame, and the import report has already said why)."""
    from ..explainer import images as libimg
    kind, _, iid = str(ref).partition(":")
    path = None
    if kind == "lib":
        path, _ = libimg.path_of(iid)
    elif kind == "story" and news is not None:
        row = news.execute("SELECT * FROM story_images WHERE id=?", (iid,)).fetchone()
        if row and row["license_status"] in ("free", "cleared"):
            path = work / f"img-{iid}.jpg"
            if not path.exists() and mode == "file":
                from .. import imagelib
                try:
                    data = imagelib.download(row["url"], "Mozilla/5.0 (compatible; BoughtBot/1.0)")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                except Exception:
                    path = Path(row["thumb_path"]) if row["thumb_path"] else None
            elif not path.exists():
                path = Path(row["thumb_path"]) if row["thumb_path"] else None
    if not path or not Path(path).exists():
        return None
    if mode == "file":
        return "file://" + str(Path(path).resolve())
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((640, 640))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=72)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def resolve_pictures(plan: dict, news, work: Path, mode: str = "file") -> dict:
    out = json.loads(json.dumps(plan))
    for sc in out.get("scenes", []):
        if sc.get("template") == "photo" and ":" in str(sc.get("src", "")) and not str(sc["src"]).startswith(("file:", "data:")):
            sc["src"] = picture_file(sc["src"], news, work, mode) or ""
    return out


def chip(brand: dict, section: str) -> dict:
    """The section chip every editor video carries, in the paper's section colour."""
    c = brand["sections"].get(section) or brand["sections"]["Technology"]
    return {"label": section, "dark": c["dark"], "light": c["light"]}
