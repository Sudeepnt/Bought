# Daily production on the VPS

The server makes the whole edition: it collects, checks, writes, narrates, renders, assembles and stages it. No Mac, chat or
browser takes part. Code: `pipeline/production/`. Units: `deploy/bought-production.service` and `.timer`.

**Status, 30 December 2026: built and tested with stand-ins, not yet proven on the server.** The desktop automation still makes
the real edition. It stays on until a full private run has passed (see "Taking over").

## Who does what

| Time (UTC, December) | Program | Work |
| - | - | - |
| 07:10 | `bought-prepare.timer`, every 5 min | Collects, screens original pages, freezes 50 reports and a wider checked pool |
| next | `bought-production.timer`, every 5 min | Everything below, then hands over `editorial-plan.json` |
| 16:10 | | Ready-by time, three hours before the release |
| 19:10 | desk clock, mailer, social worker | Release, mail and posts, unchanged |

Steps of the production worker (`worker.py`). Three lanes run side by side: AI calls, source pictures, and heavy programs (one at a time).

1. The AI ranks the checked pool and sorts it into the three films and six sections (65 reports: 50 and up to 15 spares).
2. The AI reads each report's source text. Bad reports are replaced by spares. Software composes the final 50, film stories first.
3. The AI writes the articles, film stories first. Software checks every number against the source, looks for copied text and applies the
   publisher's rules. A second AI pass compares each article with its source. A failed article is written again with the reasons. After
   four failures a spare takes its place.
4. As soon as a film's ten articles are final: script, narration, pause clean-up, caption times, film. This overlaps with the writing.
5. When all 50 are final: the full Listen, into the same cache the assembly uses.
6. `daily_prepare` assembles, validates, compresses and stages the edition with the existing gates. Nothing here can publish or mail.

Every result is a file named after what it was made from, in `out/issues/<date>/production/`. Stopping the server at any moment costs the
step in hand. A failed step waits 1, 3, 10, 20, then 30 minutes. A list the owner chose is put in order but never exchanged, except for
reports that fail the source review, which `daily_prepare` replaces as before.

The worker does not search for product-demo footage. Films use the source pictures and the approved visuals, and record that honestly.

## AI access

Off until the owner approves it. Settings live in `/etc/bought/editor.env` (root only), documented in `pipeline/production/access.py`.
The client runs headless with no tools, no web, an empty folder and none of the server's other keys, because it reads text from other sites.

Choose one:

- **Subscription sign-in.** `BOUGHT_EDITOR=codex`, `BOUGHT_EDITOR_BILLING=subscription`, then once, as the `bought` user:
  `HOME=/var/lib/bought-editor CODEX_HOME=/var/lib/bought-editor/.codex codex login --device-auth`. Or `BOUGHT_EDITOR=claude` with
  `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`. Check that the plan's terms and limits cover unattended daily use.
- **Paid key.** `BOUGHT_EDITOR_BILLING=api`, `BOUGHT_EDITOR_PAID_OK=yes`, `CODEX_API_KEY` or `ANTHROPIC_API_KEY`, and for Claude
  `BOUGHT_EDITOR_MAX_USD`, the most one edition may cost. Set a monthly limit at the provider too.

Every client also stops at `BOUGHT_EDITOR_MAX_TOKENS` per edition (default 3,000,000). A key that is already in `bought.env` for something
else does not count as approval.

## The film studio

The approved themes, maps, fonts, renderer and voice sample were made in folders on the Mac and are not in Git (public repository). They
move once, as a versioned package:

1. First look on the server: `python -m pipeline.production studio find`. The files may already be in the private archive.
2. On the Mac: `python3 pipeline/production/studio.py pack STUDIO --version 2026-12 --out bought-studio.tar.gz --render "node render.cjs ..."
   --output "episodes/{category}/..." --voice "{home}/nano/bin/python ... {jobs} {reference} {out}" --voice-reference REFERENCE.wav`.
   `--include` adds files outside the folder. It lists every file the renderer names but the package lacks.
3. Copy it to the server privately and run `python -m pipeline.production studio install bought-studio.tar.gz`.

Contract: `render` makes one film from `episodes/{category}/timeline.json` and writes `output`. The approved story renderers go in
`engines/geopolitics` and `engines/category`. For that layout, use `node {root}/pipeline/production/render_segments.cjs {category}` with
`episodes/{category}/video.mp4` as the output. The studio also needs the approved shared `engine/themes.json` and
`engine/assets/world.json`. The wrapper keeps completed story segments when the same inputs are retried.

The voice command reads `{jobs}` (`[{slug, text}]`) and writes `{out}/<slug>.wav` with the approved Chatterbox Nano settings.
For the supplied runner, use `{home}/nano/venv/bin/python {root}/pipeline/production/nano_voice.py {jobs} {reference} {out} --runtime {home}/nano`.
The runtime needs the pinned approved model in `model/` and its Chatterbox source in `src/`. Keep the selected voice reference in the private
studio. The speech tool uses the cached model offline.

A version is checked file by file and never edited. Each film works in its own copy with the Mac's paths rewritten. `linux_port.cjs` is
loaded in front of the renderer: it swaps the Mac Chromium for the server's, Metal for software drawing, and the Apple encoder for x264.
It changes nothing else. Compare the first server film with an approved one by eye before taking over.

## Installing (once, over SSH, as root)

`deploy/` changes are not deployed automatically. After the merge: pull and run `deploy/setup.sh`. Then ask what is still missing, with the
same settings the timer uses:

```bash
systemd-run --pipe --wait -q -p User=bought -p WorkingDirectory=/srv/bought -p EnvironmentFile=/etc/bought/editor.env \
  -E BOUGHT_HOME=/srv/bought/models /srv/bought/.venv/bin/python -m pipeline.production doctor
```

The other commands run as `bought` in `/srv/bought` with `.venv/bin/python` and `BOUGHT_HOME=/srv/bought/models`. While an edition is in production, a website deploy waits up to 40 minutes and then
gives up without changing anything. Run it again after 16:10 UTC.

## Taking over

1. `python -m pipeline.production rehearse`. The timer starts it at the next edition's real start hour (`--now`: at once). It works in private
   copies without subscribers and without mail, storage or social keys. Close everything and turn the Mac off.
2. Admin shows its progress and timings. At the end the finished files themselves are checked: 50 articles, three decoded films and their
   playback packages, full Listen, the manifest, and that only the server's timer started the work. It passes only within nine hours, the time from the start
   of collection to the ready-by time.
3. Watch the three films and read a few articles. They are in `pipeline/data/rehearsals/<id>/out/issues/<date>/ready-public/`.
4. `python -m pipeline.production on` (refused without a passed run). Then retire the desktop automation. `off` gives the work back.

## Timings

`production-events.jsonl` in the issue folder gets a line whenever a stage is queued, starts, ends or fails. Admin's dashboard shows for each
stage the active work, the queue time, what overlapped, the first 15 and all articles, and the distance to the ready-by time.
`python -m pipeline.production status --issue DATE` prints the same.
