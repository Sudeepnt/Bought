"""Let AI pick the issue: which ~50 of the ~100 candidate stories go in, and which of those get a video.

Same hand-over as the paper file, so no API key is needed:
  desk: "Download candidates"   a zip with candidates.json (about 100 stories) and FOR-CLAUDE.txt
  chat: Claude answers with     {"date": "...", "final": [ids], "video": [ids]}
  desk: "Apply AI picks"        the file is checked, the list is finalized, the video toggles are set
The checks live here, in plain code: the model's answer is never trusted.
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import datetime

from .. import desk as dk
from . import paper as ep

CANDIDATES = 100


def _limits(desk, cfg) -> dict:
    from ..admin_pages import SIZES
    return {"target": int(dk.get_settings(desk).get("target_stories") or 50), "sections": dict(SIZES), "videos": cfg.funnel_video_count}


def candidates(news, desk, date: str, n: int = CANDIDATES) -> list:
    """The rules' picks first, then the best of what is left over, up to n."""
    board = dk.board(news, desk, date)
    out = []
    for s in board["chosen"] + board["left"]:
        out.append({"id": s["id"], "title": s["title"], "summary": (s["summary"] or "")[:320], "source": s["source"], "section": s["section"],
                    "score": round(s["score"] or 0, 2), "confidence": s["confidence"], "has_picture": s["picture"], "rules_pick": s in board["chosen"]})
        if len(out) >= n:
            break
    return out


INSTRUCTIONS = """You are the picker for Bought, a daily AI and tech newspaper for a global audience.

candidates.json holds about 100 stories (id, title, summary, source, section, score, confidence, rules_pick).
Choose the issue:

1. "final": the stories that go in. At most {target} in all, and in each section at most: {sections}.
   Prefer the most important and broadly interesting, a good spread of sources, no two stories about the same event
   (keep the better-sourced one). Prefer "confirmed" and "reported" stories; use "developing" ones sparingly.
   Drop promotions, thin or purely local items, and anything a smart non-expert would not care about.
2. "video": which of the final stories get a video. At most {videos}, all from "final". Pick the ones that can be
   explained well in 60-90 seconds with drawings: a clear what-happened, who, why it matters. Spread them across sections.

Use ids exactly as given. Do not invent or change ids. Return ONLY this JSON, no commentary:

{{"date": "{date}", "final": ["<id>", ...], "video": ["<id>", ...]}}
"""


def bundle(news, desk, cfg, date: str) -> tuple:
    """(file name, zip bytes). Refuses when there is nothing to pick from or the issue is no longer in review."""
    if dk.stage(desk, date) != "review":
        raise ValueError("this issue is already finalized; use Back to review first")
    cands = candidates(news, desk, date)
    if not cands:
        raise ValueError("no stories to pick from. Fetch the news first")
    lim = _limits(desk, cfg)
    text = INSTRUCTIONS.format(target=lim["target"], videos=lim["videos"], date=date,
                               sections=", ".join(f"{k} {v}" for k, v in lim["sections"].items()))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("FOR-CLAUDE.txt", text)
        z.writestr("candidates.json", json.dumps({"date": date, "limits": lim, "stories": cands}, ensure_ascii=False, indent=1))
    return f"bought-candidates-{date}.zip", buf.getvalue()


def parse(text: str) -> dict:
    """The JSON object in the answer, even when it came wrapped in a code fence or a sentence."""
    text = (text or "").strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON found. Paste Claude's whole answer")
    try:
        data = json.loads(m.group(0))
    except ValueError as e:
        raise ValueError(f"that is not valid JSON ({e})")
    if not isinstance(data, dict) or not isinstance(data.get("final"), list) or not isinstance(data.get("video", []), list):
        raise ValueError('expected {"date": ..., "final": [ids], "video": [ids]}')
    return data


def check(news, desk, cfg, date: str, data: dict) -> tuple:
    """(final ids, video ids) or ValueError listing every problem."""
    final, video = data["final"], data.get("video", [])
    known = {c["id"]: c for c in candidates(news, desk, date)}
    lim = _limits(desk, cfg)
    bad = []
    if data.get("date") not in (None, date):
        bad.append(f"the file is for {data.get('date')}, this issue is {date}")
    if not all(isinstance(i, str) for i in final + video):
        bad.append("ids must be text")
        raise ValueError("; ".join(bad))
    if len(set(final)) != len(final):
        bad.append("a story appears twice in final")
    if not final:
        bad.append("final is empty")
    if len(final) > lim["target"]:
        bad.append(f"{len(final)} stories chosen, at most {lim['target']}")
    unknown = [i for i in final + video if i not in known]
    if unknown:
        bad.append(f"ids that are not candidates: {', '.join(unknown[:5])}")
    per = {}
    for i in final:
        if i in known:
            per[known[i]["section"]] = per.get(known[i]["section"], 0) + 1
    for sec, n in per.items():
        if n > lim["sections"].get(sec, 0):
            bad.append(f"{sec}: {n} stories, at most {lim['sections'].get(sec, 0)}")
    if len(set(video)) != len(video):
        bad.append("a story appears twice in video")
    if len(video) > lim["videos"]:
        bad.append(f"{len(video)} videos, at most {lim['videos']}")
    if [i for i in video if i not in final]:
        bad.append("every video story must also be in final")
    if bad:
        raise ValueError("; ".join(bad))
    return final, video


def apply(news, desk, cfg, date: str, text: str, now: datetime) -> tuple:
    """Check, then make the list: the AI's stories today, the rules' other picks held for tomorrow, finalize, video toggles.
    Returns (final ids, video ids). Nothing changes when a check fails."""
    if dk.stage(desk, date) != "review":
        raise ValueError("this issue is already finalized; use Back to review first")
    final, video = check(news, desk, cfg, date, parse(text))
    chosen_now = [s["id"] for s in dk.board(news, desk, date)["chosen"]]
    for i in final:
        dk.decide(news, desk, i, "today", date, now)
    for i in chosen_now:
        if i not in final:
            dk.decide(news, desk, i, "tomorrow", date, now)
    ids = dk.finalize(news, desk, date, now)
    ep.connect(desk)
    desk.execute("DELETE FROM video_picks WHERE date=?", (date,))
    for i in video:
        ep.set_pick(desk, date, i, True, cfg.funnel_video_count)
    return ids, video
