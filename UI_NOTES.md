# Bought. Daily — UI notes

## Neutral account placeholder — 18 December 2026

Use a generic outlined account icon in the header, with no avatar photograph
and no signed-in indicator, regardless of saved or real account state. A click
opens Account / Coming soon, without sign-in, wallet, bids or advertising text.

## Approved compressed playback — 18 December 2026

All three videos use the approved 1080p H.264 settings for web playback. Original
2K masters remain at their existing URLs. Four-second small previews warm all
three cards; only the center preview plays until the reader presses play/sound.
Promote to the full compressed file on that action and keep buffers on switches.
Non-lead article images use low fetch priority to reduce competition with playback.
The newspaper stories, statistics, audio, dates, numbering and footer remain.
`pipeline.video_delivery` prepares assets atomically and is called by the review
publisher so new papers get the same treatment. This supersedes the review hold.

## One-video compression review — 18 December 2026

The separate /labs/video-compression-20261218/ page compares the existing
Technology & Geopolitics film with optimized 2K, 1080p and 720p MP4 copies.
Files load only on Play or an explicit matching-frame inspection. Display
actual file sizes, first-play startup timing, buffered seconds and rebuffer
counts. The source export, newspaper JSON, carousel and footer stay intact
during this review; no production compression rollout has been selected yet.
`python -m pipeline.video_comparison` builds the copies and writes the metadata
last, after checking duration and size. All files use fast-start MP4 layout.

## Mandatory article explanations and complete paper — 16 December 2026

Every public issue contains at least 50 distinct articles; no preview bypass.
Every reader shows labeled What happened and Why it matters blocks immediately
below the source image, before gist and longer detail. Text-only stories put
the same blocks after the byline. Both contain source-backed editorial text;
new publication is blocked if either is missing. Preserve the default footer
and statistics. The accepted three videos may cover a subset of the paper.

## Footer preservation — 16 December 2026

Keep the complete How this issue was made footer: items read, duplicates,
filtered items, on-brief items, published stories and videos. Review editions
must carry a recorded, attributed intake snapshot when available. Distinguish
the underlying source pool from this preview's actual published/video counts.
Missing statistics must show an explicit unavailable state, never erase the
whole footer. Preserve reading marks, the all-read state and existing footer
links while changing unrelated UI. Advertising remains dormant.

`public/` is the final front end: the newspaper (Today), the audio edition (Listen), the advertiser auction (Advertise) and an in-app build spec (For developers, `#spec`). Stories, video, audio, translations and the archive come from the funnel (`pipeline/funnel/README.md`); the rest is simulated in the browser until there are services behind it. Keep this UI.

## Watch the news — 16 December 2026

The three-video carousel is one inline section after five distinct newspaper
stories, with more news below it. Watch the news scrolls to that section; there
is no separate Watch screen. Home is the newspaper. Desktop and mobile navigation contain Watch the news and
Listen; Bought's wordmark returns home. Advertising stays inactive and has no
navigation, footer link, label or icon; the retained direct route is Coming soon.
All three issue videos live together in the inline carousel: central portrait player, angled
source-poster side cards, subtle themed backdrop, arrows, icon dots, swipes and
end-of-video advance only after sound is enabled. Muted autoplay loops the same
video. A centered pulsing speaker icon restarts it from zero with sound; video
taps then pause/resume in place. No BRIEF labels or progress/time controller.
Only the selected visible video loads an MP4; side cards retain posters.
Leaving the page or opening a story stops playback. Story-list thumbnails and
return-to-list behavior are preserved. Both public/index.html and the server-
rendered web/pages/index.tsx must match; update compressed/versioned assets too.

## Run it

Shot story lists include a small original source-image thumbnail immediately
after the serial number. Keep the existing text line-height and row padding;
the thumbnail fits inside the existing row. Omit it for text-only stories or
failed source hotlinks. This is a reader UI change, not a video revision.

Opening an article from a Shot's story list remembers that list and its scroll
position. Back to stories, Escape and the reader backdrop return there and
restore focus to the chosen story. Explicit navigation to another view clears
that return context; ordinary newspaper articles keep their normal Close action.

From the project root: `~/.cache/bought/funnel-venv/bin/python -m pipeline serve --port 8000` (it supports the Range requests video seeking needs, and runs `/admin`). No build step, no dependencies. Fonts are self-hosted in `fonts/` (the same files Google Fonts served), with system fallbacks; `fonts/fonts.css?v=` is the link to bump if they change.

Deep links: `#paper`, `#radio`, `#advertise`, `#spec`. In production add `#paper/p3` for a page.

## Files

| File | What it holds |
| --- | --- |
| `index.html` | App shell: app bar, the four views, tab bar, reader, sheet, overlay, toasts |
| `styles.css` | Design tokens (day and night), type system, every component, motion |
| `js/data.stories.js` | Sections and the empty lists an issue fills |
| `js/issue.js` | Loads `issues/index.json` and `issues/<date>/issue.json`, language switching |
| `js/data.template.js` | The fixed newspaper template, weekday themes, the 6 + 8 ad spots, reserves, auction rules, lifecycle, FAQ |
| `js/core.js` | Helpers, IST clock, day/night, router, app shell, scroll motion, toasts, soft fade-in (`Fade`), sheet |
| `js/media.js` | Story video (the funnel's files), broadcast ads (person + generated thumbnail), overlay player |
| `js/paper.js` | Renders the issue, ad slots, classifieds, polls, reactions, reader, and `Pager` (which section is on screen, the section colour, jumping to a section or ad spot) |
| `js/discuss.js` | Discussions: threads under every story and today's open thread on page 8. Nested replies, votes, Best/Top/New, collapse, reply, edit, delete, report, "Most discussed" on the front page |
| `js/radio.js` | Listen view and mini player, playing the funnel's episode |
| `js/auction.js` | Auction engine: minimums, auto-raise, soft close, holds, settlement, reports. **Every function here becomes a server operation.** |
| `js/advertise.js` | Advertise view: issue picker, template map, spot detail, bid flow, My bids, rules, invoice, report |
| `js/spec.js` | The `#spec` page: template, spots, rules, states, jobs, edge cases, data model, API, tokens, stack |
| `js/live.js` | Connects Advertise to `backend/` when it has keys: market, sign-in, bids, upload, wallet, winning ads |
| `js/live/` | Built browser bundle from `backend/client/` (ad video upload to R2 and playback, Supabase sign-in, recording aids). Do not edit by hand |
| `js/main.js` | Boot and global events |

## Today: one continuous paper

Today is eight sections in a fixed order (`PAGES` in `js/data.template.js`): 1 Front, 2–7 one section each, 8 the issue discussion, subscription, reading-completion status, newsroom statistics and footer. Clips now live in the single inline Watch carousel after five articles; classifieds and all advertising navigation remain dormant. It reads as one continuous paper on a darker desk. As you scroll into a section, the paper and the desk fade (about 1.1 s) to a light wash of that section's colour (`--sec`, set by `Pager.spy`; `--tint` is 7% by day, 9% at night). Each section opens with a running head and a large section title.

There are no page-turn animations anywhere. The numbered strip under the app bar follows the section on screen and jumps with a smooth scroll (‹ › and ← → do the same). Views, Advertise tabs and the next story in the reader fade in (`Fade.in` in `js/core.js`). With reduced motion, jumps are instant and nothing fades.

## Issues and the archive

The masthead's top-right control steps to the previous or next issue (‹ ›) and opens the archive calendar (this week's issues as quick picks, then a month grid with each day's edition colour). Reading an older issue shows a "From the archive" bar with a link back to today. Only dates the funnel has published can be opened; `Issue.go(date)` loads `issues/<date>/issue.json`.

## Advertiser links

Every display ad carries small links to the advertiser's website (required), a social profile (LinkedIn, X, Instagram, YouTube and so on; optional) and an email address (optional). They're collected in the ad step of the bid flow, checked (a bare `yourcompany.com` is accepted and saved as `https://…`), previewed, listed on the review step, and shown on the ad as chips; on phones the top banner shows them as icons. Links open in a new tab with `rel="noopener sponsored"`; email opens the mail app. Helpers: `adLinks`, `normUrl`, `hostOf`, `socialName` in `js/media.js`.

## Points for advertisers

Advertisers bid in points. Every new advertiser gets 100 free points, and every 100 points used on ads that ran brings 100 more free, announced beside the wallet with falling party emoji (`Reward` in `js/advertise.js`); more cost $1 each (plus 18% GST in India), bought by UPI or card from the wallet chip on Advertise or inline at the review step. Every spot starts at 1 point and rises 1 point at a time. A live bid sets aside its maximum; being outbid frees those points at once; at close the winners' points are spent, free ones first, and a receipt is issued. A bid that free points can't cover is refused with the exact shortfall and one-tap buys. Only unused bought points can be withdrawn (`withdrawable`). Amounts are shown with `pts()` in `js/core.js`; `usd()` is only for real money. Engine: `availCredits`, `heldTotal`, `addCredits`, `withdrawCredits` and the check at the top of `placeBid` in `js/auction.js`; UI: `Wallet` and `walletBox` in `js/advertise.js`.

## How this issue was made

A quiet strip above the back-page footer shows the funnel's real counts for the issue: items read, duplicates removed, filtered out, on brief, published and videos, with a small read → unique → on brief → published funnel (`stats` in `issue.json`).

## Screen sizes

Tested at phone (390), iPad portrait (820), iPad landscape (1180), laptop (1440) and desktop (1920). The column is 1,120 px, widening to 1,280 px from 1,600 px. Layout rules live in the "RESPONSIVE PASS" block at the end of `styles.css`:

- **Phone (≤600):** one column; the top three become compact rows with a square thumbnail; the masthead date shortens to fit one line; short poll answers sit side by side.
- **iPad portrait (601–860):** the lead story and feature packages stay side by side; the top three sit in three columns.
- **iPad landscape, laptop, desktop:** full six-column grid. Listen puts the player beside the lineup, and Advertise puts its key numbers beside the pitch.
- **No dead space:** text-only stories show a short gist (and, from 1,025 px, "Why it matters") so they match the video stories beside them. Where a gap remains, `Paper.balance()` moves the section's "In brief" list into that column; it reruns on resize and after fonts load.

## Discussions

Every story has a discussion thread, and page 8 carries **Today's open thread** for the whole issue. These contain only comments the reader actually writes, saved in their browser; they are not a shared server discussion. No seeded comments, invented staff replies or delayed fake replies are used. The optional display name is remembered; the default is Reader plus four characters. Threads support replies, votes, sorting and editing/deleting one's own comments. The real composer and empty state remain visible even while the advertising backend is dormant. Most discussed stays hidden until real comments exist.

## Watch discovery — 18 December 2026

The carousel stays inline between newspaper stories. There is no Watch the news navigation tab on desktop or phone; readers find the videos while scrolling. Listen remains available.

## Watch touch navigation — 16 December 2026

Horizontal finger swipes work across the active video, sound icon and side previews, with one selection per gesture. Vertical gestures scroll the newspaper. Normal sound, pause/resume and preview taps retain their behavior. Event handlers belong to each rendered carousel, preventing duplicate transitions after edition/theme refreshes. Only the active visible MP4 loads; statistics, articles, audio and accepted exports remain unchanged. On 17 December, touch navigation was refined to track the finger continuously, interpolate card tilt/scale and ease into the selected position on release. Short drags return to center; quick flicks can advance. The rear preview wraps while faded at the edge. Reduced motion skips the release animation.

## The auction in one paragraph

Each issue has 6 display spots and 8 classified lines, in fixed template positions. Every display spot takes a video (recorded in the browser or on the phone camera, or uploaded; anything over 60 seconds is cut at 60 s and the advertiser picks which minute runs) or an image; classifieds are text only. Bidding for an issue opens 7 days ahead at 11:30 IST and closes at 11:15 IST on the issue day (05:45 UTC); a bid in a spot's last 5 minutes extends that spot by 5 minutes, hard stop 11:20 IST. The issue goes live at 11:30 IST (06:00 UTC). There is no ad review. The highest bid wins each display spot (ties go to the earlier bid); the 8 highest classified bids run, ordered by bid. Auto-raise bids for you up to a hidden maximum. A hold for the maximum plus tax is placed at bid time (2 days before close for far-out issues); at close, winners are charged the winning price and every other hold is released. Ads are reviewed within 2 hours and always before 04:00 IST; unfixed ads by 05:00 forfeit to the runner-up. Full rules and edge cases: `#spec`.

## What's simulated

The auction, wallet, ad upload and delivery reports below stay simulated only until `backend/.env` has its keys (`backend/README.md`). Then `js/live.js` mirrors the server into `AU`, the prototype controls and rival bidders turn off, and the bid sheet gains a Sign in step (Continue with Google, or a code by email; `auth/done.html` is where Google's window lands) and the code step. Live, an ad spot nobody won stays empty, or shows Bought's own ad if `HOUSE_ADS` in `js/data.template.js` has one for it; the sample advertisers appear only in the local simulation and as format examples on the Advertise page. Comments and votes are sample data either way.


Rival bidders, the clock ("Prototype controls" fast-forward and close), payments, delivery reports, comments and their counts, and poll and reaction counts. Advertisers are fictional. Stories, videos, audio and translations are real.

## Production checklist

- Auction service: per-auction row lock on every bid, server timestamps, websocket events (`bid`, `auto_raise`, `outbid`, `extended`, `closed`, `settled`, `live`).
- Scheduled jobs: open D−7, close watch from 11:10 IST, settle on each spot's close, 11:30 IST publish, D+1 reports.
- Payments: authorise-then-capture (UPI one-time mandate or card authorisation in India; manual-capture card payments elsewhere). Check hold expiry rules with your provider.
- Advertiser video: managed upload and transcoding; render thumbnail text server-side over a frame.
- Accounts: sign in with an email code, Google or Facebook; a new account gives only a name and a role, and gets 100 free points with a welcome. No payment details at sign-in.
- Engagement: one vote and one reaction per reader, rate-limited.
- Accessibility: keep the keyboard paths (Esc closes, arrows move between stories in the reader), focus return, and reduced-motion handling.

## Country beside the newsletter email

The invitation to subscribe (`Invite` in `js/main.js`, the owner, 1 January 2027): three seconds after the paper opens, a browser that has not subscribed gets one small card (a sheet from the bottom on a phone) with the email field. It closes by its cross, a click beside it or Esc and then stays away for a week; after a subscription, from it or from the box below, it never shows again. Both are remembered in the browser only (`bought.invite`, `bought.subscribed`), never on the server. It does not appear over a story, a film, another view or a private preview, and it does not take the keyboard. Check it with `node web/tests/subscribe-invite.mjs <url>`.

A small pill between the email field and Subscribe shows the reader's country (flag and code) and is a drop-down: a real `<select id="country">` sits invisibly over the pill, so phone and desktop pickers, typing to jump and the keyboard work. The guess comes from `GET api/geo` (the IP address looked up in `pipeline/geo.py`, on our own machine), else the browser's time zone (so local testing, where the address is 127.0.0.1, still shows the right country); the reader can change it. `Country` in `js/main.js`; the country is sent with the email and kept in `subscribers.country` (shown in the desk's Email page). The markup is also in `web/pages/index.tsx` (the Next.js page, which needs `npm --prefix web run build`). The list is made by `python -m pipeline.geo update`.


## Full article detail

Readable articles have their own dek, gist, paragraphs and context. Never reuse
short video narration as the article body. The 15-story builder rejects article
inputs without two paragraphs and substantive detail, and Listen reads the
complete article text. Revisions preserve date, issue number and first publication
time, with a new audio URL and update time; existing media links remain usable.
