# Daily production on the VPS

Codex writes the text in its own app, as before. The server does everything else that ran on the Mac: narration, caption timing, the three
films, Listen, assembly, checks, compression and staging. There is no AI, API key or AI sign-in on the server (owner, 30 December 2026).
Code: `pipeline/production/`. Units: `deploy/bought-production.service` and `.timer`, on the branch below.

**Status, 31 December 2026: the code is online and switched off.** It is tested with stand-ins and has not made a film on the server yet. Its two
units and the changes to `setup.sh` and `release.sh` are on the branch `claude/vps-server-setup`, because merging a `deploy/` change stops automatic
deploys until someone installs it over SSH. The desktop automation still makes the whole real edition. That changes only after a full private run
has passed (see "Taking over"). While it is off, daily preparation picks and checks exactly as before.

## Who does what

| Time (UTC, December) | Who | Work |
| - | - | - |
| 07:10 | server, `bought-prepare.timer` | Collects, screens original pages, freezes 50 reports and a wider checked pool |
| next | **Codex** | Chooses the stories, writes 50 articles and three film scripts, hands them in |
| meanwhile | server, `bought-production.timer`, every 5 min | Films as soon as their ten stories are in, Listen when all 50 are, then assembly and staging |
| 16:10 | | Ready-by time, three hours before the release |
| 19:10 | server: desk clock, mailer, social worker | Release, mail and posts, unchanged |

Once the text is handed in, nothing needs Codex or the Mac any more. Until then the edition waits and Admin says what is missing.

## What Codex does each day

Commands run on the server as `bought`, in `/srv/bought`:

```bash
sudo -u bought -H bash -c 'cd /srv/bought && .venv/bin/python -m pipeline.production brief' > brief.json
```

`brief.json` says what is `needed` now, with the rules, the field names and the reports with their source texts. Answer with one JSON object:

```json
{"choice": [{"id": "", "section": "", "film": "", "kind": "", "reason": ""}], "unusable": ["id"], "reviewed_by": "Codex",
 "articles": [{"id": "", "title": "", "subject": "", "dek": "", "body": ["", ""], "why": "", "geography": "", "figure": "", "figure_context": ""}],
 "films": {"business": [{"id": "", "text": "", "fact": "", "caveat": "", "countries": ["KOR"], "country_words": ["korea"]}]}}
```

```bash
sudo -u bought -H bash -c 'cd /srv/bought && .venv/bin/python -m pipeline.production hand-in -' < text.json
```

The answer lists what was accepted, what was refused with the reason, and what is still needed. Good parts are kept, so correct only the
refused ones. The best order, because the server starts on each part at once:

1. `choice`, with `unusable` for reports whose source text cannot carry a story.
2. The articles of one film, then that film's script, for each film. Then the 20 text stories.
3. Stop when `needed` is empty. Do not write `editorial-plan.json`, render, narrate or run the assembly: the server does.

Checks on the text: every number must be in the source, no passage may be copied, and the publisher's rules apply. They cannot tell whether a
claim is true, so compare each article with its source before naming yourself in `reviewed_by`. A list the owner chose is ranked but
never exchanged, except for `unusable` reports, which daily preparation replaces.

When the algorithm picks the stories (`engine_mode` is `on`), the brief lists its 50 and 15 spares, marked `spare`. Return all 50 in `choice`, or name one in
`unusable` when its source text cannot carry a story; the next best report then moves up. This replaces the `spare_stories` step in DAILY_EDITION.md.

## How the server works

Two lanes run side by side: source pictures, and heavy programs one at a time. Every result is a file named after what it was made from, in
`out/issues/<date>/production/`. Stopping the server at any moment costs the step in hand. A failed step waits 1, 3, 10, 20, then 30 minutes.
A changed article remakes only its film, Listen and the assembly. The existing publication gates are unchanged, and nothing here can
publish or mail. The server does not search for product-demo footage. Films use the source pictures and the approved visuals.

## The film studio

The approved themes, maps, fonts, renderer and voice sample were made in folders on the Mac and are not in Git (public repository). They
move once, as a versioned package:

1. First look on the server: `python -m pipeline.production studio find`. The files may already be in the private archive.
2. On the Mac: `python3 pipeline/production/studio.py pack STUDIO --version 2026-12 --out bought-studio.tar.gz --render "node render.cjs ..."
   --output "episodes/{category}/..." --voice "{home}/nano/bin/python ... {jobs} {reference} {out}" --voice-reference REFERENCE.wav`.
   `--include` adds files outside the folder. It lists every file the renderer names but the package lacks.
3. Copy it to the server privately and run `python -m pipeline.production studio install bought-studio.tar.gz`.

Contract: `render` makes one film from `episodes/{category}/timeline.json` and writes `output`. `voice` reads `{jobs}` (`[{slug, text}]`) and
writes `{out}/<slug>.wav` with the approved Chatterbox Nano settings. Its Python environment belongs in `/srv/bought/models/nano`.

A version is checked file by file and never edited. Each film works in its own copy with the Mac's paths rewritten. `linux_port.cjs` is
loaded in front of the renderer: it swaps the Mac Chromium for the server's, Metal for software drawing, and the Apple encoder for x264.
It changes nothing else. Compare the first server film with an approved one by eye before taking over.

## Installing (once, over SSH, as root)

Merge `claude/vps-server-setup` into `main` only when someone is signed in to the server: its automatic deploy refuses. Check `git status` there first,
then pull and run `deploy/setup.sh`; after that, automatic deploys work again. Then ask what is still missing, with the same settings the timer uses:

```bash
systemd-run --pipe --wait -q -p User=bought -p WorkingDirectory=/srv/bought \
  -E BOUGHT_HOME=/srv/bought/models /srv/bought/.venv/bin/python -m pipeline.production doctor
```

The other commands run as `bought` in `/srv/bought` with `.venv/bin/python` and `BOUGHT_HOME=/srv/bought/models`. While an edition is in production, a website deploy waits up to 40 minutes and then
gives up without changing anything. Run it again after 16:10 UTC.

## Taking over

1. `python -m pipeline.production rehearse`. The timer starts it at the next edition's real start hour (`--now`: at once). It works in private
   copies without subscribers and without mail, storage or social keys. Codex hands in the text for it with `brief --private` and
   `hand-in - --private`. After that, close everything and turn the Mac off.
2. Admin shows its progress and timings. At the end the finished files themselves are checked: 50 articles, three decoded films and their
   playback packages, full Listen, the manifest, and that only the server's timer started the work. It passes only within
   nine hours, the time from the start of collection to the ready-by time, Codex's writing included.
3. Watch the three films and read a few articles. They are in `pipeline/data/rehearsals/<id>/out/issues/<date>/ready-public/`.
4. `python -m pipeline.production on` (refused without a passed run). Then change the daily Codex automation: it only writes and
   hands in the text, and no longer narrates, renders, assembles or transfers anything. `off` gives the work back.

## Timings

Codex's time is counted from `brief` to the accepted hand-in, so ask for the brief when the writing starts.
`production-events.jsonl` in the issue folder gets a line whenever a stage is queued, starts, ends or fails. Admin's dashboard shows for each
stage the active work, the queue time, what overlapped, the first 15 and all articles, and the distance to the ready-by time.
`python -m pipeline.production status --issue DATE` prints the same.
