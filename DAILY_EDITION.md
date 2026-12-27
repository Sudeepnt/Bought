## Admin sign-in — owner correction, 27 December 2026

The owner explicitly removed the authenticator-code requirement. Live Admin
uses the existing password with secure sessions, HTTPS, same-origin checks and
login throttling. BOUGHT_ADMIN_AUTH_MODE=password records the choice;
BOUGHT_ADMIN_TOTP is empty. Deployment must preserve this opt-out instead of
silently generating a new authenticator secret. No passkey has been enrolled.
This supersedes older mandatory password-plus-TOTP instructions. Keep Admin
and recipient lists private behind the password; do not expose them publicly.

## Three roundup categories — owner clarification, effective 28 December 2026

Leave the December 27 newspaper and all its videos unchanged. The owner meant
three VIDEO categories, not eight new newspaper categories. Retain the existing
newspaper sections. This supersedes the abandoned eight-category proposal.

1. Technology & Geopolitics: a majority of the ten stories must concern evidenced
   technology-related state actions, international relations, export controls,
   sanctions, cross-border policy or state-linked security activity. Lead with
   these stories. General war news without a technology connection, routine AI
   failures, sandbox incidents, memory experiments and ethics essays do not fit.
2. Technology & Launches: a majority must be actual recent product/model/tool/
   device releases or substantial new product capabilities. Name who launched
   what, what changed and availability; prefer genuine product-demo footage.
   Tutorials, opinion pieces and old-product explainers are not launches.
3. Business & Founders: company/founder developments such as funding, deals,
   acquisitions, revenue, pricing, business models, startup growth and decisions.
   Explain the business consequence. Generic coding/productivity tutorials do
   not qualify merely because they name a company.

Classify before choosing/ranking the video stories. Keep genuine geopolitical
and launch developments first in their respective films. Select the 30 video
stories with category relevance as an eligibility condition, not by forcing
arbitrary globally high-ranked stories into unsuitable buckets. Preserve the
frozen IDs/order once finalized; flag inadequate category coverage before
rendering and obtain a proper corrected handoff rather than padding a film.
The newly reported development must be within the last 24 hours; earlier news
is clearly identified context. Three films still have ten stories each and at
least five genuine source-footage stories. Record source-backed selection
reasons for all 30 stories; the publisher checks this review from December 28.

## Fixed-section completeness — owner correction, 27 December 2026

Never release an empty or underfilled fixed section. The Day in numbers shelf
requires five real figures linked to five distinct articles, extracted from
headlines or full article text with their factual context. Three front-page
briefs and content in every standard news category are mandatory. The public
publisher and daily release validators enforce these checks from December 27.
Verify rendered sections before release, alongside reader/media/footer checks.

## VPS voice memory — operational finding, 27 December 2026

The current VPS has two vCPUs and 8 GB RAM. Run at most one cached Nano
voice-model process while full Listen is generating. On December 27, two Nano
workers plus Listen caused an actual OOM kill. Preserve the surviving process
and all completed WAV files; wait for it to exit, then resume only the missing
files with the same selected voice and reference. Do not restart live work,
substitute a voice, or treat an observation timeout as a failed synthesis job.
Record the actual failure and recovery stage in the private preparation state.

## Original-source review blockers

The editorial worker records unresolved source-date or source-quality failures
in the dated private `editorial-source-review.json`, bound to the exact frozen
IDs/order. When `publication_blocked` is true, preparation reports
`blocked_source_review` in Admin and does not assemble or stage the newspaper.
Preserve the frozen list, intake snapshot, public edition and send history.
A replacement proposal is private and does not authorize a new frozen ranking.
After an approved correction, save a new completed review before resuming.

## Remote Admin — owner authorization, 26 December 2026

Expose authenticated Admin at https://bought.media/admin/ through the VPS HTTPS
proxy, with the existing password and authenticator code, secure cookies,
same-origin request checks, login throttling and host allowlist. The Admin
backend stays bound to loopback. Email/subscriber lists remain behind login;
never expose them as public files or put credentials in links. This replaces
the earlier tunnel-only access requirement. Owner requests /admin/email for
the subscriber and per-edition delivery lists from any device.

## Footer totals — owner correction, 26 December 2026

The main footer shows Bought's totals so far, read from the current stored
news database and indexed public archive, with an update timestamp. Count
published articles once by stable article ID; count one video report per
legacy article, plus distinct issue roundups. Do not count aspect ratios,
playback renditions, previews or private studies as extra video reports.
Retain the original edition's saved intake snapshot and its own article/video
counts separately. Current pool status buckets are not lifetime filtering
events, and remaining stored items are not a count of articles ever approved.
Never sum cumulative intake snapshots or substitute one edition's 50/3 as
the all-time published/video totals. Missing data stays unavailable.

## Social distribution authorized — 26 December 2026

The owner now authorizes daily distribution of the three published roundup
videos on connected social accounts and an owned Discord community. This
supersedes earlier no-social-post instructions for complete normal daily issues.
Never post private reviews or invent connected accounts / successful sends.
Plan exactly the three films, not per-story videos, with same-origin delivery
files and links to each dated briefing. Default slots: 15, 120 and 270 minutes
after publication. Use the server social scheduler and keep post history and
deduplication. Missing account credentials, platform limits, paid X approval,
Snapchat partner approval and community moderator access remain explicit blockers.
Current 3+ minute films are ordinary YouTube vertical uploads, not Shorts.
Discord bot setup needs an owner-supplied bot token and server ID in private
Admin > Social; it provisions channels and authentic bot welcome/rules posts.
Human moderators remain required. A webhook alone does not run a community.
As of 27 December, X, LinkedIn and Pinterest also use native video uploads in
Bought's adapter; Reddit still shares a link. Snapchat's Public Profile API can
post Spotlights for approved partners, but Bought has no approved app or connected
profile, so its existing queue remains manual until that integration is completed.

## Reliability requirements — owner correction, 26 December 2026

Collection starts on the VPS at 18:00 UTC; retries run every ten minutes.
The existing Codex editorial/video automation retries hourly at :45 local time,
consuming the frozen handoff and resuming live jobs rather than restarting them.
It requires the Mac awake with Codex running; this is still a dependency for
video production, not a server-owned AI executor. Complete by 03:00 UTC and
release at 06:00 UTC. Never call an unfinished edition ready or hide lateness.

Require 50 distinct current source-backed articles before daily video preparation
or newspaper assembly, as well as at publication. Small explicitly private media
studies may set `private_review: true`; they remain ineligible for daily release.
Daily assembly and release compare newsroom counts with the software's saved
intake snapshot, rather than trusting counts authored in an editorial plan.
The footer distinguishes cumulative stored items/source names from the latest
recorded scrape run (feed attempts/failures, seen, new and skipped items).
Unknown counts remain unknown. Never fabricate or relabel cumulative counts
as today's scraping totals. Preserve reading status, statistics and footer.

Newsletter delivery at publication covers every subscribed address, with
per-issue/per-address deduplication and automatic retry. Respect unsubscribes,
blocks, bounces and spam complaints. Admin > Email lists every address's status
for a selected issue, with search and pagination, attempt time and failure reason.
"Sent" means accepted by the mail service, not proof of inbox delivery.

## Source-image delivery — owner correction, 20 December 2026

Serve verified source-image copies from the newspaper server, retaining the
original image URL, attribution and link to the original article. Publication
checks decoding and image size before keeping an image-based layout. Missing,
failed or unusable pictures become text-only stories, without an empty image
column. Do not substitute an unrelated picture. Both publication paths use
`pipeline.source_images`; grouped release includes and validates these assets.
`python -m pipeline.source_images --issue DATE` repairs existing image delivery
without republishing articles, changing statistics/media or resending email.

## Owner correction — server-owned preparation, 19 December 2026

Routine collection, filtering, ranking, freezing and context collection must
start on the VPS without this Mac, an open chat or a Codex heartbeat. AI is a
bounded editorial/paraphrasing and video-production dependency, not the clock
that starts the newspaper. The previous desktop-only handoff failed to create
the 19 December draft; both the readiness and release deadlines were missed.

`bought-prepare.timer` runs `python -m pipeline.daily_prepare run` every ten
minutes. At 18:00 UTC it begins the next day's private draft; morning/restart
passes resume today's draft. An unfinished current draft also receives retry
passes after the next evening window opens. It collects fresh sources, uses
rule-based ranking, excludes reports already public or reserved elsewhere,
checks original-page context for up to 200 ranked candidates, requires at least
50 with substantial source text, then freezes the dated list. It saves original-page
context, source-image metadata, a real source-pool statistics snapshot and
`editorial-input.json` under `pipeline/out/issues/DATE/`. Existing holds and
owner-finalized choices are respected. It never recuts an existing frozen list.

`preparation.json` and the desk error identify the actual stage and blocker.
`python -m pipeline.daily_prepare status --issue DATE` reports it. An awaiting
editorial/video stage exits with code 2, not a success/readiness claim. Source
feed timestamps are explicitly unverified until checked against original
publication dates. Thin or blocked original pages are flagged, not filled with
invented text. Do not present this software job as an autonomous AI worker:
there is currently no server editorial/video executor configured. The existing
Codex task can consume this bounded private handoff but remains a dependency
until that executor is provided; enabling this timer alone cannot finish videos.

The editorial/video worker supplies `editorial-plan.json` and its referenced
source evidence and three rendered timelines, preserving the frozen ranking.
The server then invokes the existing private newspaper/Listen assembler and
grouped readiness validator/compressor automatically. A complete valid
`grouped-public` tree is also accepted. The existing 06:00 UTC release clock
and deduplicated subscriber mail continue independently. No incomplete paper,
old reporting, skipped Listen, or missing video is allowed through. No social
posting is authorized. The default statistics and footer remain mandatory.

## Owner resumed automatic daily release and email — 18 December 2026

Resume the existing daily preparation automation for the 19 December newspaper
and subsequent daily editions. Do not create an edition or send mail during
this setup session. The first preparation is 18 December at 18:00 UTC / 23:30
India; the check/resume pass is 02:00 UTC / 07:30 India. A third pass at
06:00 UTC / 11:30 India verifies the just-due publication and email logs; it
does not select the following day as a new preparation target. Be fully ready by
03:00 UTC / 08:30 India, release at 06:00 UTC / 11:30 India, and send subscriber
email when the normal issue goes live. This replaces the old preparation hold
and no-subscriber-mail restriction for these future daily editions. Keep the
16 December reviewed edition excluded from email. No social posting is asked.

Use at least 50 distinct fresh source-backed English articles, full Listen for
every article, recorded statistics, country/economy tags, and three issue-level
ten-story videos covering the ranked top 30. At least five stories per video
show genuine source footage. Preserve the accepted themes, selected voice,
native 2K masters, source attribution, large readable subject-first headlines,
and approved 1080p compression with tiny previews. No per-story videos/Clips.

For this grouped workflow, use `edition_type: daily` in the editorial plan;
keep all stories in independently ranked order. Episode timelines carry actual
footage entries. Build the private paper with `pipeline.review_edition` into
`pipeline/out/issues/DATE/grouped-public` on the VPS (or copy that complete
private tree there). The default `pipeline.daily_release prepare --issue DATE`
detects that tree; `--grouped-root PATH` can select it explicitly. It validates
the sources, article depth, all 50 explanations, three disjoint ten-story
roundups, top-30 ranking, footage coverage and full Listen, prepares compressed
delivery, and creates the private ready manifest. No public files change then.
The release clock validates hashes and all public gates again at 06:00 UTC.
Only this normal, validated issue is authorized for subscriber email. The mail
timer retries at-publish sends every ten minutes with pre-send claims and
per-issue/per-reader deduplication. It never mails the existing review preview.

Update automation 1d88e859-a307-4414-aa5b-485eeae54308 rather than duplicating
it. Its saved hold and obsolete 5-landscape/5-Clips prompt must be replaced.
The old Desktop studio paths are currently absent: preparation must locate or
recover the reusable render/voice inputs from the repository, caches or private
server archives, rather than assuming those paths exist. An active timer is
not proof of readiness. Report a specific blocker or missed deadline truthfully;
never publish fewer than 50, omit Listen, reuse old reporting, or bypass gates.

## Mandatory owner correction — minimum 50, no public preview exception

Every public newspaper requires AT LEAST 50 distinct, current, source-backed
articles. This overrides every earlier 15-story publication exception and any
instruction to publish fewer stories. A smaller review stays private; a failed
count blocks every publishing path before public files or uploads are changed.
The default statistics and footer must accompany every edition and remain
unchanged during unrelated UI work. Every article requires explicit What
happened and Why it matters sections directly below the source image.
Complete 16 December to 50 articles, preserving the accepted three five-story
videos and voice. The remaining articles are text/source-image stories; full
Listen must cover all 50. Keep the last valid 50-story issue live while preparing
the replacement. Preserve date, issue number and the original publication
record when restoring the corrected edition. No email or social send.


## Owner content/layout correction — 16 December 2026

Expand the current 15 articles with verified detail and context. Reader article
fields are separate from short video scripts, with a content-depth gate. Refresh
the full Listen episode when readable text changes. Preserve existing video
files, date, issue number and original publication time; record a revision time.
Place the complete three-video carousel once between newspaper stories, with
Watch navigation scrolling to it. Keep phone layouts usable. This continues the
authorized main/VPS work; no subscriber or social message is authorized.

## Owner main/VPS deployment — 16 December 2026

The owner authorizes pushing the reviewed software changes to main and deploying
the 16 December 15-story preview edition on the VPS with all three existing
five-story videos and full Listen. This is a one-off reviewed preview publication;
future automatic daily release gates remain unchanged. Keep the actual date,
allocate the next public issue number from the published index, retain every
historical issue and record the missed 03:00 UTC deadline truthfully. Do not
claim this preview meets the normal ten-story footage quota or 50-story gate.
Use one Watch the news carousel, retain Listen, remove Today/Advertise navigation,
and keep advertising inactive. No subscriber or social messages are authorized.

## Owner 15-story software review — 16 December 2026

Prepare today's PRIVATE newspaper review with 15 current source-backed stories,
clear English headlines, three five-story category Shots and full Listen. Use
the project's intake, publisher data model and reusable rendering software;
limit AI to editorial selection/review and plain-English writing. Follow the
latest VIDEO_RULES.md refinement. Keep the production 50-story release gates
and existing schedule unchanged. Do not stage this small review for automatic
release, deploy unrelated changes, or repair historical live editions. Record
actual preparation time and any missed 03:00 UTC readiness deadline honestly.

## Owner preparation resumed — today's three-Shot edition, 16 December 2026

The owner now requests today's actual newspaper prepared for push and review,
using the PROJECT'S scraper/intake and three completed videos of ten stories
each. This supersedes the local colour-review-only preparation hold. Prepare
the fresh text issue, independently recorded ranking/top-30 selection, grouped
Shots and full Listen episode; retain the latest video/source-footage rules.
Inspect and resume the dated desk/server issue before creating another draft.
Show the finished newspaper and videos before push. Do not stage through the
legacy per-story 5+5 media validator or misstate a missed readiness deadline.

## Owner format update — three rotating map themes per video, 16 December 2026

Prepare the proposed daily Shots as THREE ten-story videos: 30 distinct stories
from the independently ranked top 30 of the 50 readable articles. This replaces
the earlier five-story AI/technology business exception and 25-story total.
Business & economy still covers AI/technology business reporting.

The owner confirmed that THREE selected map themes rotate BETWEEN STORIES
within EACH video. Keep the foreground identity and chosen voice consistent;
use A/B/C/A/B/C/A/B/C/A as the working ten-story sequence. The three colours
remain to be chosen from the five existing map treatments.

Each ten-story video must show genuine relevant source footage in at least FIVE
stories. Verify this separately for every video, alongside editorial importance,
source dates and credits. See the latest VIDEO_RULES.md entry. The comparison
remains local; existing release automation, historical issues and timing remain
outside this colour-review task.

## Owner selection rule — source-video coverage, 15 December 2026

For the proposed issue-level Shots, each ten-story roundup must show relevant,
authentic source footage for at least FIVE distinct stories in the finished
video. Prioritize important news with usable footage within the AI-ranked
top-30 pool; verify the clip source, date, excerpt and credit during selection.
Count stories that actually show footage, not videos linked in articles,
animated photographs, logos or the planet background. Check coverage against
the final edit and record any unresolved shortfall before calling the Shot ready.
See the latest [VIDEO_RULES.md](VIDEO_RULES.md) entry for the complete rule.

The owner highlights the current gaming/demo segment as the desired engagement.
The final planet theme is still being chosen. This updates the proposed Shots
selection/review contract; it does not rebuild archive comparisons, alter the
five-story AI/technology business group or change existing production release
automation, historical issues or the release schedule.

## Distributed Shots and inline playback — 14 December 2026

Place individual Shots after stories 6, 12 and 18, with news between them.
Play works inline in the newspaper. Read these stories opens the article list.

## Earlier newspaper placement correction — 14 December 2026

The owner now places the Shots row between the news, after about five or six
articles. Use six distinct articles before the shelf and continue news below it.
Stack the three Shots vertically, with one video tile per row.
The masthead precedes the news. Video and voice are being finalized separately.
This supersedes the earlier shelf-before-text placement instructions.

## Three-Shot mobile preview approved — 14 December 2026

The three groups are approved. Build a local newspaper preview with three
portrait Shots above the text, using the current selected voice. Prioritize the
mobile layout and show it before posting. Label archive source dates accurately.

## Theme comparison authorized — 13 December 2026

The owner subsequently requested a video for each of the ten proposed themes.
The hold is lifted for those TEN local comparison previews only, using the same
five archive stories in each. No final daily theme has been selected. Production
release, UI deployment, schedules, paid APIs and posting remain outside this task.
See the latest VIDEO_RULES.md update for the full preview scope.

## Current format brief — 13 December 2026

Select the AI-ranked top 30 from the 50 articles, then group them into three
vertical Shots of about ten stories each. Present the grouping before building
the videos. The latest VIDEO_RULES.md entry records the returning globe design,
distribution targets, and month-one voice decision. The Shots shelf precedes
the text edition. Use a source-backed country or economy tag on every article.
Keep the full Listen episode and existing readiness and release times.

## Earlier local review correction — 13 December 2026

The owner confirmed three topic groups, with FIVE AI/technology business stories
in Business & economy and ten each in AI & technology and Geopolitics & policy.
That covers 25 stories; all 50 remain readable. New video creation is paused while
the owner chooses from ten original reusable theme concepts. The previous Atlas
world map/globe and country-lighting treatment is rejected for the new videos.
See the latest VIDEO_RULES.md update. No production or schedule change is authorized.

## Local review update — 13 December 2026

The new proposed edition contract is 50 text articles plus THREE issue-level
9:16 roundups covering the ranked top 30 (ten distinct articles per video), with
all 50 articles and the full Listen episode available. See VIDEO_RULES.md for the
latest hook, repeatable Atlas globe theme, voice and Shots shelf requirements.
Grouping awaits the owner's choice before building new grouped video exports.
This is local review work: do not deploy, replace historical issues, change the
active release schedule, send email or post socially. The existing production
release checks below remain in place until this format is reviewed and integrated.
Advertising remains dormant; launch and the proposed 99/1 credit policy are pending.

# Bought daily edition — owner schedule, 6 December 2026

Production scope: prepare and publish the next real newspaper automatically.
Never advance the date on yesterday's content. Read AGENTS.md and VIDEO_RULES.md
before choosing or making any video.


## Owner rule — Listen audio is REQUIRED (10 December 2026)

Every edition must ship with its Listen audio (the whole issue read aloud,
`podcast` in issue.json). Issues 6–9 December went out silent because the
audio was never built; that must never happen again.

- `daily_release prepare` builds the audio on the VPS (local Kokoro,
  `tts_command`) before publishing. If it cannot, it prints
  **LISTEN AUDIO MISSING**, records it on the desk and does NOT stage the edition.
- The 06:00 UTC release refuses any staged edition without audio.
- `daily_release status` shows `listen_audio` and exits with code 2 and a
  **LISTEN AUDIO MISSING** banner when the audio is absent.
- On LISTEN AUDIO MISSING: stop, fix the audio (check Kokoro under
  `$BOUGHT_HOME/tts`, `out/issues/DATE/media/podcast.mp3` + `podcast.json`), run
  `prepare` again, and report it to the owner. Never bypass or hide it, and never
  call an edition ready without `listen_audio: true`.

## Owner correction — a full newspaper has at least 50 stories

From 10 December onward, preparation and release require at least **50 distinct
news stories**. Exactly five have 16:9 newspaper videos and five different
stories have 9:16 Clips. The remaining stories are ordinary source-linked news:
use a source image when available and verified, and allow text-only cards when
there is no suitable image. Listen must cover the full issue, including all 50
stories. The December 10 issue initially went live with only ten stories and
was corrected in place while preserving its date, issue number and release record.
The missing Listen audio was restored in place for December 4 and 6–9.
December 5 already had audio. Public range requests and chapter IDs were
checked for every available December 4–10 issue; each episode covers every
story in its own published issue. December 5 is an earlier 35-story preview.

## Owner update — preparation resumed 10 December 2026

The owner requested the 10 December newspaper now: scrape and assemble the
source-backed issue first, then five distinct 16:9 newspaper videos and five
different 9:16 Clips. The earlier local-only preparation hold is lifted for this
issue. Preserve the release validation and report any missed deadline truthfully;
do not release incomplete work or redate an older issue.

## Owner update — 10 December 2026

From this issue onward: **5 newspaper videos in 16:9**, **5 different Clips in
9:16**. The other five former landscape video stories remain ordinary news
with original source-image hotlinks and article links. Do not drop the stories.
Keep older editions unchanged. At the time this direction was given, only local
code changes and review were authorized; the subsequent update above resumed
preparation. The schedule below describes the normal workflow.

## Release and numbering

- Release: **06:00 UTC**, which is **11:30 India time**, every day.
- The complete edition must be checked and staged by **03:00 UTC / 08:30 India**.
- Start preparation at **18:00 UTC / 23:30 India on the previous evening**.
  A **02:00 UTC / 07:30 India** follow-up checks readiness and resumes incomplete work.
- The first public issue is **6 December 2026, No. 01**. Increment once for each
  newly published edition. Rebuilding an existing issue preserves its number.
  Earlier demo editions are labelled Preview; preserve advertising invoice IDs.
- Prepare in private. The always-on server's existing clock releases a ready
  edition at the selected time. Preparing a future issue never publishes it early.
- This uses the local Codex editor and existing local rendering/TTS, not paid
  model API calls. Preparation requires this Mac/Codex to be available. Once
  staged, release runs on the VPS independently of this Mac.

## Required editing and preparation

1. Inspect today's live and private edition before selecting the target date.
   Resume an incomplete dated edition first, including after 06:00 UTC, while
   its sources still pass the original release's freshness checks. Do not skip
   an unfinished edition merely because the release time passed. Otherwise
   target the next 06:00 UTC release (today before 06:00 UTC; tomorrow after it).
   Retain real preparation and release times on a late catch-up; never claim
   the missed readiness or release deadline was met.
2. On the VPS (`root@179.67.229.9`, `/srv/bought`), inspect desk settings,
   finalized/held issues, jobs and published issue JSON before changing anything.
   Respect a held issue and any owner-finalized story choices. If the target is
   already live or has a valid ready manifest, verify it and avoid duplicate work.
3. Fetch current configured sources with `python -m pipeline funnel intake`.
   Use the service environment `/etc/bought/bought.env`; never print secrets.
   Source collection also runs automatically every two hours outside reader hours.
4. Review about 100 candidates. Select up to 50 distinct, relevant stories with
   sufficient source evidence. Verify publication dates on original pages; a new
   Hacker News submission does not make an old story new. Prefer original reports
   and official announcements from the preceding 48 hours. Exclude satire,
   unsupported allegations, duplicates and previously published stories. Publish
   fewer text stories rather than inventing material to reach 50.
5. Write accurate paraphrased titles, summaries and useful body text, preserving
   source links, dates, names, numbers and attribution. Save source evidence.
   Freeze the editorial list in the desk and `out/issues/DATE/issue.json` plus
   `feed.json`; source intake must not move a finalized list.
6. Choose **5 newspaper stories for 16:9** and **5 DIFFERENT stories for 9:16
   Clips**. Record explicit `clip_story_ids` in the feed; no overlapping IDs.
   Render one one-minute video per assigned story, only its assigned format.
7. Reuse the approved local fast-cut workflow and meaningful scene components:
   `/Users/sudeepnt/.codex/visualizations/2026/11/28/01a222e2-7fcb-7880-b3da-b0a5e1d4b7b8/edition-15-2026-12-05/`.
   Create a new dated artifact folder, new source-backed scripts and scene data.
   Never carry over old hard-coded figures, names, images or captions. Follow all
   VIDEO_RULES.md requirements including two distinct 3D families per video,
   object-anchored labels, tight authentic source imagery, brisk voices, music,
   maps synchronized to country names and separate Clips stories.
   **From 10 December 2026 onward**, apply the latest owner update at the top of
   VIDEO_RULES.md: narration and visual pacing about 10% slower than 9 December,
   approximately 30 visual beats/minute, and more varied genuine source imagery
   (working target 30 seconds/minute). Keep videos 60 seconds; shorten scripts
   rather than normalizing the same dense narration back to the previous speed.
   Do not apply this change to the already-published 9 December edition.
8. Generate local Kokoro speech using `~/.cache/bought/tts/venv/bin/python`.
   Align captions and mix the local score with
   `/Users/sudeepnt/Desktop/bought-3d/fw/bin/python`. Use the repository's
   Playwright/Three.js/FFmpeg rendering. No paid API and no account-credential
   copying to the VPS. Save timelines, asset provenance and verification.
9. Fully decode every export; verify duration, aspect, audio/video sync, source
   evidence, credits, actual country borders and their timing, caption spelling,
   object-label positions and source-image framing. Inspect decoded frames.
   Check newspaper and Clips assignment sets are disjoint.
10. Copy the finished feed, its frozen issue and relative explainer media to
    `/srv/bought/pipeline/out/issues/DATE/`, owned by `bought:bought`. Use new
    media filenames for revised exports. Keep backups of any replaced drafts.
    On the VPS, under the existing service environment and user, run:
    `python -m pipeline.daily_release prepare --issue DATE`.
    This validates source freshness and the 10 videos, builds the Listen audio, uploads via the existing
    R2 publisher, builds a private ready-public tree, hashes it and records
    readiness in the desk. It must succeed by 03:00 UTC.
11. Check `python -m pipeline.daily_release status --issue DATE`: state ready,
    correct release_at/ready_by, deadline_met true, 5 newspaper videos, 5 Clips,
    **listen_audio true** (exit code 2 / LISTEN AUDIO MISSING means not done).
    Do not call release early and do not bypass failed checks. Resume interrupted
    work from verified assets instead of regenerating everything.
12. The `bought` systemd service's clock switches the checked files into place and
    updates the public index last at 06:00 UTC. Existing held/go-now controls still
    apply. This new preparation workflow does not send subscriber emails or
    social posts; those require the owner's separate instruction.

## Recovery and evidence

A missing or failed preparation must never be hidden by redating old content.
Report an actual failure and the specific work needed. The morning follow-up can
resume incomplete work before the three-hour readiness deadline. Preserve the
previous live edition while validation fails. A staged edition whose feed or files
change is blocked until prepared and checked again.

Preparation is not complete when scripts or speech files exist locally. Complete
the exports, delivery checks, server copy and successful `prepare` command, then
verify the server's ready manifest. If a scheduled run is interrupted, resume
verified intermediates on its next run. A missed readiness deadline is a failure
to report even when source intake and the release service are healthy. The VPS
cannot create the locally authored edition when this Mac/Codex is unavailable;
the active preparation schedule alone is not evidence that an edition is ready.

Code: `pipeline/daily_release.py`; integration: `pipeline/server.py`.
Regression tests cover private staging/release timing, corruption, rollback,
launch numbering and idempotency. Deployment rollback files live under
`/srv/bought/backups/daily-launch-20261206/before/`.

## Reusable renderer inputs and deployment notes

The latest reusable engine and examples are in the dated **2026-12-06** artifact
folder beside the older approved reference. Copy the engine files (not old story
scripts or rendered outputs) into the next dated folder. Write fresh
`stories.json`, `tts-jobs.json`, source evidence, and `edition-meta.json` with the
new issue date and an immutable media revision. Story inputs supply narration,
source image/credit, chosen scene families, `scene_labels`, verified `scene_data`
for numeric diagrams, timed `facts`, voice and assigned format. Follow the dated
folder's README for the concrete commands. Old authoring files are evidence of
that edition, not scripts to run unchanged for another date.

To run preparation on the VPS with its existing environment, use a transient
systemd unit as the `bought` user, `WorkingDirectory=/srv/bought`,
`EnvironmentFile=/etc/bought/bought.env`, and `BOUGHT_HOME=/srv/bought/models`.
The executable is `/srv/bought/.venv/bin/python -m pipeline.daily_release prepare
--issue DATE`. Inspect the unit's result and the ready manifest, not just the
successful start of the unit.

The daily Codex automation is active in this chat, named **Prepare Bought's daily
newspaper**, ID `1d88e859-a307-4414-aa5b-485eeae54308`. Update that automation
rather than creating another schedule for the same work.

When deploying modified public JavaScript, rebuild its matching `.br` and `.gz`
files and change its cache version in `public/index.html`. Caddy serves those
precompressed files to browsers. Check compressed responses against the source;
a successful uncompressed curl alone does not prove the browser received the fix.
