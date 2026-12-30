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

106 sources (91 on; 42 of them the "More blogs" block of 2026-11-29, whose header lists the sites left out and why) in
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

The desk opens on Dashboard (`/admin/dashboard`, 7/30/90 days): alerts (failing sources, failed jobs, an issue close to its time and not ready, what blocks its preparation, mail, backups, disk, withdrawals to pay), headline numbers, visits by hour against the publish time, referrers, devices, languages, time zones and Keep a copy. All news (`/admin/news`, CSV export) lists every stored story, what happened to it and how readers took it. Code: `pipeline/dashboard.py` (queries), `pipeline/dash_pages.py` (HTML), `pipeline/charts.py` (server-drawn SVG; the only script is the tooltip, allowed by its hash).

Reader numbers come from `public/js/stats.js` posting to `/api/hit`, counted by `pipeline/analytics.py` into `pipeline/data/stats.db`: no cookie, no id, no IP stored; a visitor is a daily-salted hash forgotten the next day; the page keeps only its first-visit date to tell new readers from returning ones. Days are IST. Only daily totals are kept long term.

## Keep a copy (export and import everything)

Dashboard → "Keep a copy" downloads one zip of everything the server holds: every database in `pipeline/data` (SQLite's own snapshot, integrity-checked), pictures, podcasts, translations, logs, all of `pipeline/out`, and `public/issues`, `public/s`, `public/share`, with `manifest.json` listing each file's size and SHA-256 and each table's row count. Not in it: `admin_password.txt`, `admin_session_key` (they stay with the machine, so an import never signs you out) and the keys in `bought.env`. "Import a copy" uploads it, checks every file first and changes nothing until you confirm; then databases are written in place by SQLite's backup (the server keeps running) and the folders are swapped. Paths from another machine are rewritten to this one. What was there before goes to `restore-points/` (one kept), so the import can be undone from the dashboard. No import while a job runs; the clock, new jobs and the reader counter pause during it. Code: `pipeline/copies.py`, routes `/admin/copy/*` in `server.py`, tests `pipeline/tests/test_copies.py`.

## Ads backend in one paragraph

Six display spots and eight classified lines per issue. Bidding opens D-7 06:00 UTC and closes D 05:45 UTC (a 5-minute soft close up to 05:50), 10 minutes before the issue goes live at 06:00 UTC; the times are in `bought_ad_times` and assume that publish time. Sign-in is an email code, Google or Facebook, then (new accounts only) a name and a role; no payment details. Bids are in points: every new email gets 100 free points once (`bought_ad_open_account`), more cost $1 each (Stripe in USD, Razorpay UPI in INR at `USD_INR_RATE`, plus 18% GST in India, charged at purchase). Every spot starts at 1 point, +1 point steps. Until a payment provider is set nothing is sold and buying shows blurred as "Coming soon"; Stripe needs only `STRIPE_SECRET_KEY` (the server asks Stripe whether each checkout was paid; the webhook is optional, for refunds and disputes). Free points are spent first and can't be withdrawn; unused bought points can, paid by hand from the desk. No review: an ad is `ready` when its video or picture is in; at go-live ready winners run and a winner whose ad isn't ready gets every point back. No face detection (MediaPipe removed); the recorder keeps a microphone check. Schema: `backend/supabase/migrations/`.

Every 100 points used brings 100 more free ones, repeating: `bought_ad_reward` (migration `20261125090000_points_reward.sql`) pays when a result turns `live`, so a refunded win earns nothing; each hundred pays once (`bought_ad_rewards`) and sends a `reward` notice, which the page celebrates. The local simulation does the same at settle (`rewardUsed` in `public/js/auction.js`).

## History

- Bought began as a separate Vinext/React app (video broadcast marketplace with a magazine). On 2026-11-05 its non-UI code moved into `backend/`; on 2026-11-06 its pages were deleted (commit 9b937f1) and the newspaper repo (Bt-Newspaper) was merged into this one with its history. The old app is in git history before 9b937f1 if anything needs looking up.
- Bt-Newspaper on GitHub is the newspaper's old repo; this repo replaces it.

## Planned: engagement stats and badges (requested, not built)

Measure how long readers spend on each story and show LinkedIn-style signals ("Most viewed", impression counts): impression (card >=50% visible for >=1 s), dwell seconds, video watch seconds. Needs a small collector endpoint plus SQLite and a nightly stage that turns counts into badges. Anonymous random id, no personal data; counts show only once a story has enough views.

## Explainer videos (2026-11-15, videos and desk page removed 2026-12-30)

The owner removed the Explainers page and every per-story video. `pipeline/story_videos.py` deletes the files once, from R2 and the server, and takes them off the
old issue pages; `funnel_video_count: 0` keeps new ones from being made. The library code stays because the editorial briefing uses it. What follows is history.

The old video system (a still picture plus headline plus voice in 20 reel themes, `prime_render.cjs`, and the older presenter/avatar videos) was deleted. Every story video is now an explainer drawn by code: `pipeline/explainer/` (README there). The library is built once and reused: 44 drawings with named parts, 18 scene templates with real 9:16 and 16:9 layouts, the 20 approved themes as data, and traced line portraits (`python -m pipeline explainer portrait add`). The only AI is one Claude Haiku Batch API call per story (the scene plan, ids limited to the library) and the local Kokoro voice. Code checks every quote, number, date and name against the sources before rendering; a plan that fails twice waits on the desk (`/admin/explainers`) with no video. Rendering is deterministic (every animation set to the frame's time), runs at the lowest priority and waits out the reader hours. Tests: `pipeline/tests/test_explainer.py`.

## Social posting and what works (2026-12-05)

`pipeline/social/` plans the live issue's posts (one "today's issue" post plus the video stories, headline/dek as published, four text styles tried on purpose),
posts them on Bluesky, Telegram, Discord, X and LinkedIn, reads each post's numbers at 1 h, 6 h, 1 d, 3 d, 7 d, and learns which styles, sections, hours and
headline shapes do better than a typical post on the same network (`learn.py`, plain statistics; lifts shrunk toward 1.0). The composer reads those lifts to
order stories and pick styles; 25% of choices explore. Desk page **Social** (`/admin/social`): the Start/Stop posting switch (default OFF), key status per
network, every post with its numbers and clicks, what works, the same in words to paste to the editor's AI, caps and slot times.

Every post links to `/go/<token>` (Caddy sends `/go/*` to Python): it counts people and link-preview robots apart, then redirects to the story's `/s/<uid>/`
share page. Keys (names from `~/bought-gtm-keys`): `CONNECT_BLUESKY_HANDLE`, `CONNECT_BLUESKY_APP_PASSWORD`, `CONNECT_TELEGRAM_BOT_TOKEN`, `CONNECT_TELEGRAM_CHANNEL`,
`CONNECT_DISCORD_WEBHOOK_URL`, `BOUGHT_X_ACCESS_TOKEN` (OAuth 2 user token, tweet.write), `BOUGHT_LINKEDIN_ACCESS_TOKEN` + `BOUGHT_LINKEDIN_AUTHOR` (urn:li:person:...).
No key: the network's posts stay "planned". Numbers: X gives views; Bluesky likes/reposts/replies; LinkedIn likes/comments; Telegram and Discord none (clicks only).
Automated tests use fake requests. See the dated publishing checks below for live results.
CLI: `python -m pipeline social plan|post|metrics|learn|status`. Tests: `pipeline/tests/test_social.py`.

### Twelve networks and how they connect (2026-12-05, later)

Networks: Discord, Bluesky, X, YouTube, Pinterest, LinkedIn, Instagram, Threads, Facebook Page, Reddit, TikTok, Snapchat. Telegram is deferred (adapter kept, not
registered or shown). Code: `pipeline/social/` (`platforms.py` adapters, `oauth.py` sign-in, `accounts.py` token store in the desk db, `session.py` token refresh,
`status.py` desk cards, `media.py`). Sign-in starts from the private desk (Social page, Connect), the network sends the owner back to
`https://bought.media/oauth/<login>/callback` (public, Caddy `/oauth/*`; needs a one-use state issued in the last 15 minutes). Logins: x, linkedin, youtube,
pinterest, meta (Facebook Page), instagram (Unified Login), threads, reddit, tiktok. App keys (server settings file): `BOUGHT_X_CLIENT_ID/SECRET`,
`BOUGHT_LINKEDIN_CLIENT_ID/SECRET`, `BOUGHT_GOOGLE_CLIENT_ID/SECRET`, `BOUGHT_PINTEREST_APP_ID/SECRET`, `BOUGHT_META_APP_ID/SECRET`, `BOUGHT_THREADS_APP_ID/SECRET`,
`BOUGHT_REDDIT_CLIENT_ID/SECRET`, `BOUGHT_TIKTOK_CLIENT_KEY/SECRET`; plain: `CONNECT_BLUESKY_HANDLE/APP_PASSWORD`, `CONNECT_DISCORD_WEBHOOK_URL`; X and LinkedIn also accept a
pasted token (`BOUGHT_X_ACCESS_TOKEN`, `BOUGHT_LINKEDIN_ACCESS_TOKEN` + `BOUGHT_LINKEDIN_AUTHOR`). Tokens refresh by themselves for X, YouTube, Pinterest, Threads, Reddit and TikTok.
The desk warns 10 days before a sign-in that needs manual renewal expires, including LinkedIn's 60-day grant. Check Facebook and Instagram separately. The desk "Test" button and `python -m pipeline social check --platform x`
only read who the account is and post nothing. Films: 9:16 for YouTube, Instagram, TikTok, Threads, Pinterest (picture), Snapchat; 16:9 for the rest. Snapchat has no
posting API: posts are prepared, someone posts them by hand and clicks Mark as posted. TikTok posts are private until audited; YouTube uploads from an unverified project may be forced
private; Pinterest trial pins are visible to the owner only; X is paid per post.

### Independent Meta publishing logins (2026-12-30)

The Facebook-only configuration uses `BOUGHT_META_FACEBOOK_CONFIG_ID` and
`BOUGHT_META_FACEBOOK_PAGE_ID`. Instagram Unified Login shares the Meta app
credentials, with its own `BOUGHT_META_INSTAGRAM_CONFIG_ID` and
`BOUGHT_INSTAGRAM_USERNAME`. Keep each configuration's redirect registered
at `https://bought.media/oauth/meta/callback` and
`https://bought.media/oauth/instagram/callback`, respectively. The Instagram
system user selects the assigned professional account by username. Facebook
and Instagram reconnections preserve each other's account records.

Threads uses its own `BOUGHT_THREADS_APP_ID`, `BOUGHT_THREADS_APP_SECRET` and
`BOUGHT_THREADS_USERNAME` with `https://bought.media/oauth/threads/callback`.
The social worker refreshes the long-lived Threads token before expiry.
Use the private desk to reconnect a revoked grant. Check the platform's media
and the recorded post ID before retrying any ambiguous publishing attempt.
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
- **Mailing list file**: the top of `/admin/readers` downloads `subscribers.csv` and `send-log.csv` and imports them back (`pipeline/subscriber_file.py`: add-only, never undoes an unsubscribe/bounce/complaint,
  keeps tokens so old unsubscribe links work, the send log import stops an old issue being mailed again, formula-looking cells are marked with a leading `'` that import strips).
- **Keep a copy** (dashboard): one zip with every SQLite database, the Supabase files above, the issues; import with undo.
- **Nightly** `deploy/backup.py` into `/srv/bought/backups` (14 kept): same disk as the server, so it does not survive losing the VPS. Off-server copy NOT done yet (needs a private bucket).
- Never in a backup: keys (`/etc/bought/bought.env`, `backend/.env`), the desk password, and the delete password for Readers
  (`pipeline/data/delete_password.txt`, a salted hash; delete that file on the server to choose a new one).

### Morning email (2026-12-05)

Sending: `pipeline/mailer.py` over SMTP. 2026-12-09: using Resend for now (~100 transactional mails a day; SES is still under consideration): `BOUGHT_SMTP_HOST=smtp.resend.com`, `PORT=587`, `USER=resend`, `PASS=<Resend API key>`. The owner chose `BOUGHT_SMTP_FROM="Bought. <daily@bought.media>"`; use it only after `bought.media` is verified in Resend (the key lives only in /etc/bought/bought.env, never in git). Tested from onboarding@resend.dev to the owner. Amazon SES notes (mail.bought.media sub-domain, Easy DKIM, custom MAIL FROM, DMARC) apply if we switch back. Settings: `BOUGHT_SMTP_HOST/PORT/USER/PASS/FROM`.
Signup is immediate (2026-12-10); former pending readers are activated on startup. Blocklisted, bounced and complained addresses cannot subscribe. One-click unsubscribe and one email per reader per issue (email_log) remain. Bounces and complaints: SES -> SNS topic ->
`POST /api/mail-events/<BOUGHT_SES_WEBHOOK_SECRET>`. Set `BOUGHT_SES_TOPIC_ARN` to the exact SNS topic before subscribing it. Bought verifies each SNS signature against a certificate fetched over HTTPS from that region's SNS host before confirming a subscription or suppressing a reader. Keep the SES path secret separate from `BOUGHT_MAIL_WEBHOOK_SECRET`, which is the Resend Svix signing secret used at `/api/mail-events`. Hard bounces and complaints become status bounced / complained and are never mailed or re-subscribed.
New SES accounts are in a sandbox until production access is granted (owner requests it). A postal address for the footer (`mail_address` desk setting) is still needed by law. Newsletter design stays in Python
(no React Email: it would add a Node build step for no gain).
