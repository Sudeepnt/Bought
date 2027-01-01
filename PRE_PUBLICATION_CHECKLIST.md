# Bought pre-publication checklist

Current owner rules, consolidated 27 December 2026. Latest owner corrections take precedence over historical instructions. Review every item for each dated edition. A checked item needs actual evidence; an active timer, a generated script or an editorial assertion alone is not evidence of completion.

Owner correction, 29 December: release at 08:55 Pacific/Chatham, ready three hours earlier, with intake twelve hours before release and each subscriber's email at 09:00 local. Missing source images or video do not block a source-backed story or edition: use text-only layouts and verified available visuals. Five footage stories per roundup remain a target, not a publication gate; record actual usage. Never invent footage or relax source, freshness or 50-story requirements.

## Timing and recovery

- [ ] VPS collection starts twelve hours before the Chatham release, independently of chat/Mac. Server preparation retries every five minutes; editorial/video work retries hourly.
- [ ] Fully validated and staged three hours before release; normal public release is 08:55 Pacific/Chatham. Explicit owner publish-now applies only to that edition.
- [ ] Inspect actual server issue, processes, logs and preparation state. Resume live jobs and completed files; do not restart on an observation timeout.
- [ ] Preserve holds, finalized IDs/order, existing public editions and real publication dates. No duplicate builds, old-news redating or duplicate sends.
- [ ] Record missed deadlines and specific blockers honestly in Admin. Keep the previous complete edition live while checks fail.
- [ ] Once staged, release/mail run on the VPS. Codex writes the text. Video production still requires the Mac until `python -m pipeline.production on` has succeeded on the VPS (PRODUCTION.md); do not claim otherwise. Reuse software/templates and cached local models; no unauthorized paid APIs or credential copying.

## Reporting and articles

- [ ] Compare each monetary amount, scale and currency with the original report across headlines, text, front-page figures and scripts. Keep bare `$` when the source uses `$` alone and retain explicit prefixes where given.

- [ ] At least 50 distinct, current, source-backed articles BEFORE daily video preparation/assembly AND before publication. No public preview exception; small studies stay private.
- [ ] When a source, link, date or evidence fails, skip that report and try another from the wider scraped pool; collect more candidates when needed. Correct invalid private frozen choices without asking again, record each replacement, and recheck affected media and category fit. Keep the issue private only if 50 qualifying reports still cannot be verified.
- [ ] Reject duplicate IDs, article URLs and reports, recycled previously published material, unsupported claims, inaccessible/thin evidence and promotional/off-topic filler.
- [ ] Verify publication/development dates on ORIGINAL sources. A recent aggregator submission does not make old reporting new. The new development is from the last 24 hours; label older background clearly.
- [ ] Preserve evidence, original article links, correct outlet names, source dates, attribution and limitations. Test links: no aggregator-list destinations, broken parameters or reconstructed gift-link tokens.
- [ ] Clear English subject-first headlines: name the company/person/product and explain what happened. No anonymous “we raised…” headlines or unexplained jargon.
- [ ] Substantial plain-English article detail, separate from short video narration. Include facts, useful context and limitations; no invented numbers or conclusions. Current software floor: 120 words and two body paragraphs.
- [ ] Every article has a source-backed country/economy tag.
- [ ] EVERY reader contains What happened and Why it matters immediately after the source image, or immediately after the byline if text-only, before longer detail.
- [ ] Keep allegations, opinions, vendor benchmarks, prototypes, announcements and actual availability clearly distinguished.

## Category selection and three films — effective December 28

- [ ] Exactly three issue-level vertical films, ten distinct stories each, covering the ranked top 30 once. All 50 articles remain readable. No per-story films or separate legacy Clips.
- [ ] Classify for actual category relevance BEFORE video selection/ranking. Do not force an arbitrary top 30 into inappropriate buckets; correct inadequate private frozen coverage and record the revised handoff.
- [ ] Technology & Geopolitics: mainly technology-linked state/international developments, chip/export restrictions, sanctions, cross-border policy or state-linked security reporting. These stories lead. No unrelated war filler, ordinary AI bugs, sandbox losses, memory experiments or generic ethics essays.
- [ ] Technology & Launches: mainly actual recent releases or substantial new product capabilities. State who launched what, what changed and who can use it. Launches lead; generic tutorials, opinions and old-product explainers are not launches.
- [ ] Business & Founders: concrete company/founder developments—funding, acquisitions, revenue, pricing, business models, growth and decisions—with the business consequence. Naming a company does not make a coding tutorial business news.
- [ ] Record ten ordered source-linked fit reasons per film. Software requires at least six primary-category stories in geopolitics/launches, placed before supporting technology; all business stories need concrete company developments.
- [ ] Seek genuinely relevant source footage during selection, aiming for five stories per film. If fewer usable clips exist, continue with honest text and verified available visuals; record the actual count. Logos, stills, maps, stock footage or an article merely embedding a video do not count as source footage.
- [ ] Verify footage source, date, excerpt, credit, relevance and actual screen interval. Clearly label archival/product-context footage; it is not proof of the new event.

## Video narrative, visual identity and sound

- [ ] Open with “Here's what happened in the last 24 hours…” and the correct category. Preserve the tech/geopolitics hook and category-specific equivalents; avoid generic “daily news” wording.
- [ ] Explain the situation plainly, the new development, useful related recent context, caveat and payoff/why it matters. Connect older reporting accurately within the story; no invented connections. Payoff before any ask; no routine CTA closing.
- [ ] One clear idea per screen; captions make the story understandable sound-off. Figures have source attribution and their relevant caveat.
- [ ] Use approved reusable category backgrounds: active accurate maps for tech/geopolitics and distinct approved technology/launch and business/founder worlds. Follow the accepted theme rotation. Different camera angles alone do not count as different themes.
- [ ] Keep source media prominent, restrained 3D, real motion and camera changes. No invented human presenters/characters and no copying another creator's complete theme.
- [ ] Background visibility reduced about 10%, with full-strength readable foreground. Large English headlines, named subject highlighted in a different readable colour.
- [ ] Gentle continuous zoom on still images; preserve actual footage framing and important source details. Use logos sparingly.
- [ ] Native portrait 2K exports, 1440×2560; crisp real borders/geography. Country highlights follow narration. No invented locations, routes or attack origins.
- [ ] Preserve the selected natural reference-conditioned narration voice; no silent substitution. Check pronunciation, pauses, pitch, alignment and clarity. Background sound/music must not obscure speech.
- [ ] Save dated inputs, timelines, source/voice provenance and originals. Fully decode final exports; inspect encoded frames, endings, duration, aspect, audio levels/sync, caption spelling, source framing and credits.

## Newspaper completeness and images

- [ ] Preserve the existing eight pages: Front, AI, Technology, Business, Founders, Launches, Geopolitics, Back. The abandoned eight-news-category proposal is not approved.
- [ ] No empty/underfilled fixed section. Check actual rendered content in every news section; do not invent stories to fill it.
- [ ] Front-page brief has three real linked stories. Day in numbers has FIVE real figures linked to FIVE distinct articles, with meaningful factual context; verify all five clicks.
- [ ] Retain Back-page discussion, subscription, reading/read-count status, newsroom statistics and footer. No fake comments, votes or automatic sample replies. Keep short reader names and remember a reader-entered name in their browser.
- [ ] Serve verified source-image copies from our server. Reject blurry/undersized images (under 480 px wide), logos/placeholders and unrelated substitutes.
- [ ] Missing/failed images produce a text-only layout without an empty image column. Keep credit/original source URL; source-image links open the original article.
- [ ] Keep compact source thumbnails beside serial numbers in video story lists without unnecessarily increasing row height.
- [ ] One inline three-film carousel between stories, with news before/after; compact on phones. No separate Watch navigation tab or one film per news section.
- [ ] Preserve arrows, category icon dots, angled previews and smooth finger-following swipes; vertical scrolling/taps still work.
- [ ] Ads stay dormant. No reader-facing Advertise navigation/icon/text; hidden route may remain Coming soon. No ad-platform launch without a separate instruction.
- [ ] Generic account icon, brief Coming soon snackbar; no fake face/profile or blocking account popup. Readable placeholders and controls in light/dark themes. Remove the requested API table from For developers.

## Playback and navigation

- [ ] Four-second tiny previews (under 1 MB each); autoplay only the visible active preview, muted and looping. No advance while muted. Side cards do not preload full movies.
- [ ] Full movies load on explicit play/sound/fullscreen. First sound action starts the preview at zero with audio; later pause/resume and mute toggles preserve time. Sound-on completion may advance.
- [ ] Approved fast-start 1080p H.264 playback compression (CRF23, max1800kbps, AAC96kbps), plus adaptive HLS 360/480/720/1080 and MP4 fallback. Preserve native 2K masters; verify actual sizes, segment integrity, HTTP range delivery and loading/playback.
- [ ] Stop inactive downloads, retain buffers between selections, and do not revert to preview while a full HLS source is attaching.
- [ ] No old progress/time controller, BRIEF 01/02/03 tags or Tap for sound text pill. Initial speaker icon has simple outward waves.
- [ ] Restart-from-zero control before mute. Muted/sound-on icons are distinct and the same size; toggles do not resize the control.
- [ ] Fullscreen starts playing with audio, uses black surround, and has working exit controls. Preserve the player and buffers on exit. Support iPhone fallback as well as Android/desktop.
- [ ] Fullscreen double-tap/click left/right seeks backward/forward ten seconds, with feedback and safe bounds. Single tap pauses/resumes. Preserve mute/pause state; inline swipes and buttons remain functional.
- [ ] Back from an article returns to the newspaper at the previous position or its video story list. Close, Forward and direct article links work. Back from Listen returns to the feed before exiting Bought.
- [ ] Test actual playback/decoded frames and controls in Chromium and WebKit, touch and mouse, mobile and desktop, fullscreen API and fallback. Distinguish browser emulation from physical-device verification; report unavailable browsers honestly.

## Statistics, Listen, email, Admin and social

- [ ] Footer figures come from real database/archive counts, with an update timestamp. Preserve the edition's recorded intake snapshot exactly; validate count arithmetic against stored evidence.
- [ ] Separate all-time stored/filtered/published/video totals from today's edition output and the latest scrape's attempted/failed feeds, seen/new/skipped items. Do not sum cumulative snapshots or invent missing counters.
- [ ] Count unique articles and actual reports, not aspect ratios, previews or playback renditions as extra videos. “Filtered” is a current status bucket, not lifetime filtering events.
- [ ] Full Listen audio is REQUIRED, with a valid chapter for every distinct article. Verify actual audio decoding, duration and all chapter IDs; no silent Listen tab.
- [ ] At 09:00 in each reader's time zone, normal deduplicated newsletter sending covers eligible subscribed addresses. Respect unsubscribes, suppression, bounces/complaints. Never mail old/private reviews or redate them.
- [ ] Check subject/date/last-24-hours wording, all article links, configured transport and budget before release. After release verify real per-address send states/retries; “sent” means mail-service acceptance, not guaranteed inbox delivery.
- [ ] Remote password-protected Admin works from other devices (authenticator removed by owner on December 27); Readers lists every address with its status; send-log.csv there has each issue's sends, times and failure reasons. Never publish email lists or credentials.
- [ ] After valid public release, server social worker schedules the three actual films on connected/approved platforms. Verify native uploads where supported; a link/poster is not a video upload. Do not claim unconnected/blocked/manual destinations succeeded or duplicate posts.
- [ ] Respect platform limits, X budget approval and community/moderator permissions. Discord community setup is not established by a webhook alone. Log real outcomes; never post private/unfinished/stale editions.

## Final release evidence

- [ ] Stage privately through the normal publisher; verify an ACTUAL ready manifest with intact hashes, 50+ articles, 3×10 films, honest footage records and full Listen. No bypasses or false readiness claims.
- [ ] Run the rendered-site checklist before release. After release verify public index/date/number, readers, source images/links, all three playback packages, Listen, footer and recipient states on the live VPS URL.
- [ ] Preserve history, stable article IDs/read marks, issue number on repairs, originals and rollback backups. Do not change unrelated production features or today's accepted content without instruction.
- [ ] When deploying frontend changes, update cache versions and matching Brotli/gzip assets; verify the content actually served to browsers.

## Enforcement limits that must remain explicit

- Structural software gates cover article count/duplicates, required article fields/depth, sources/freshness, saved statistics, five figures/three briefs/category presence, video chapter/ranking/footage metadata, full Listen, fit-review shape/order/majorities, media assets and release hashes.
- From the December 31 edition, check timestamped original reporting against the 24-hour window at staging and release. Earlier archives retain their original date handling. Editorial review must still distinguish a new development from a recent article discussing older events.
- Category/source/footage labels and written fit reasons are not proof of semantic relevance. Source reading and inspection of the final video remain required; software cannot establish these facts merely by counting labels.
- Semantic relevance, truthful caveats, natural voice, visual quality, exact explanation placement, player/navigation behaviour, full rendered-page completeness and physical-device results require editorial/browser/media review in addition to structural gates.
- A missed three-hours-before-release deadline is recorded and reported; the system can still publish a validated late edition. Never report the deadline as met just because publication succeeded.
- No single end-to-end automatic gate currently proves every item in this document. Do not present this checklist as evidence that all checks passed for an edition.
