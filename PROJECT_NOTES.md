# BOUGHT — Project Notes (read this instead of re-exploring the code)

Bought is one project: a daily AI-made tech, AI and business newspaper, its news-to-video funnel, its admin desk and its ad auction, running on one VPS. Repo: github.com/Sudeepnt/Bought. Updated 2026-11-15.

## The day

| When | What runs |
| --- | --- |
| 06:00 UTC | The publish clock puts the day's issue live and emails subscribers; the day's winning ads go public with it |
| The next few hours (`reader_hours` in admin Settings, default 4) | Readers come first: automatic fetching and translating wait |
| After that, when the machine is quiet | Fetch the sources, choose the stories (rules now; jev, the user's decision model, plugs into `funnel_evaluator_command`), make the explainer videos and audio, translate; the daily release publishes it (`DAILY_EDITION.md`) |
| Any time | Advertisers bid in points for the coming issues. Bidding for an issue closes at 05:45 UTC on its day (05:50 at the latest after late bids), leaving 10 minutes before it goes live |

Funnel jobs run one at a time, at the lowest CPU and disk priority (nice 19, ionice idle), and automatic ones also wait while the 1-minute load is above 70% of the cores.

Coming, planned by the user: a business-development module that brings readers by itself (emails, social posts). It will be another service on the same VPS.

## Layout

| Folder | What |
| --- | --- |
| `public/` | The site: plain HTML, CSS and JS with no build step. The UI is final (the co-founder's bought-daily): never change how it looks. `UI_NOTES.md` describes it |
| `public/issues/` | Written by the funnel at publish; git-ignored |
| `public/fonts/` | Self-hosted Google Fonts files (OFL), the same files Google served |
| `public/js/live.js`, `public/js/live/` | The Advertise page talking to `backend/`; `js/live/` is built from `backend/client/` (`npm run build:client`), never edited by hand |
| `pipeline/` | Python: sources, funnel, audio, translations, the admin desk, mail, the publish clock, and `server.py` that ties them together. `pipeline/funnel/README.md` |
| `pipeline/explainer/` | The explainer engine: story videos drawn by code from a reusable library (drawings, scene templates, 20 themes, portraits); Claude Haiku plans, code checks, Kokoro speaks, Chromium renders. `pipeline/explainer/README.md` |
| `pipeline/engine/` | The Bought engine: learns from all readers and picks 65 stories (50 and up to 15 spares). Watches only until the setting `engine_mode` is `on`. Every number is in `tuning.py` |
| `backend/` | Node: Bought's Supabase, Stripe, Razorpay and Upstash code with no pages, plus ad videos on Cloudflare R2: the ad auction, wallet and ad delivery. `backend/README.md` |
| `deploy/` | Caddy, systemd, backups, `setup.sh` for the VPS |

## Run it

```sh
~/.cache/bought/funnel-venv/bin/python -m pipeline serve --port 8000     # site on :8000, the desk on :8100 (private), the clock, the backend if npm-installed
PYTHON=~/.cache/bought/funnel-venv/bin/python npm test                   # every test: Python, backend, typecheck
```

Keys on this Mac live in `backend/.env` (git-ignored); the pipeline reads it too (`pipeline/r2.py`). On the VPS everything is in `/etc/bought/bought.env`.

`pipeline/.venv` is broken; use `~/.cache/bought/funnel-venv`. Voice (Kokoro) and translation (M2M100) run from `~/.cache/bought/tts/venv`; config.yaml names them as `$BOUGHT_HOME/...` (default `~/.cache/bought`). The explainer renderer uses `playwright-core` from the root `package.json`; portraits need `potrace`. `ANTHROPIC_API_KEY` (in `backend/.env` here, `/etc/bought/bought.env` on the VPS) turns on the AI scene plans; without it every video uses the plan made by rules.

Without keys in `backend/.env` the Advertise page runs its local simulation. Comments, poll and reaction counts, and unsold ad spots are sample data either way.

## Production

`deploy/setup.sh` on Ubuntu 24.04 (see README). Caddy serves `public/` itself (HTTPS, HTTP/2 and 3, zstd/gzip, the cache rules) and passes HTML pages, `/api/*`, `/confirm`, `/unsubscribe`, `/healthz` to the Python server on 127.0.0.1:8000. The desk (admin) is a second listener on 127.0.0.1:8100, never public: SSH tunnel or Tailscale, password plus authenticator code. Security model: `SECURITY.md`. Cache rules (`cache_policy` in `pipeline/server.py`, mirrored in `deploy/Caddyfile`): `?v=` files, hashed bundle chunks and fonts for a year; issue media an hour; HTML and JSON always revalidated. Bump `?v=` on any CSS or JS you change. Daily backups of `pipeline/data` at 03:30, 14 kept.

## The editor file (2026-11-25, Step 1 of 3)

**The desk pages for this flow (Review, Publish, import, Video toggles, pictures) were removed on 2026-12-30; the code in `pipeline/editorial/` stays.**
It was: Review, Finalize (it starts a job fetching each story's article text, pictures and names), tick Video on up
to 10 stories, **Export bundle**, give it to Claude in a chat (`bought-editorial-kit/DAILY-PROMPT.txt`), **Import paper file**,
check the report, Publish. Publish needs an imported file or the owner's "Publish without editor file". The checks are one
stdlib file (`pipeline/editorial/check.py`), shipped in the bundle as `check_paper.py`. Videos from the file use fresh theme
recipes (`pipeline/explainer/library/kit.cjs`), never repeated (`themes_used`). Code: `pipeline/editorial/` (README there).
Steps 2 (3D shots) and 3 (a quiz under the news) are planned, not built.

## Seeing it first: sources, signals, trends (2026-11-27)

204 sources (145 on; 36 niche ones added 2026-12-30 and 18 more on 2027-01-01, each after its feed, robots.txt and terms were checked; 42 of them the "More blogs" block of 2026-11-29, whose header lists the sites left out and why) in
`pipeline/sources.live.yaml`, each with an `origin` (primary, newsroom, aggregator, social, tip), a `lane` (fast or
normal) and `enabled`; paid or restricted ones (X, Reddit, feeds whose terms limit use or couldn't be read) ship off. The desk's **Sources** page only lists
the ones switched on (since 2026-12-30). Edits saved there before (`desk.db`, `pipeline/sourcelist.py`) and keys
(`data/source_keys.env`, `pipeline/keys.py`) still apply. X is the exception: its box on that page takes the key and a monthly limit and turns it on or off; change sources in the file, the watch lists in `pipeline/watch/`
(GitHub repos, YouTube channels, podcasts, Bluesky/Mastodon/X accounts) and keys in `bought.env`.
**The fast lane** (`funnel fast`, started by the clock every `fast_lane_minutes`, nice 19, waits out reader hours unless allowed)
only collects: articles, `signals` and `sightings`. **Bluesky** is an always-on Jetstream listener (`python -m pipeline stream
bluesky`, `deploy/bought-bluesky.service`). Social posts are signals (280-character plain snippet, 7 days, no pictures) and never
stories by themselves; a post's article link becomes a candidate (`Bluesky via @…`). Clusters need 3 different authors to trend;
their timeline (first post, first link, first newsroom) says why. `articles.confidence` is set by code: confirmed (the official
source said it), reported, developing (social or tip only: never picked by the rules, the owner can still Use it). The desk's
Signals and Tips pages were removed on 2026-12-30; signals still feed the ranking. Reader tips: `POST /api/tip` still stores them,
but there is no tip form on the site and no inbox on the desk. Code: `pipeline/signals.py`, `pipeline/adapters/`, `pipeline/stream/`,
`pipeline/tips.py`, `pipeline/source_pages.py`. Tests: `pipeline/tests/test_sources.py`.

## Story pictures

Cards and the story panel hot-link the source's own picture (`picture` in `issue.json` is the source's https address); we serve no copy. In the story panel the picture and "Read the original" both open the source. Publish keeps a private copy of each with its context in `pipeline/data/library/images/<hash>.<ext>` + `.json` (`pipeline/imagelib.py`), part of "Keep a copy" but not of the daily backup. CSP `img-src` allows `https:` for this.

## Media on Cloudflare R2

With the `R2_*` keys set, publishing uploads each story's explainer (`issues/<date>/explainers/<id>/`: `16x9.mp4`, `9x16.mp4`, their posters, `captions.vtt`, `plan.json`) and the podcast (`issues/<date>/media/`) to the R2 bucket (a year's immutable cache, `?v=` versioned) and `issue.json` points readers at `R2_PUBLIC_URL`; unchanged files are skipped (MD5 against R2's ETag) and the site's own copies are removed. Card pictures, share cards and JSON stay on the site. The paper's video spots play the 16:9 explainer and the clips rail the 9:16 one. Old issues already on R2 keep their files under `media/`. Without the keys the site serves the media itself, as before. Ad videos and pictures go from the browser straight to R2 on a signed PUT link (one key, one content type, the exact size, two hours for videos); pictures live under `ad-images/<user>/<ad>/` and are checked and copied by the server before they can run, so Supabase holds no files at all under `ads/<ad>/<take>.mp4|webm`; the backend then checks the file itself (size, type, ffprobe: picture of at least 240 px, sound, 1 s to 10 min, codecs every browser plays) and readers play it from a 10-minute signed link. No transcoding: HEVC/ProRes uploads are refused with a reason. The S3 keys can only read and write objects; bucket settings (CORS: the site's origin, PUT/GET/HEAD, header content-type) are set in the Cloudflare dashboard.

## The dashboard and reader counts

The admin has three tabs (owner, 2026-12-30: white, simple, few tabs): Home, Social, Settings. Settings holds Times, Emails (`/admin/readers`), Sources, All news, Ads and Backup (`/admin/backup`). Times asks for the release in UTC and stores it in the zone already set (`publish_utc` in `desk.save_settings`), so issue dates and email days stay as they are; `prepare_hours` (6 to 18, default 12) says how long before release collecting starts (`desk.start_at`, used by `daily_prepare.target_date`).

Home (`/admin/dashboard`, 7/30/90 days): alerts (failing sources, failed jobs, a paper less than 3 hours from its time and not ready, what blocks its preparation, mail, backups, disk, withdrawals to pay), how far the next paper is, the main numbers, what readers like and what the engine learned. "More numbers" opens the rest: reading depth, visits by hour, referrers, devices, languages, time zones. All news (`/admin/news`, CSV export) lists every stored story, what happened to it and how readers took it. Code: `pipeline/dashboard.py` (queries), `pipeline/dash_pages.py` (HTML), `pipeline/charts.py` (server-drawn SVG; the only script is the tooltip, allowed by its hash).

Reader numbers come from `public/js/stats.js` posting to `/api/hit`, counted by `pipeline/analytics.py` into `pipeline/data/stats.db`: no cookie, no id, no IP stored; a visitor is a daily-salted hash forgotten the next day; the page keeps only its first-visit date to tell new readers from returning ones. Days are IST. Only daily totals are kept long term.

"What readers like" on Home is the heat map: each category against what readers did per reader who saw its stories, how far down the paper they get, where they slow down, and the top stories. `Front` in `stats.js` watches the story cards: seen (half the card, or half the screen, for a second), passed over, seconds on screen, place and page, deepest card reached; it reports in one batch a minute at most and on leaving. The `front_*` tables count a visitor once per story, day and action, cap one visitor's time (120 s on a card, 1800 s inside a story, per day) and take at most 40 browsers per internet address a day. `pipeline/interest_data.py` (`story_facts`) joins that with likes, comments and the published issue for anything that learns from readers; a number nobody measured is `None`. Stories told only in a film have no card, so nothing says whether they were seen. HTML: `pipeline/interest_page.py`. After editing `stats.js`, put its new hash (first 12 of SHA-256) in `public/index.html`.

## Keep a copy (export and import everything)

Settings → Backup → "Keep a copy" downloads one zip of everything the server holds: every database in `pipeline/data` (SQLite's own snapshot, integrity-checked), pictures, podcasts, translations, logs, all of `pipeline/out`, and `public/issues`, `public/s`, `public/share`, with `manifest.json` listing each file's size and SHA-256 and each table's row count. Not in it: `admin_password.txt`, `admin_session_key` (they stay with the machine, so an import never signs you out) and the keys in `bought.env`. "Import a copy" uploads it, checks every file first and changes nothing until you confirm; then databases are written in place by SQLite's backup (the server keeps running) and the folders are swapped. Paths from another machine are rewritten to this one. What was there before goes to `restore-points/` (one kept), so the import can be undone from the dashboard. No import while a job runs; the clock, new jobs and the reader counter pause during it. Code: `pipeline/copies.py`, routes `/admin/copy/*` in `server.py`, tests `pipeline/tests/test_copies.py`.

## Ads backend in one paragraph

Six display spots and eight classified lines per issue. Bidding opens D-7 06:00 UTC and closes D 05:45 UTC (a 5-minute soft close up to 05:50), 10 minutes before the issue goes live at 06:00 UTC; the times are in `bought_ad_times` and assume that publish time. Sign-in is an email code, Google or Facebook, then (new accounts only) a name and a role; no payment details. Bids are in points: every new email gets 100 free points once (`bought_ad_open_account`), more cost $1 each (Stripe in USD, Razorpay UPI in INR at `USD_INR_RATE`, plus 18% GST in India, charged at purchase). Every spot starts at 1 point, +1 point steps. Until a payment provider is set nothing is sold and buying shows blurred as "Coming soon"; Stripe needs only `STRIPE_SECRET_KEY` (the server asks Stripe whether each checkout was paid; the webhook is optional, for refunds and disputes). Free points are spent first and can't be withdrawn; unused bought points can, paid by hand from the desk. No review: an ad is `ready` when its video or picture is in; at go-live ready winners run and a winner whose ad isn't ready gets every point back. No face detection (MediaPipe removed); the recorder keeps a microphone check. Schema: `backend/supabase/migrations/`.

Every 100 points used brings 100 more free ones, repeating: `bought_ad_reward` (migration `20261125090000_points_reward.sql`) pays when a result turns `live`, so a refunded win earns nothing; each hundred pays once (`bought_ad_rewards`) and sends a `reward` notice, which the page celebrates. The local simulation does the same at settle (`rewardUsed` in `public/js/auction.js`).

## History

- Bought began as a separate Vinext/React app (video broadcast marketplace with a magazine). On 2026-11-05 its non-UI code moved into `backend/`; on 2026-11-06 its pages were deleted (commit 9b937f1) and the newspaper repo (Bt-Newspaper) was merged into this one with its history. The old app is in git history before 9b937f1 if anything needs looking up.
- Bt-Newspaper on GitHub is the newspaper's old repo; this repo replaces it.

## Admin shows UTC only (the owner, 1 January 2027)

Every time on an Admin page is UTC, never Indian time: `admin_pages.utc()` for a stored time, `clock_bar()` for the live clock at the very top of each page
(the server gives the time, `CLOCK_JS` counts on, so a wrong phone clock does not matter; its hash is in `DESK_CSP`). Days and hours of visits are UTC days
and hours from that date (`analytics.UTC`, `dashboard.UTC`); rows before it were counted by Indian time and were not converted. Download names end in `-UTC`.
An issue's date is the paper's own zone and can be a day ahead of UTC, so `interest_data.issue_dates` always takes the newest published issue.
Home's heat map is one map, not four views: `paper_map.heat()` mixes seen, time, taps and copies (weights in `MEASURES`) into 0 to 100, and touched
squares glow on top. It is drawn even with no readers.

The same day the owner also took off the pages: Connections, the Discord community box and every button on a post (Post now, Skip, Mark as posted)
on Social, and "Block an address" on Emails (search the reader, use Block in the row). Posts are a plain list: when, network, what, status. The routes
behind the removed parts (`/admin/social/connect/...`, `check`, `credentials`, `community`, `post`, `skip`, `mark`, `/admin/readers/block`) still
work, so a connection is changed in the code or by calling its route; nothing on a page leads there.
A list changes in its place: put the filter and the list in one element marked `data-part`, and `SWAP_JS` (in every page, hash in `DESK_CSP`)
fetches a same-page link or GET form and swaps only that element, keeping Back and reload working. All news and Emails use it. A page script
that dresses rows must listen for the `part` event and bind by delegation, as `READERS_JS` does.
All news opens with the newest 20 (`dashboard.PAGE`) and `page=N` means the newest N x 20, so "Show 20 more" (`.pager.more`) grows the list where the reader
is; it stops at 500 (`MOST`) and points to the search. The download walks everything with `all_news(..., every=True)`. The chips' numbers come from one
pass over the table, and `idx_articles_fetched` keeps newest-first cheap.

## Invitation to subscribe on the paper (the owner, 1 January 2027)

`Invite` in `public/js/main.js`, styles at the end of `public/styles.css`, built in script so both page copies get it. One small pop-up three seconds
after the paper opens, only in a browser that has not subscribed. The browser alone remembers (`bought.subscribed`, and `bought.invite` for a week
after it was closed): no IP, cookie or id is stored for it, which is what the privacy page says. Details in UI_NOTES.md. Its browser test is
`node web/tests/subscribe-invite.mjs <url>`; `test_interest.py` holds the parts that must not drift.

## Structure: the owner's map of the whole workflow (1 January 2027)

`/admin/structure` (`pipeline/structure_page.py`) draws the owner's map as connected nodes: trigger time, scraping algorithm, 1000 bucket, data repo
(accepted, rejected), 200 bucket, 65 bucket, 15 backup, AI solution (paraphrase, video creation), today's news, publish, socials, newspaper, the KPIs,
category placement, news deleted?, get from backup, admin. No script: nodes are links, details open with `:target`, a phone gets the same steps as a list.
- `gather()` reads what the edition already recorded: `candidate-check.json` (`exclusion_counts` are the rejection reasons, by rule, no AI; the pages
  really opened are `ranked_candidates`), the engine's record, `spares.json`, the replacement records (only `prepared_spare` ones count as spares),
  stats.db, the social tables and the model. `intake-stats.json` counts the whole stored pool, so one paper's own numbers are its `scrape` block
  (`skipped_items` are items dropped at the feed, not known ones) and the stories stored in the 24 hours before its collection. The state on the AI
  node is the coming paper's own `preparation.json`; the bucket numbers are the newest checked edition's, and the page says so when that is an earlier one.
- Sentences about the 200 bucket, the 65 and the spares differ with `engine_mode`: spares and same-category swaps exist only while the algorithm picks.
- An independent review on 1 January 2027 found the mistakes fixed above; its probes are the cases in `tests/test_structure.py`.
- A node with a setting changes the real one: its form posts to `/admin/settings` or `/admin/social/settings` with `back=structure`, which only decides
  where the answer returns. Trigger time is `prepare_hours`, Newspaper is `publish_utc`, Socials are the three video times, the algorithm node is
  `engine_mode` and `engine_min_per_category`, Emails is `mail_morning`. Every time is UTC.
- 200 to 65 stays with the algorithm, not AI (agreed in the handoff): AI only writes. Keep 200, because each category keeps 20 places in it and only
  about a third of the checked stories passed the source checks in the practice run.
- Said on the nodes as not built yet: one shared KPI table (the numbers are read together from separate files), category order decided by the
  algorithm (its suggestion is shown, the paper keeps the fixed order), a timed wait for a picture and a swap after the paper is online.

## The Bought engine (designed with the owner 2026-12-30; it picks the paper since 2027-01-01, the owner's decision)

One engine decides, by the same score, what we collect, what goes in the paper and what we post. Plain statistics on the VPS, no AI model.

Owner's rules
- One newspaper for everyone. No personal papers until there are about 10,000 to 15,000 readers. It learns from all readers together.
- Every category is always in the paper, with at least a few stories. Engagement decides how many above that minimum.
- About 1,500 usable stories -> a bucket of 200 (source trust, keywords, date, as now) -> 65 -> 50 in the paper, up to 15 ready spares for a picture or video that can't be used.
- The same learning decides social posts: today three videos a day, later pictures with text as well.
- The owner says when building starts.

What we take from others (ideas and small formulas rewritten for one shared paper; none of their models fit our size)
- X, xai-org/x-algorithm, Apache-2.0: score = sum of weight x predicted chance of each action; seen-but-skipped counts against a story; each further story from the same
  source or topic counts a little less, down to a floor; new sources get a small lift. Weights scale predicted chances, not raw counts. (The 2023 twitter/the-algorithm is AGPL: do not copy.)
- TikTok and Instagram, published descriptions only: time spent is a main signal; a funnel from many to few; variety rules at the end.
- Yahoo, LinUCB, arXiv 1003.0146: predict a brand-new story from its features, with a lift for what we know little about, so it keeps learning.
- Small samples pulled to the average and position correction: ours (pipeline/social/learn.py already does the first).

Parts
1. Listen: per story seen, skipped, opened, read time, liked, commented, shared; totals only, no reader ids. Own social posts' numbers from the social part.
2. Learn, once a day: how each category, topic, company, source and headline shape does against normal.
3. Pick stories: score the 200, category minimums first, then the best of the rest, then variety; 50 + spares.
4. Set category sizes: moves a little each day within a minimum and a maximum.
5. Pick posts: which stories, which format (video, picture with text), which network and hour. Posting rules, budgets and the Start/Stop switch stay in charge.
6. Tell the collector which topics and sources to check more often. It never adds or drops a source by itself.
7. Admin page: heat map, and why each story was picked.

Safety: trust, date, duplicate and evidence checks always come before the score; clicks alone never win; one reader counts once per story per day; the engine starts beside today's
ranking (shows what it would have picked) and takes over only when the owner says so.

Built in `pipeline/engine/` (parts 2, 3, 4, 6 and the ranking for 5)
- Desk settings `engine_mode` (`on` by default since 1 January 2027, or `shadow` = it only watches) and `engine_min_per_category` (4). The switch is "Who picks the stories"
  on Settings, Times. A fault while planning or picking falls back to the usual selection for that paper (`daily_prepare.engine_selection`), so it never costs an issue.
- In shadow, only `data/engine/` is written: `model.json` (what was learned) and `issues/DATE.json` (what it would have picked, and why). When on, `daily_prepare` also
  uses it to pick, writes `spares.json` beside the private issue, adds `spares` to the editor's input and checks the collector's sources in order of interest.
- The learning reads `interest_data.story_facts()`. Without it, or without readers, the score is today's score.
- It tests itself every day: it keeps a quarter of the issues aside, guesses what readers liked there and compares (`learn.proven`). Its say in the score and in the
  section sizes grows only as far as those guesses come true, so readers without a clear taste change nothing. One step of interest is worth 2 points, like a step of source trust.
- Geopolitics keeps at least 7 stories and Business and Founders 6 each, because the three films need them (`FILM_FLOORS`).
- What one visitor alone could have caused never lifts a story. Comments are counted as messages today; a `commenters` number per story would be better.
- Home's heat map of the paper is `paper_map.py`: the Advertise page's newspaper drawing without ad spots, laid out like the newest issue, with a glow (green, yellow,
  red; the owner's choice, no blue). `stats.js` counts the parts as `boxes`: seen, time, touched, copied from, and which of 12 x 8 squares was touched. Never what was
  copied, and nothing about one reader is kept after a day. `interest_data.paper()` reads them. The Advertise page itself stays hidden.
- `engine/page.py section(desk)` is its card of what it learned and picked. The owner took it off Home on 1 January 2027; nothing shows it now.
- Our own posts feed the learning (`outside.post_rows`, read only): each network's films are compared with each other by the numbers `social/learn.py`
  already scores, and a film's result is shared by the stories it shows (`POST_WEIGHT`). A network with no numbers says nothing, so this grows by itself as more
  networks report. The posts are the three films, and the films are the paper's first 30 stories, so with the engine on it also decides what is posted.
  `outside.rank_for_social()` is for single-story posts, which are not made now; nothing calls it.

Still remaining
- [x] Turned on by the owner on 1 January 2027, after a practice run on that day's real news in a cloud container (71 of 127 sources reachable there, 163 eligible
  stories, 57 passed the source checks): 50 stories and 7 spares, 43 of the 50 the same as the usual ranking; the other 7 changed for a working picture or variety.
- [ ] Owner: confirm the minimum per category.
- [x] Social analytics: connected on 1 January 2027 (see above). Every network whose numbers Codex connects is read from then on, with no further change here.
- [ ] Parts 1, 5 (choosing the format, network and hour) and 7.

## Planned: engagement stats and badges (requested, not built)

Measure how long readers spend on each story and show LinkedIn-style signals ("Most viewed", impression counts): impression (card >=50% visible for >=1 s), dwell seconds, video watch seconds. Needs a small collector endpoint plus SQLite and a nightly stage that turns counts into badges. Anonymous random id, no personal data; counts show only once a story has enough views.

## Explainer videos (2026-11-15, videos and desk page removed 2026-12-30)

The owner removed the Explainers page and every per-story video. `pipeline/story_videos.py` deletes the files once, from R2 and the server, and takes them off the
old issue pages; `funnel_video_count: 0` keeps new ones from being made. The library code stays because the editorial briefing uses it. What follows is history.

The old video system (a still picture plus headline plus voice in 20 reel themes, `prime_render.cjs`, and the older presenter/avatar videos) was deleted. Every story video is now an explainer drawn by code: `pipeline/explainer/` (README there). The library is built once and reused: 44 drawings with named parts, 18 scene templates with real 9:16 and 16:9 layouts, the 20 approved themes as data, and traced line portraits (`python -m pipeline explainer portrait add`). The only AI is one Claude Haiku Batch API call per story (the scene plan, ids limited to the library) and the local Kokoro voice. Code checks every quote, number, date and name against the sources before rendering; a plan that fails twice waits on the desk (`/admin/explainers`) with no video. Rendering is deterministic (every animation set to the frame's time), runs at the lowest priority and waits out the reader hours. Tests: `pipeline/tests/test_explainer.py`.

## Daily social publishing (30 December 2026)

Use **Bought Media identities only**, including for sign-in and authorization.
The verified destinations are in `pipeline/social/brand.py`. Never select a
personal profile as a backup. The desktop Social page and
`python -m pipeline social status` report the latest edition's three native
video deliveries per network. Check the delivery record and platform before
retrying an ambiguous upload. The worker keeps its receipt while the provider
processes the video. It skips stale slots and previous editions.

- Discord delivers to Bought Media's news channel. Bluesky checks the handle
  and DID. The Meta destinations are the Bought Media Page and the
  `@boughtmediahq` Instagram and Threads accounts. These five networks each
  returned three verified native posts for 30 December.
- The optional Buffer route uses `CONNECT_BUFFER_API_KEY`,
  `CONNECT_BUFFER_ORGANIZATION_ID` and one `CONNECT_BUFFER_<NETWORK>_CHANNEL_ID`
  per approved X, Pinterest or YouTube channel. Pinterest also needs
  `CONNECT_BUFFER_PINTEREST_BOARD_ID` for the public Bought Daily board.
  Keep secrets outside Git. The scoped key needs account read, posts read
  and write, and assets read and write. It cannot read messages or analytics.
  Use one upload per dated playback URL and workspace. Check the channel
  before each submission, then confirm the post, video ID and network link.
  A configured channel, ready asset or accepted queue entry is still pending.
  Set the channel ID to `auto` to let the existing worker find the exact
  authorized Bought account in that workspace. Only enabled, due video slots
  trigger a lookup. It checks after 3, 15 and 60 minutes, then every 4 hours
  while due. The desk’s Test button can check immediately. The first verified
  channel ID stays pinned. Use an explicit ID for a reviewed replacement.
  Discovery can only read existing grants. A Buffer route never falls back
  to direct posting. For Pinterest, keep Bought's read grant active as well.
  Buffer can return the account handle or numeric ID. The publisher checks
  the board ID and owner URL in Buffer, then reads the board from Pinterest
  to verify it is public and belongs to Bought before each submission.
  If the board is missing in Buffer, refresh the board list in its composer
  and run Test on the desk before trying to send.
- Direct X reads and posts stay off while `allow_paid_x=0`. A Buffer route
  uses its own free allowance. Direct Pinterest roundups stay blocked until
  the app actually has Standard access and `BOUGHT_PINTEREST_STANDARD_ACCESS=1`.
  When switching, let Buffer finish all submitted Pins before unsetting
  `CONNECT_BUFFER_PINTEREST_CHANNEL_ID` on the server. Keep the other channels.
  Test the direct account and public board before the next video. Only the
  direct API's matching Pin ID, owner, public board and video type complete
  the receipt. A pending Pin must never be sent through a second route.
- LinkedIn posts belong to the Bought Media company Page. A real LinkedIn
  Super Admin must authorize that Page with Buffer. Keep member login disabled
  in Bought. Never select the member profile as a publishing channel.
  Confirm the company ID, Page URL and workspace channel independently.
  Set `BOUGHT_LINKEDIN_AUTHOR` to `urn:li:organization:<company ID>` and
  `CONNECT_BUFFER_LINKEDIN_CHANNEL_ID` to the explicit Buffer channel ID.
  Set `BOUGHT_LINKEDIN_PAGE_SLUG` to the verified slug when Buffer returns
  a vanity URL. The `auto` setting is disabled for LinkedIn. Test with
  `python -m pipeline social check --platform linkedin` before activation.
  A valid receipt needs the same company Page and video asset, automatic
  delivery, sent status and a native LinkedIn post link.
- Reddit is off until written approval covers ongoing commercial profile video
  uploads through the external OAuth API. A receipt for the request, source
  access or a Devvit install does not qualify. Confirm the approved scopes and
  client method before enabling. For an approved compatible grant, install
  `pipeline/social/requirements-reddit.lock` in the publisher environment. Set
  `BOUGHT_REDDIT_CLIENT_ID`, `BOUGHT_REDDIT_CLIENT_SECRET`,
  `BOUGHT_REDDIT_USERNAME=Ok_Value_3254` and `BOUGHT_REDDIT_PROFILE_VIDEO_APPROVED=1`
  in the protected environment. Connect the same profile from Social. Keep the
  news source switch separate. The worker checks the live user before upload,
  posts only to the brand profile, and verifies the native video via its post ID.
  Check the profile if Reddit omits the receipt. Never resend an uncertain upload.
- Snapchat is a separate manual draft. Telegram is deferred.
- TikTok daily uploads require a publishing partner. Keep this route off until
  an eligible Bought Media account is authorized in the brand Buffer workspace.
  Confirm its public profile URL, immutable service ID and workspace channel
  independently before setting `BOUGHT_BUFFER_TIKTOK_HANDLE`,
  `BOUGHT_BUFFER_TIKTOK_SERVICE_ID` and `CONNECT_BUFFER_TIKTOK_CHANNEL_ID`.
  No channel is selected automatically. Run the desk's Test before enabling
  publishing. A reminder, different profile, missing native video link or
  wrong attachment does not count as delivery. Keep the existing receipt
  and investigate before any retry. The direct private test uploader remains
  blocked for daily videos.

The existing social worker handles all daily uploads from the server.
Use the Social page to change the three times shown in UTC. The staggered
schedule starts with the 1 January 2027 edition.
The defaults follow actual public release by 15, 495 and 975 minutes. The
clock shifts with the Chatham release offset and any delay. Saving times
preserves existing rows and channel settings. Recovery spaces overdue videos
on one channel by an hour or the configured gap if shorter, within the existing
12-hour window. An unanswered upload is never counted as a receipt. Review
`/admin/social` for each delivery and `python -m pipeline social check --platform youtube`
for a read-only channel check. Use the private desk to initiate direct OAuth.
Callback URLs follow `https://bought.media/oauth/<login>/callback`.
The small test suite uses mocked providers and runs with
`python -m pytest pipeline/tests/test_social*.py -q`.

### Instagram delivery on the VPS (2027-01-02)

The existing `bought-social.timer` sends all three released films for
`@boughtmediahq` through Zernio's Instagram Login integration. Only this
account has `ig_transport=zernio` in its private `social_accounts.settings`.
The key in `/etc/bought/instagram-zernio.json` belongs to one Bought profile.
Keep the file owned by root, readable by the worker group only, outside the
repository and public files. Keep the one-time enrollment gate closed.
The key needs Accounts and Publishing. Instagram grants only basic profile
and content publishing. The separate Meta grant still supplies insights.

Use `python -m pipeline social check --platform instagram` in the worker
environment to verify access without sending anything. The worker checks
the live identity, release, file, caption, slot, feed and existing job
before dispatch. It saves the reference `bought-ig-YYYY-MM-DD-N` before
making the single publishing request. If the response is lost, look up that
reference and check the same account feed. Never reset a submitted job or
manually upload a second copy. A published job must match the native Reel
and caption before the desk counts it. Home flags recent failures. Social
shows links and distinguishes API delivery from manual publication.

### Independent Meta publishing logins (2026-12-30)

The Facebook-only configuration uses `BOUGHT_META_FACEBOOK_CONFIG_ID` and
`BOUGHT_META_FACEBOOK_PAGE_ID`. Instagram Unified Login shares the Meta app
credentials, with its own `BOUGHT_META_INSTAGRAM_CONFIG_ID` and
`BOUGHT_INSTAGRAM_USERNAME`. Keep each configuration's redirect registered
at `https://bought.media/oauth/meta/callback` and
`https://bought.media/oauth/instagram/callback`, respectively. The Instagram
system user selects the assigned professional account by username. Facebook
and Instagram reconnections preserve each other's account records.
When direct Instagram delivery is selected, the social worker checks the Unified Login profile and publishing quota hourly
and before a due transfer. A revoked grant leaves the videos queued and shows
the reconnect action. Temporary read failures wait five minutes. A new grant
must pass the publishing check before it can replace a saved connection.

Threads uses its own `BOUGHT_THREADS_APP_ID`, `BOUGHT_THREADS_APP_SECRET` and
`BOUGHT_THREADS_USERNAME` with `https://bought.media/oauth/threads/callback`.
The social worker refreshes the long-lived Threads token before expiry.
The worker verifies the exact Facebook Page and Threads ID and username
hourly and before scheduled uploads. If Meta blocks API access, the affected
channel holds unsent videos while they remain current. With a video due, it
rechecks access every 15 minutes. The desk's Test button runs a read-only
check immediately. No failed or ambiguous write is replayed by this check.
Use the private desk to reconnect a revoked grant. Check the platform's media
and the recorded post ID before retrying any ambiguous publishing attempt.
For Instagram recovery, the optional non-admin employee route stays hidden
until the publisher has a dedicated system user. Scope the user to this app
and the Bought Instagram asset with Content and Insights. Do not request ads,
payment, account-management, Page, inbox or administrator rights. For
`BOUGHT_INSTAGRAM_SYSTEM_USER_ID` use the [app-scoped system user ID](https://developers.facebook.com/docs/business-management-apis/system-users/create-retrieve-update/).
Business Suite shows a different, canonical number. Check the [publisher's app roles](https://developers.facebook.com/docs/graph-api/reference/app/roles)
and verify the tester is Bought Daily Publisher before pinning its ID in the
server’s private Instagram environment. Keep other settings unchanged. Use the
authenticated Social page for the token. Never paste it into a ticket or log.
The server checks the app and user IDs, the three Instagram scopes, profile
ID, username and publishing quota before saving. Expiring system tokens are
renewed starting two days before expiry, with the same checks on replacement.
The standard Unified Login connection remains available independently.
The production worker published the 30 December Geopolitics and Launches
videos to the Bought Media Page and @boughtmediahq on Instagram and Threads.
All three APIs returned media IDs and metrics. Bought checks video readiness
once per minute for up to five minutes before publishing to Instagram or Threads.

### Morning send per reader time zone (2026-12-09)

The sign-up form now also posts the browser's time zone (`Intl` name, `timezone` field; `main.js?v=tz3`, look unchanged); stored in `subscribers.timezone` next to `country`
(`mailer.clean_timezone` drops anything that is not a real zone name). A reader's zone: browser zone, unless it belongs to a different country than the one they chose;
else the country's own zone (the middle one by offset when it has several); else the publish zone. Desk settings `mail_mode` (`morning` default, or `at_publish` = the old
blast at go-live; going live in morning mode sends nothing, the desk's Send button still sends to everyone who has not had it) and `mail_morning` (`07:00` local).
VPS job: `bought-mail.timer` (every 10 min) runs `python -m pipeline mail-morning` (`mailer.run_morning`): latest live issue (needs `issues.live_at`), a reader is due at the first time
their clock shows `mail_morning` after both the issue going live and their signup (a new reader waits for their next morning), never for an issue older than 36 h.
No double mail: the address is claimed in `email_log` as `sending` BEFORE the mail goes out (one winner, a run that dies leaves the row, so that reader at worst misses one issue),
then `sent` or `failed`; failed ones are retried after 30 min; a file lock stops overlapping runs. Tests: `pipeline/tests/test_mail_morning.py`.
Deploy: `git pull` on the VPS, `setup.sh` installs the units (or copy `deploy/bought-mail.*` to /etc/systemd/system, `systemctl daemon-reload`, `systemctl enable --now bought-mail.timer`),
restart bought.service, rebuild the `.br`/`.gz` copies of public/js/main.js and index.html. Needs the mail settings (Resend) and the site address set, else the job says "skipped".

### Where the data lives, and every way it is backed up (2026-12-09)

Subscribers (email, status, token, country, timezone, dates) and the send log (`email_log`) are plain SQLite in `pipeline/data/desk.db` on the VPS. There is NO Postgres on the VPS:
the only Postgres is Supabase (hosted outside the VPS): ad accounts, ads, bids, wallets, payments, results (15 `bought_*` tables) and the sign-in accounts (Supabase Auth). Story text,
videos and pictures are on Cloudflare R2 and are not backed up here. Backups:
- **Supabase** (`pipeline/supabase_backup.py`): `python -m pipeline supabase-backup` reads every table and every auth account with the service-role key (read page by page, each table's count re-checked,
  re-read if it moved) into `pipeline/data/supabase/` (`tables/*.json`, `auth_users.json`, `restore.sql`, `manifest.json`, `status.json`). A failed run keeps the last good copy and the dashboard "Keep a copy" card warns
  (also when never saved or older than 2 days). It runs before every nightly backup (`bought-backup.service` ExecStartPre) and before every "Download a copy", so the zip and `backups/<date>/supabase/` carry it.
  New table in a migration: add it to `TABLES` (a test fails otherwise). Restore into a NEW project: apply `backend/supabase/migrations`, `python -m pipeline supabase-restore [--db-url postgres://…]` (makes the auth accounts with their old ids,
  then loads `restore.sql` with psql, or run that file in the SQL editor). The SQL part is tested against the real migration in PGlite (`backend/tests/support/restore-check.mjs`); the REST reads and the auth-admin calls are tested against fakes only,
  never against a live Supabase (the VPS has no keys yet): check one real run, and one restore into a scratch project.
- **Admin on phones**: `PHONE` in `pipeline/admin_pages.py` is loaded last on every Admin page and only applies up to 640 px. A table with class `stack` becomes a list there, and its column titles are hidden, so give each number cell `data-l="column name"`.
- **Mailing list file**: the top of `/admin/readers` downloads `subscribers.csv` and `send-log.csv` and imports them back (`pipeline/subscriber_file.py`: add-only, never undoes an unsubscribe/bounce/complaint,
  keeps tokens so old unsubscribe links work, the send log import stops an old issue being mailed again, formula-looking cells are marked with a leading `'` that import strips).
- **Keep a copy** (dashboard): one zip with every SQLite database, the Supabase files above, the issues; import with undo.
- **Nightly** `deploy/backup.py` into `/srv/bought/backups` (14 kept): same disk as the server, so it does not survive losing the VPS. Off-server copy NOT done yet (needs a private bucket).
- Never in a backup: keys (`/etc/bought/bought.env`, `backend/.env`), the desk password, and the delete password for Readers
  (`pipeline/data/delete_password.txt`, a salted hash; delete that file on the server to choose a new one).

### Morning email (2026-12-05)

On 1 January 2027 the live newsletter used Amazon SES in Mumbai via SMTP as `daily@bought.media`.
Both the mail timer's service and the site load the private SES override after the base Resend settings.
Preserve that order on deployment. Each newsletter recipient gets one email through one provider.
The VPS permits 1,000 sends per rolling 24 hours and 30,000 per UTC month, reserving ten sends against each limit.
With one daily issue, that supports 967 readers in a 31-day month before other usage. Review the limit at 900 readers.
Admin → Settings → Emails shows the configured relay, most recent send counts and current allowance. The displayed
limits come from Bought. The SES account can have a different quota. The rolling day excludes events exactly 24 hours old.
The mail worker refreshes its [SMTP connection](https://docs.aws.amazon.com/ses/latest/dg/troubleshoot-smtp.html)
every 100 accepted messages and continues with the same batch. This is independent of its daily allowance.
Each recipient is checked against the active subscription again as the worker claims the send. An opt-out, block,
permanent bounce or complaint during a batch stops later claims. If the SMTP server disconnects after it asks for the
message body and before its final receipt, the claim stays in `sending` and one slot is reserved. Review provider
records before considering any resend. A definite rejection can still be retried. Signups use no mail allowance.
Check the effective service settings and the Amazon SES account dashboard when verifying capacity.
Never put credentials in the repository.
Signup is immediate (2026-12-10); former pending readers are activated on startup. Blocklisted, bounced and complained addresses cannot subscribe. One-click unsubscribe and one email per reader per issue (email_log) remain. Bounces and complaints: SES -> SNS topic ->
`POST /api/mail-events/<BOUGHT_SES_WEBHOOK_SECRET>`. Set `BOUGHT_SES_TOPIC_ARN` to the exact SNS topic before subscribing it. Bought verifies each SNS signature against a certificate fetched over HTTPS from that region's SNS host before confirming a subscription or suppressing a reader. Keep the SES path secret separate from `BOUGHT_MAIL_WEBHOOK_SECRET`, which is the Resend Svix signing secret used at `/api/mail-events`. Hard bounces and complaints become status bounced / complained and are never mailed or re-subscribed.
New SES accounts are in a sandbox until production access is granted (owner requests it). A postal address for the footer (`mail_address` desk setting) is still needed by law. Newsletter design stays in Python
(no React Email: it would add a Node build step for no gain).

## Production on the VPS from Codex's text (2026-12-30)

`pipeline/production/`, `deploy/bought-production.*`, [PRODUCTION.md](PRODUCTION.md). Online and switched off since 31 December;
the units wait on `claude/vps-server-setup`. Once it is on, `daily_prepare` screens up to 100 reports instead of
stopping at 50, so Codex has a choice and spares. It shares its lock, list commit and timings with the worker. `review_edition` builds
the publisher's records and Listen through two functions the worker also uses. Render benchmark in a cloud container with software drawing at
full size (1440x2560, one core): 0.24 s per frame for light scenes, 0.95 s for heavy ones, so 0.7 to 2.7 hours for three films. Not yet
measured on the VPS or with the approved renderer.

## The co-founder's list (1 January 2027)

Four things were added to Admin, Settings, so that what the paper does is written down where the owners can read it:

- **Reports** (`pipeline/reports.py`, `/admin/reports`, `/admin/reports.csv`): today, 7, 30 or 90 UTC days against the days before. The goal numbers
  stand first: visitors, visits that came from the newsletter, subscribed. Money is typed in by the month (`desk.db`, table `money`, `POST /admin/money`),
  because nobody reports costs to the server. What is not measured is said on the page (newsletter opens, cost per AI step, uptime).
- **Visits from the newsletter**: every link in the morning email ends in `?from=mail`. `public/js/stats.js` reports such a visit with `r: "newsletter"`
  and takes the mark out of the address bar; `analytics.referrer` files it as "Newsletter". No name or address is involved (the privacy page says so).
- **Algorithm** (`pipeline/algorithm_page.py`, `/admin/algorithm`): on what basis a story is chosen, with every number read from `engine/tuning.py`;
  what is measured; the rules that can be changed from Admin; rules that could be added (none of those is built).
- **Is it real?** (`pipeline/verify.py`, `pipeline/factcheck.yaml`): before the stories are picked, the fact-checkers on the list are read (at most every
  six hours) and a story whose headline says much the same as one of their verdicts of the last 30 days is written to `verification.json`. The desk
  setting `verify_mode` is `watch` (written down only, the default) or `on` (kept out: `verify.held` feeds `daily_prepare.ranked_pool`). The check itself
  always looks at the whole pool (`hold=False`), or a held story would drop out of the check and come back. A fact-checker whose terms forbid automated
  reading stays off in the list. Trouble here never stops the paper.
- **SOPs** (`pipeline/sops.py`, `/admin/sops`, `SOPS.md`): the twelve core procedures in the co-founder's eleven-field form, each true of the running
  system, with "partly" and the gap where something is not built. After changing one, run `python -m pipeline.sops > SOPS.md`.

## Which stories count as published (2 January 2027)

The daily release (`daily_release`, `publish_review.publish`) puts a paper online without touching the news store, so `status='used'` was never set and
Admin showed "Published 0" with 36,000 stories stored. The papers that are online are the truth now: `desk.mark_published(news, desk)` gives every story
of every live paper (the desk's list and the public `issue.json`, together) the mark `reject_reason = 'issue:DATE'`, and takes it away from a story that
was removed from that paper. It writes only when a paper changed (a fingerprint in `news.db`, table `notes`), so the Admin pages that read stories call
it on every load. Admin counts a story as published by that mark (`dashboard.PUBLISHED`), whatever its status is by then: a published story older than
two days turns `expired` like any other and must not show as "Too old". A story on a fixed list that is not online yet shows "Picked for DATE"
(`desk.picked_for`). In SQL, write `COALESCE(reject_reason,'')` before `LIKE`: with a bare NULL, `NOT (...)` drops the row.

## What happened to a story, and why (2 January 2027)

All news said "Too old" for nearly every story, because a story that is never picked simply ages out (`scoring` turns everything older than two days
`expired`) and the reason was not on it. The reasons exist in each paper's own records: `out/issues/DATE/*-check.json` (the stories whose original pages
were opened, and why one failed) and the spares. `fates.mark(news)` writes them onto the story (`articles.fate`, `fate_issue`: `spare`, `passed`,
`failed:REASON`, or `unrecorded` for stories from before the first paper that kept such records), only when a record changed. `dashboard.what_happened`
turns all of it into a tag (Published, Picked, Accepted, Rejected, Waiting, Not picked) and one plain reason, and `NEWS_FILTERS` are groups that add
up to Everything (a test checks that). A story that aged out with nothing on it was never among the best of its day: "Scored too low". "Too old" is
left only for a story that was already older than two days when it was collected.

