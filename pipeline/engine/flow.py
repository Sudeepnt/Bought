"""Files, settings and what the daily preparation calls.

  data/engine/model.json         what was learned, refreshed once a day
  data/engine/issues/DATE.json   per issue: the features its stories had before anyone read them, what the engine picked and why
  out/issues/DATE/spares.json    the prepared spares (only when the engine is on). Private, like everything beside it.
"""
from __future__ import annotations

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .. import desk as dk, imagelib
from ..output import write_feed
from . import learn, pick, tuning as T
from .features import category, describe

log = logging.getLogger(__name__)
PLACEHOLDER = re.compile(r"/logos?/|favicon|placeholder|/badges/|technode-news-feed", re.I)      # as in source_images.cache_page


def folder():
    return dk.data_dir() / "engine"


def mode(desk) -> str:
    return dk.get_settings(desk)["engine_mode"]


def on(desk) -> bool:
    return mode(desk) == "on"


def minimum(desk) -> int:
    return int(dk.get_settings(desk)["engine_min_per_category"])


def _read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def load_model():
    return _read(folder() / "model.json")


def record_path(date: str):
    return folder() / "issues" / f"{date}.json"


def record(date: str):
    return _read(record_path(date))


def latest_records(before: str = "9999") -> list:
    return sorted((p.stem for p in (folder() / "issues").glob("????-??-??.json") if p.stem < before), reverse=True)


# ---------- features ----------

def _outlets(news, ids, until: str = "9999") -> dict:
    """How many different sites had each story by then."""
    out, ids = {}, list(ids)
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        for r in news.execute(f"SELECT article_id, COUNT(DISTINCT CASE WHEN domain='' THEN source ELSE domain END) n FROM sightings"
                              f" WHERE seen_at<=? AND article_id IN ({','.join('?' * len(part))}) GROUP BY article_id", (until, *part)):
            out[r["article_id"]] = r["n"]
    return out


def candidates(news, rows: list, now: datetime, brief) -> list:
    """The preparation's eligible stories, as pick.py wants them."""
    from ..signals import velocity_by_article
    outlets, velocity = _outlets(news, [r["id"] for r in rows]), velocity_by_article(news)
    out = []
    for r in rows:
        age = (now - datetime.fromisoformat(str(r["published_at"]).replace("Z", "+00:00"))).total_seconds() / 3600
        cat = category(r["section"])
        out.append({"id": r["id"], "title": r["title"], "category": cat, "source": r["source"], "base": float(r["score"] or 0),
                    "x": describe(r["title"], cat, r["source"], brief=brief, freshness=1 - age / 48, outlets=outlets.get(r["id"], 1), velocity=velocity.get(r["id"], 0) or 0)})
    return out


def _past_features(news, fact: dict, saved: dict, brief) -> dict:
    """As they were before the issue came out: saved then, else worked out again from what was stored by that day."""
    known = (saved.get(fact["issue"]) or {}).get(fact["story"])
    if known:
        return known
    row = news.execute("SELECT title, category, source FROM articles WHERE id=?", (fact["story"],)).fetchone()
    title, source = (row["title"], row["source"]) if row else (fact.get("title"), fact.get("source"))
    n = _outlets(news, [fact["story"]], fact["issue"] + "T00:00:00Z").get(fact["story"], 1)
    return describe(title, fact.get("category") or (row["category"] if row else ""), source, brief=brief, outlets=n)


def _post_rows(news, desk, today, saved: dict, brief) -> list:
    """What our own social posts add (outside.post_rows). Trouble there never stops the learning."""
    from .outside import post_rows

    def features(issue, uid):
        if issue not in saved:
            saved[issue] = (record(issue) or {}).get("features") or {}
        if uid in saved[issue]:
            return saved[issue][uid]
        row = news.execute("SELECT title, category, source FROM articles WHERE id=?", (uid,)).fetchone()
        return describe(row["title"], category(row["category"]), row["source"], brief=brief) if row else None
    try:
        return post_rows(desk, today, features)
    except Exception:
        log.exception("engine: the social posts' numbers could not be read")
        return []


def refresh(news, now: datetime, facts=None, brief=None, force=False, desk=None) -> dict:
    """Learn again, once a day. With no reader facts yet the model says so and changes nothing. With the desk it also
    learns from our own posts' numbers."""
    today = now.astimezone(timezone.utc).date()
    old = load_model()
    if old and old.get("day") == today.isoformat() and not force and facts is None:
        return old
    if facts is None:
        try:
            from ..interest_data import story_facts
        except ImportError:                                   # reader tracking is not installed: nothing to learn from
            facts = []
        else:
            facts = story_facts(days=T.DAYS, now=now)
    if brief is None:
        from ..funnel.brief import load_brief
        brief = load_brief()
    saved = {d: (record(d) or {}).get("features") or {} for d in {f["issue"] for f in facts}}
    rows = []
    for r in learn.rewards(facts):
        w = learn.weight(r, today)
        rows.append({"issue": r["issue"], "x": _past_features(news, r["fact"], saved, brief), "y": r["y"], "w": w})
    counted, stories = learn.exposed(facts), len(rows)
    posts = _post_rows(news, desk, today, saved, brief) if desk is not None else []
    rows += posts
    model = {"day": today.isoformat(), "at": dk.stamp(now), "stories": stories, "posts": len({r["post"] for r in posts}), "issues": len({f["issue"] for f in counted}),
             "views": sum(f.get("seen") or 0 for f in facts if f.get("tracked")), "not_counted": len(facts) - len(counted), **learn.fit(rows)}
    write_feed(model, folder() / "model.json")
    return model


# ---------- picking ----------

def plan_for(news, desk, rows, date, now) -> dict:
    from ..funnel.brief import load_brief
    brief = load_brief()
    model = refresh(news, now, brief=brief, desk=desk)
    before = next((record(d) for d in latest_records(before=date)), None) or {}
    ranked = pick.score(candidates(news, rows, now, brief), model)
    return {"model": model, "ranked": ranked, "bucket": pick.bucket(ranked), "sizes": pick.sizes(before.get("sizes"), model, minimum(desk))}


def _line(s: dict, kept: bool = True) -> dict:
    return {"id": s["id"], "title": s["title"], "category": s["category"], "source": s["source"], "score": round(s["score"], 3), "today": round(s["base"], 3),
            "interest": round(s["interest"], 4), "unknown": round(s["unknown"], 3), "why": pick.reason(s, kept), **({"picture": s["picture"]} if "picture" in s else {})}


def _save_record(date, now, how, plan, main, spares, ids, **extra) -> None:
    by = {s["id"]: s for s in plan["ranked"]}
    write_feed({"issue": date, "at": dk.stamp(now), "mode": how, "trust": plan["model"].get("trust", 0.0), "sizes": plan["sizes"], "usable": len(plan["ranked"]),
                "bucket": len(plan["bucket"]), "picked": [_line(s) for s in main], "spares": [_line(s) for s in spares], "paper": list(ids),
                "left_out": [_line(by[i], kept=False) for i in ids if i in by and i not in {s["id"] for s in main}],
                "features": {i: by[i]["x"] for i in ids if i in by}, **extra}, record_path(date))


def usable_picture(urls, agent: str, fetch=None) -> bool:
    """Whether one of the story's own pictures can be downloaded and is large enough for the paper."""
    from ..source_images import inspect
    for url in [u for u in map(imagelib.hotlink, urls) if u and not PLACEHOLDER.search(u)][:2]:
        try:
            inspect((fetch or imagelib.download)(url, agent))
            return True
        except Exception as exc:                              # one publisher's broken picture is not a failure of the intake
            log.info("picture not usable %s: %s", url, str(exc)[:120])
    return False


def check_pictures(news, stories: list, articles: dict, sources, cfg, fetch=None) -> None:
    """Before any paraphrasing or video work. A story without a picture may still run as text (owner rule, 29 December)."""
    refused = {s.name for s in sources if getattr(s, "image_rights", "") == "link_only"}
    urls = {}
    for s in stories:
        row = news.execute("SELECT image_url FROM articles WHERE id=?", (s["id"],)).fetchone()
        own = [row["image_url"]] if row and row["image_url"] else []
        urls[s["id"]] = [] if s["source"] in refused else own + [im["url"] for im in (articles.get(s["id"]) or {}).get("images", [])]
    with ThreadPoolExecutor(max_workers=8) as pool:
        found = pool.map(lambda s: usable_picture(urls[s["id"]], cfg.user_agent, fetch), stories)
        for s, ok in zip(stories, list(found)):
            s["picture"] = ok


def select(news, desk, cfg, sources, plan, date, now, screen) -> tuple:
    """The engine picks: (ids for the paper in order, spares, everything that passed). screen(ids) runs the usual source checks
    on those first and returns every story that passed, {id: result}; screen(ids, only=True) stays within them. The caller
    refuses fewer than 50, exactly as before."""
    passed = screen([s["id"] for s in plan["bucket"]])
    has, tried, more = lambda c: sum(s["category"] == c and s["id"] in passed for s in plan["ranked"]), {s["id"] for s in plan["bucket"]}, []
    for c, least in pick.floors(minimum(desk)).items():
        if has(c) < least:
            more += [s["id"] for s in plan["ranked"] if s["category"] == c and s["id"] not in tried and s["id"] not in passed][:T.MORE_PER_CATEGORY]
    if more:                                                  # a category is short: look further down its own list before giving its places away
        passed = {**passed, **screen([*passed, *more], only=True)}
    main, spares = pick.choose([s for s in plan["ranked"] if s["id"] in passed], plan["sizes"], minimum(desk))
    check_pictures(news, main + spares, {i: r.get("article") for i, r in passed.items()}, sources, cfg)
    main, spares = pick.prefer_pictures(main, spares)
    main = pick.arrange(main)
    ids = [s["id"] for s in main]
    _save_record(date, now, "on", plan, main, spares, ids, passed=len(passed))
    return ids, [_line(s) for s in spares], passed


def shadow(news, desk, rows, ids, base, date, now) -> None:
    """Write down what the engine would have picked from the same stories. Reads only; never raises; changes nothing else.
    Pages the normal run did not open are not opened here either: those picks are counted as unchecked."""
    try:
        plan = plan_for(news, desk, rows, date, now)
        checks = {s["id"]: _read(base / "source-screen" / f"{s['id']}.json") for s in plan["ranked"]}
        report = _read(base / "candidate-check.json") or {}
        failed = set(report.get("excluded") or {}) | {i for i, c in checks.items() if c and c.get("reason")}
        main, spares = pick.choose([s for s in plan["ranked"] if s["id"] not in failed], plan["sizes"], minimum(desk))
        _save_record(date, now, "shadow", plan, pick.arrange(main), spares, ids, unchecked=sum(checks[s["id"]] is None for s in main))
    except Exception:                                         # watching must never stop the paper
        log.exception("engine: shadow record for %s failed", date)


# ---------- spares ----------

def spares_path(base):
    return base / "spares.json"


def load_spares(base, date) -> list:
    saved = _read(spares_path(base)) or {}
    return saved.get("spares", []) if saved.get("issue") == date else []


def save_spares(base, date, now, spares: list, **extra) -> None:
    write_feed({"issue": date, "private": True, "at": dk.stamp(now), "spares": spares, **extra}, spares_path(base))


def match_spares(bad: dict, categories: dict, spares: list, good) -> dict:
    """{bad id: spare id}: the best spare of the same category that still passes the checks. For a picture problem it must
    have a working picture. Order of `bad` is the paper's order, so the front page is served first."""
    taken, out = set(), {}
    for uid, why in bad.items():
        for s in spares:
            if s["id"] in taken or s["id"] not in good or s["category"] != categories.get(uid):
                continue
            if why in SOFT and not s.get("picture"):
                continue
            taken.add(s["id"])
            out[uid] = s["id"]
            break
    return out


# reported by the editor in editorial-source-review.json. The story itself is sound, so without a matching spare it stays, as text.
SOFT = ("image_unavailable_ids", "footage_unavailable_ids")


def films_with(base, uid: str) -> list:
    """Which finished films (1 to 3) show this story, from the editor's plan. They must be rendered again after a swap."""
    out = []
    for n, episode in enumerate((_read(base / "editorial-plan.json") or {}).get("episodes") or [], 1):
        timeline = episode.get("timeline")
        chunks = ((_read(base / timeline) or {}) if timeline else {}).get("chunks") or []
        if any(uid in (c.get("id"), c.get("slug")) for c in chunks) or any(r.get("id") == uid for r in episode.get("selection_review") or []):
            out.append(n)
    return out


def order_sources(sources: list) -> list:
    """The collector checks what readers like first. The same sources, only in another order."""
    from .outside import guidance
    lift = {s["source"]: s["effect"] for s in guidance(load_model())["sources"]}
    return sorted(sources, key=lambda s: -lift.get(s.name, 0.0))


