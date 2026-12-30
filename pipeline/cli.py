from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import db, r2
from .config import ConfigError, load_config, load_sources
from .ingest import parse_iso
from .runner import ROOT, fixture_now, paths, run_cycle


def _add_common(p):
    p.add_argument("--dry-run", action="store_true",
                   help="use saved fixtures (tests/fixtures), a fixed clock, and separate dry_run files")
    p.add_argument("--config", help="path to config.yaml")
    p.add_argument("--sources", help="path to sources.yaml")


def cmd_run(args) -> int:
    cfg, sources = load_config(args.config), load_sources(args.sources)
    result = run_cycle(cfg, sources, dry_run=args.dry_run)
    failed = [n for n, s in result["ingest"].items() if s["error"]]
    sel = result["selection"]
    print(f"ingested {sum(s['new'] for s in result['ingest'].values())} new | "
          f"duplicates rejected {result['duplicates_rejected']} | candidates {sel['candidates']} | "
          f"filtered {sel['filtered']} | prime {sel['prime']} cards {sel['cards']} glance {sel['glance']}")
    for slot, want in cfg.slots.items():
        if sel[slot] < want:
            print(f"WARNING: slot '{slot}' has {sel[slot]} of {want} (not enough eligible stories)")
    if failed:
        print(f"WARNING: {len(failed)} source(s) failed: {', '.join(failed)}")
    if result["media"]:
        print("audio: " + ", ".join(f"{k} {v}" for k, v in result["media"].items()))
    if result.get("translations"):
        print("translations: " + ", ".join(f"{k} {v}" for k, v in result["translations"].items()))
    if result.get("podcast"):
        print("podcast: " + ", ".join(f"{k} {v}" for k, v in result["podcast"].items()))
    print(f"feed: {result['feed']}")
    return 0 if len(failed) < len(sources) else 1  # exit 1 only if every source failed


def cmd_show(args) -> int:
    cfg = load_config(args.config)
    db_path, _ = paths(args.dry_run)
    if not db_path.exists():
        print(f"no database at {db_path}; run `python -m pipeline run` first", file=sys.stderr)
        return 1
    now = fixture_now() if args.dry_run else datetime.now(timezone.utc)
    conn = db.connect(db_path)
    for slot in db.SLOTS:
        rows = conn.execute(
            "SELECT s.rank, a.score, a.category, a.source, a.published_at, a.title FROM selections s"
            " JOIN articles a ON a.id=s.article_id WHERE s.slot=? ORDER BY s.rank", (slot,)).fetchall()
        print(f"\n== {slot.upper()} ({len(rows)}/{cfg.slots[slot]}) ==")
        for r in rows:
            age = (now - parse_iso(r["published_at"])).total_seconds() / 3600
            print(f"{r['rank']:>2}. [{r['score']:5.2f}] {r['category'][:20]:<20} {r['source'][:22]:<22}"
                  f" {age:4.0f}h  {r['title'][:70]}")
    counts = conn.execute("SELECT status, COUNT(*) n FROM articles GROUP BY status ORDER BY status").fetchall()
    print("\nstatus counts: " + ", ".join(f"{r['status']}={r['n']}" for r in counts))
    return 0


def cmd_badges(args) -> int:
    """Recompute the badges on the current feed.json from the latest engagement counts (cheap: no ingest, no media)."""
    import json
    from .badges import assign_badges
    cfg = load_config(args.config)
    feed_path = paths(args.dry_run)[1]
    feed = json.loads(feed_path.read_text())
    counts = assign_badges(cfg, feed)
    feed_path.write_text(json.dumps(feed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("badges: " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none"))
    return 0


def cmd_translate(args) -> int:
    """Translate the current feed.json's stories into translate_languages (no new ingest)."""
    import json
    from .translate import attach_translations, build_translations
    cfg = load_config(args.config)
    if not cfg.translate_languages:
        raise ConfigError("set translate_languages and translate_command first")
    feed_path = paths(args.dry_run)[1]
    feed = json.loads(feed_path.read_text())
    cache = ROOT / "data" / ("translations_dry_run.json" if args.dry_run else "translations.json")
    res = build_translations(cfg, feed, feed_path.parent / "media", cache)
    available = attach_translations(cfg, feed, feed_path.parent, cache)
    feed_path.write_text(json.dumps(feed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("translations: " + ", ".join(f"{k} {v}" for k, v in res.items()) + f" | available: {', '.join(available) or 'none'}")
    return 0 if not res["failed"] and not res["deferred"] else 1


def cmd_podcast(args) -> int:
    """Build (or finish building) the podcast episode for the current feed.json, without a new ingest."""
    import json
    from .podcast import attach_podcast, build_podcast
    cfg = load_config(args.config)
    if not cfg.tts_command:
        raise ConfigError("podcast needs tts_command")
    feed_path = paths(args.dry_run)[1]
    feed = json.loads(feed_path.read_text())
    cache = ROOT / "data" / ("podcast_dry_run" if args.dry_run else "podcast")
    res = build_podcast(cfg, feed, feed_path.parent / "media", cache)
    attached = attach_podcast(cfg, feed, feed_path.parent / "media")
    if attached:
        feed_path.write_text(json.dumps(feed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("podcast: " + ", ".join(f"{k} {v}" for k, v in res.items()) + (" -> attached to feed" if attached else ""))
    return 0 if res["complete"] else 1


def cmd_serve(args) -> int:
    """The site, the admin page at /admin, subscribing and the publish clock, in one process."""
    from .server import serve
    from .server import DESK_PORT
    return serve(args.host, args.port, config=args.config, sources=args.sources, desk_host=args.desk_host, desk_port=args.desk_port or DESK_PORT)


def cmd_funnel(args) -> int:
    """Source -> video. See pipeline/funnel/README.md."""
    import dataclasses
    import json
    from .funnel.contracts import assessment_schema
    if args.step == "schema":
        print(json.dumps(assessment_schema(), indent=2))
        return 0
    from .funnel import issue as fi
    from . import desk as dk, sourcelist
    desk_conn = dk.connect() if not args.sources else None
    cfg = load_config(args.config)
    sources = load_sources(args.sources) if args.sources else sourcelist.effective(desk_conn)   # the file plus the desk's edits
    now = datetime.now(timezone.utc).replace(microsecond=0)
    today = fi.issue_date(now)
    date = args.issue or today
    past = date < today
    if past:                                   # read the sources as they stood at the end of that day, in a database of its own
        now = datetime.strptime(date + " 23:59:59", "%Y-%m-%d %H:%M:%S").replace(tzinfo=fi.ZoneInfo("Asia/Kolkata")).astimezone(timezone.utc)
    conn = db.connect(dk.data_dir() / (f"news-{date}.db" if past else "news.db"))
    conn.executescript(fi.SCHEMA)
    settings = dk.get_settings(desk_conn) if desk_conn is not None else {}
    if args.step == "fast":                        # the light loop: lane: fast sources only, collect and nothing else
        res = fi.fast(conn, cfg, sources, now, settings=settings, desk=desk_conn)
        for name, st in res["ingest"].items():
            if st["new"] or st["error"] or st.get("signals"):
                print(f"  {name:<28} seen {st['seen']:>3} new {st['new']:>3} signals {st.get('signals', 0):>3}" + (f"  ERROR {st['error']}" if st["error"] else ""))
        print(f"fast: duplicates {res['duplicates_rejected']} | {res['social']} | {res['trends']} | expired {res['signals_expired']}")
        if desk_conn is not None:
            from . import tips
            from .ingest import LiveFetcher
            fetcher = LiveFetcher(cfg)
            try:
                n = tips.resolve(desk_conn, fetcher)                 # titles for new reader tips
            finally:
                fetcher.close()
            if n:
                print(f"tips titled {n}")
            dk.record_run(desk_conn, res["ingest"], now, kind="fast")
        return 0
    if args.step in ("intake", "run"):
        res = fi.intake(conn, cfg, sources, now, past=past, settings=settings, desk=desk_conn)
        for name, st in res["ingest"].items():
            print(f"  {name:<28} seen {st['seen']:>3} new {st['new']:>3}" + (f"  ERROR {st['error']}" if st["error"] else ""))
        print(f"duplicates rejected {res['duplicates_rejected']} | {res['selection']} | descriptions fetched {res['described']}")
        dk.record_run(dk.connect(), res["ingest"], now)
        print(f"social {res.get('social')} | trends {res.get('trends')}")
    if args.step in ("build", "run"):
        issue = fi.cut_issue(conn, cfg, date, now, sources, recut=args.recut)
        print(f"issue {date}: " + ", ".join(f"{k} {v}" for k, v in fi.build_issue(conn, cfg, date, issue, limit=args.limit).items()))
        print(f"feed: {fi.issue_dir(date) / 'feed.json'}")
    if args.step == "prepare":                     # Publish was clicked in admin: make this list's videos and audio; the admin server puts it live at the set time
        from .funnel import publish as fp
        from .ingest import LiveFetcher
        desk = dk.connect()
        ids = dk.final_list(desk, date)
        if not ids:
            raise ConfigError(f"no finalized list for {date}")
        fetcher = LiveFetcher(cfg)
        try:
            print("descriptions fetched", fi.describe_selected(conn, fetcher, ids=ids), flush=True)
        finally:
            fetcher.close()
        issue = fi.cut_list(conn, cfg, date, ids, now, sources)
        from .editorial import paper as ep               # the editor's paper file (if imported) and the owner's Video toggles
        issue = ep.apply_to_issue(desk, date, issue, cfg, news=conn)
        fi.write_feed(issue, fi.issue_dir(date) / "issue.json")
        print(f"editor: {sum(1 for i in issue['prime'] + issue['cards'] if i.get('editor'))} stories with the editor's text, "
              f"layout {'theirs' if issue.get('editor_layout') else 'by the rules'}, videos chosen {len(issue['videos'])}", flush=True)
        clock = dk.publish_label(dk.get_settings(desk))
        quiet = lambda: dk.wait_quiet(desk, date)  # readers first: renders wait out the reader hours unless the issue is due soon
        for _ in range(3):                         # a time budget can defer stories: go again, finished stages are skipped
            res = fi.build_issue(conn, cfg, date, issue, limit=args.limit, clock=clock, wait_quiet=quiet)
            print(f"issue {date}: " + ", ".join(f"{k} {v}" for k, v in res.items()), flush=True)
            if not res["deferred"]:
                break
        dk.set_issue(desk, date, stats=json.dumps(res))
        if not res["passed"] and not args.limit and issue["videos"]:
            print("no video passed the gate", flush=True)
            return 1
        if os.environ.get("BOUGHT_FILM3D") == "1" and issue["videos"]:   # the 3D films replace the flat videos where they finish; any failure keeps the flat video
            home = Path(os.environ.get("BOUGHT_HOME", ROOT / "models"))
            py = home / "tts/venv/bin/python"
            if py.exists():
                env = {"HF_HOME": str(home / "hf"), "BOUGHT_FW_PYTHON": str(home / "fw/bin/python"), "FILM3D_OUT": str(ROOT / "film3d-out"), "PYTHONPATH": str(ROOT)}
                inner = ["/usr/bin/env", *[f"{k}={v}" for k, v in env.items()], str(py), "-m", "pipeline.film3d.daily", "--issue", date, "--aspects", "16", "--budget", os.environ.get("BOUGHT_FILM3D_HOURS", "5")]
                quiet()                            # same rule as the flat videos: readers first (this job already runs at the lowest CPU and disk priority)
                print("3D films:", subprocess.run(inner, cwd=ROOT).returncode, flush=True)
        if cfg.tts_command and not args.no_audio:
            print("podcast: " + ", ".join(f"{k} {v}" for k, v in fp.build_audio(cfg, date).items()), flush=True)
        return 0
    if args.step == "context":                     # Finalize clicked: the article text, pictures and names the editor's briefing needs
        from . import imagelib
        from .editorial import store as es
        from .explainer import library
        from .ingest import LiveFetcher
        desk = dk.connect()
        ids = dk.final_list(desk, date)
        if not ids:
            raise ConfigError(f"no finalized list for {date}")
        portraits = {p["name"].lower(): p["slug"] for p in library.catalogue()["portraits"]}
        fetcher = LiveFetcher(cfg)
        try:
            print("descriptions fetched", fi.describe_selected(conn, fetcher, ids=ids), flush=True)
            res = es.ensure_context(conn, fetcher, ids, sources, date, download=lambda u: imagelib.download(u, cfg.user_agent), portraits=portraits)
        finally:
            fetcher.close()
        print("context: " + ", ".join(f"{k} {v}" for k, v in res.items()), flush=True)
        return 0
    if args.step == "languages":                   # no publish here: the admin server adds them to the issue
        from .funnel import publish as fp
        langs = cfg if not args.langs else dataclasses.replace(cfg, translate_languages=tuple(args.langs.split(",")))
        print("translations: " + ", ".join(f"{k} {v}" for k, v in fp.build_languages(langs, date).items()), flush=True)
        return 0
    if args.step in ("publish", "podcast", "translate", "run"):
        from .funnel import publish as fp
        put = lambda: print("published: " + ", ".join(f"{k} {v}" for k, v in fp.publish(cfg, date, conn, len(sources), media=r2.store()).items()))
        if args.step in ("publish", "run"):            # readers get the issue first; audio and languages join it when ready
            put()
        if args.step in ("podcast", "run") and cfg.tts_command:
            print("podcast: " + ", ".join(f"{k} {v}" for k, v in fp.build_audio(cfg, date).items()))
            put()
        if args.step in ("translate", "run") and cfg.translate_languages:
            langs = cfg if not args.langs else dataclasses.replace(cfg, translate_languages=tuple(args.langs.split(",")))
            print("translations: " + ", ".join(f"{k} {v}" for k, v in fp.build_languages(langs, date).items()))
            put()
    for label, n in fi.status(conn, date):
        print(f"{label:<44}{n:>5}")
    return 0


def cmd_stream(args) -> int:
    from .stream import bluesky
    return bluesky.main(args)


def cmd_explainer(args) -> int:
    """The explainer engine: the library, portraits and samples. See pipeline/explainer/README.md."""
    import json
    from .explainer import library
    if args.action == "catalogue":
        cat = library.catalogue()
        from .explainer import images
        kit = cat["kit"]["options"]
        print(f"objects {len(cat['objects'])} | templates {len(cat['templates'])} | themes {len(cat['themes'])} | portraits {len(cat['portraits'])} | library images {len(images.all_images())}")
        print("theme kit: " + ", ".join(f"{k} {len(v)}" for k, v in kit.items() if k != "layout") + f", layout {len(kit['layout']['9x16'])}+{len(kit['layout']['16x9'])}")
        return 0
    if args.action == "portrait":
        from .explainer import portraits
        if args.what != "add" or not args.image:
            raise ConfigError("usage: explainer portrait add IMAGE --name NAME --source URL --author AUTHOR --license LICENCE")
        meta = portraits.add(args.image, args.name, args.source or "", args.author or "", args.license or "", args.license_url or "",
                             aliases=[a for a in (args.alias or []) if a])
        print(f"portrait {meta['slug']}: {meta['attribution']}")
        return 0
    if args.action == "image":
        from .explainer import images
        if args.what != "add" or not args.image:
            raise ConfigError("usage: explainer image add FILE --about SENTENCE --license LICENCE --source URL --credit CREDIT [--tags a,b] [--id ID]")
        try:
            meta = images.add(args.image, args.about or "", args.license or "", args.source or "", args.credit or "", tags=(args.tags or "").split(","), image_id=args.image_id or "")
        except ValueError as e:
            raise ConfigError(str(e)) from None
        print(f"library image {meta['id']}: {meta['about']} ({meta['license']})")
        return 0
    if args.action == "sample":
        from .explainer import sample
        print(json.dumps(sample.run(load_config(args.config), args.theme, args.out, real_voice=not args.silent)), flush=True)
        return 0
    raise ConfigError(f"unknown action {args.action}")


def cmd_social(args) -> int:
    import json as _json
    from . import desk as dk
    from .social import learn, platforms as spf, run as srun, store as sst
    desk = dk.connect()
    sst.migrate(desk)
    now = datetime.now(timezone.utc)
    if args.step == "status":
        from .social import oauth as soauth, status as sstat
        nets = spf.all_platforms(desk=desk, now=now)
        connections = sstat.rows(desk, now, dk.get_settings(desk)["site_url"], nets)
        latest = desk.execute("SELECT date FROM issues WHERE state='live' ORDER BY live_at DESC LIMIT 1").fetchone()
        settings = sst.settings(desk)
        print(_json.dumps({"auto_post": settings["auto_post"], "networks": {r["platform"]: r["state"] for r in connections},
                           "daily": sstat.delivery_summary(sst.posts(desk), connections, settings, latest["date"] if latest else None),
                           "posts": {r["status"]: r["n"] for r in desk.execute("SELECT status, COUNT(*) n FROM social_posts GROUP BY status")}}))
    elif args.step == "check":
        net = spf.all_platforms(desk=desk, now=now).get(args.platform or "")
        if not net:
            raise ConfigError("check needs --platform: " + ", ".join(sst.PLATFORMS))
        try:
            print(f"{net.name}: {spf.check_account(net)}")
        except (spf.PostError, KeyError, ValueError) as e:
            print(f"{net.name}: {e}")
            return 1
    elif args.step == "plan":
        date = args.issue or datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d")
        issue = _json.loads((dk.public_dir() / "issues" / date / "issue.json").read_text())
        row = desk.execute("SELECT live_at FROM issues WHERE date=?", (date,)).fetchone()
        live = now if args.now or not (row and row["live_at"]) else sst.parse(row["live_at"])
        print("planned", srun.plan_issue(desk, issue, dk.get_settings(desk)["site_url"] or "http://localhost:8000", live, now))
    elif args.step == "post":
        print(_json.dumps(srun.post_due(desk, now)))
    elif args.step == "metrics":
        print("snapshots", srun.refresh_metrics(desk, now))
    else:
        print(learn.words(learn.write(desk, now)))
    return 0


def cmd_remove_story_videos(args) -> int:
    """Once: delete the old per-story videos from R2, this server and the published pages (story_videos.py)."""
    import json as _json
    from . import desk as dk, r2, story_videos
    try:
        res = story_videos.run(dk.connect(), db.connect(dk.data_dir() / "news.db"), dk.out_dir(), dk.public_dir(), r2.store(), dk.stamp(datetime.now(timezone.utc)))
    except (r2.R2Error, RuntimeError, OSError, ValueError) as e:
        print(f"not finished, nothing on the pages changed: {e}", file=sys.stderr)
        return 1
    print(_json.dumps(res), flush=True)
    return 0


def cmd_supabase_backup(args) -> int:
    from . import supabase_backup as sb
    try:
        m = sb.refresh()
    except sb.BackupError as e:
        print(f"supabase backup failed: {e}", file=sys.stderr)
        return 1
    print(json.dumps({"saved": sb.folder().as_posix(), "made_at": m["made_at"], "auth_users": m["auth_users"], "rows": sum(m["rows"].values())}))
    return 0


def cmd_supabase_restore(args) -> int:
    from pathlib import Path
    from . import supabase_backup as sb
    try:
        res = sb.restore(Path(args.folder) if args.folder else sb.folder(), args.db_url)
    except (sb.BackupError, OSError, ValueError) as e:
        print(f"supabase restore failed: {e}", file=sys.stderr)
        return 1
    print(json.dumps(res, indent=1))
    if not res["applied"]:
        print(f"Next: run {res['sql']} in the Supabase SQL editor (or pass --db-url to do it here).")
    return 1 if res["auth"]["failed"] else 0


def cmd_mail_morning(args) -> int:
    """One pass of the morning send. A lock keeps two passes from overlapping, and the send log (email_log) keeps anyone from getting an issue twice."""
    import fcntl
    from . import desk as dk, mailer
    dk.data_dir().mkdir(parents=True, exist_ok=True)
    lock = open(dk.data_dir() / "mail-morning.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("another mail-morning run is going; skipping")
        return 0
    res = mailer.run_morning(dk.connect(), dk.public_dir(), pause=args.pause)
    print(json.dumps(res))
    return 0


def cmd_repair_links(args) -> int:
    """Mend "Read the original" links in issues that are already out: Techmeme list pages become the outlet's article,
    addresses cut at '?' get their whole form back from the news database (pipeline/funnel/links.py)."""
    import json
    from . import db, desk as dk
    from .funnel import links as fl
    cfg = load_config(args.config)
    issues = dk.public_dir() / "issues"
    dates = args.dates or sorted(p.parent.name for p in issues.glob("*/issue.json"))
    news = db.connect(dk.data_dir() / "news.db")
    mender = fl.SourceLinks(cfg, news)
    total = 0
    try:
        for date in dates:
            path = issues / date / "issue.json"
            if not path.exists():
                print(f"{date}: no published issue")
                continue
            changes = fl.repair_issue(path, mender, write=not args.check)
            total += len(changes)
            for c in changes:
                print(f"{date} story {c['story']}: {c['was']} -> {c['now']} ({c['outlet']})")
            if not changes:
                print(f"{date}: every link already goes to its article")
    finally:
        mender.close()
    print(f"{total} link(s) {'would change' if args.check else 'mended'}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline", description=__doc__)
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)
    _add_common(sub.add_parser("run", help="one full cycle"))
    _add_common(sub.add_parser("show", help="print the current selection"))
    _add_common(sub.add_parser("translate", help="translate the stories for the language picker"))
    _add_common(sub.add_parser("badges", help="refresh the story badges from the latest engagement counts"))
    _add_common(sub.add_parser("podcast", help="narrate every story into one episode (uses the existing feed.json)"))
    pf = sub.add_parser("funnel", help="source -> video: intake, freeze an issue, images, voice, render, gate")
    pf.add_argument("step", choices=["run", "intake", "fast", "build", "prepare", "context", "publish", "podcast", "translate", "languages", "status", "schema"])
    pf.add_argument("--issue", help="issue date YYYY-MM-DD (default: today in IST)")
    pf.add_argument("--limit", type=int, help="only build the first N videos")
    pf.add_argument("--recut", action="store_true", help="replace this date's frozen issue with the current selection")
    pf.add_argument("--langs", help="translate only these picker locales, comma separated, e.g. hi-IN,kn")
    pf.add_argument("--no-audio", action="store_true", help="prepare: skip the audio episode")
    _add_common(pf)
    pe = sub.add_parser("explainer", help="the explainer engine: catalogue, portrait add, sample")
    pe.add_argument("action", choices=["catalogue", "portrait", "image", "sample"])
    pe.add_argument("what", nargs="?", help="portrait or image: add")
    pe.add_argument("image", nargs="?", help="portrait add: the photo; image add: the picture")
    pe.add_argument("--about", help="image: one plain sentence saying what the picture shows (required)")
    pe.add_argument("--credit", help="image: who made it, shown on the frame")
    pe.add_argument("--tags", help="image: comma separated, e.g. datacenter,servers")
    pe.add_argument("--id", dest="image_id", help="image: the library id (default from --about)")
    pe.add_argument("--name", help="portrait: the person's name")
    pe.add_argument("--alias", action="append", help="portrait: another name they are known by")
    pe.add_argument("--source", help="portrait: the photo's page (e.g. its Wikimedia Commons file page)")
    pe.add_argument("--author", help="portrait: who took the photo")
    pe.add_argument("--license", help="portrait: e.g. CC BY-SA 4.0, CC0, public domain")
    pe.add_argument("--license-url", help="portrait: link to the licence")
    pe.add_argument("--theme", help="sample: theme id")
    pe.add_argument("--out", help="sample: folder for the sample video")
    pe.add_argument("--silent", action="store_true", help="sample: no voice (no Kokoro needed)")
    _add_common(pe)
    pso = sub.add_parser("social", help="posts to social networks: plan, post, numbers, learn, status")
    pso.add_argument("step", choices=["plan", "post", "metrics", "learn", "status", "check"])
    pso.add_argument("--platform", help="check: the network to test (reads who the account is; posts nothing)")
    pso.add_argument("--issue", help="issue date YYYY-MM-DD (default: today in IST)")
    pso.add_argument("--now", action="store_true", help="plan: schedule the posts from this moment instead of the issue's go-live time")
    _add_common(pso)
    pm = sub.add_parser("mail-morning", help="email the live issue to every reader whose morning has come (the VPS timer runs this every 10 minutes)")
    pm.add_argument("--pause", type=float, default=0.2, help="seconds between mails")
    sub.add_parser("remove-story-videos", help="once: delete the old per-story videos everywhere (story_videos.py)")
    pb = sub.add_parser("supabase-backup", help="save every Supabase table and sign-in account into pipeline/data/supabase (the nightly backup and Keep a copy carry it)")
    pr = sub.add_parser("supabase-restore", help="put saved sign-in accounts back into the Supabase in the environment, then load restore.sql")
    pr.add_argument("folder", nargs="?", help="a pipeline/data/supabase folder (default: this machine's)")
    pr.add_argument("--db-url", default="", help="the project's Postgres connection string: runs restore.sql with psql; without it, paste restore.sql in the SQL editor")
    pst = sub.add_parser("stream", help="an always-on listener: bluesky (Jetstream), see pipeline/stream/bluesky.py")
    pst.add_argument("name", choices=["bluesky"])
    pst.add_argument("--seconds", type=float, default=None, help="stop after this long (a soak test); default: run for ever")
    pst.add_argument("--count-likes", action="store_true", help="also count likes and reposts of the posts we keep (more traffic)")
    pst.add_argument("--config", help="path to config.yaml")
    prl = sub.add_parser("repair-links", help="mend Read-the-original links in published issues (Techmeme list pages, addresses cut at '?')")
    prl.add_argument("dates", nargs="*", help="issue dates (default: every published issue)")
    prl.add_argument("--check", action="store_true", help="only list what would change")
    prl.add_argument("--config", help="path to config.yaml")
    ps = sub.add_parser("serve", help="the site, /admin, subscribing and the publish clock")
    ps.add_argument("--host", default="127.0.0.1")
    ps.add_argument("--port", type=int, default=8000)
    ps.add_argument("--desk-host", default="127.0.0.1", help="the private desk (admin); keep it off public addresses")
    ps.add_argument("--desk-port", type=int, default=None)
    _add_common(ps)
    args = parser.parse_args(argv)
    r2.load_local_env()                            # a laptop keeps its keys in backend/.env; the VPS sets them through systemd
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        return {"run": cmd_run, "show": cmd_show, "podcast": cmd_podcast, "badges": cmd_badges, "translate": cmd_translate, "funnel": cmd_funnel, "explainer": cmd_explainer, "serve": cmd_serve,
                "stream": cmd_stream, "social": cmd_social, "mail-morning": cmd_mail_morning, "supabase-backup": cmd_supabase_backup, "remove-story-videos": cmd_remove_story_videos, "supabase-restore": cmd_supabase_restore, "repair-links": cmd_repair_links}[args.cmd](args)
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
