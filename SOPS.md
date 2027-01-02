# Bought: standard operating procedures

An SOP (standard operating procedure) says how one operation of Bought is done the same way every day, who is responsible for it, and what happens when something goes wrong.

The server collects and checks news using rules and statistics. An editorial AI or operator reviews sources and writes the articles and scripts. Server software can produce narration, captions and videos; the January 2 edition used manually started server jobs. Fully unattended server production is not yet verified or enabled. All times are UTC.

Each SOP is marked "in use" when the system does all of it today, or "partly" with a line that says exactly what is not built.

| SOP | Operation | Status |
| --- | --- | --- |
| SOP-001 | News acquisition | in use |
| SOP-002 | News selection and rejection | in use |
| SOP-003 | News verification | partly |
| SOP-004 | Content creation and quality control | partly |
| SOP-005 | Backup news management | partly |
| SOP-006 | Newspaper publishing | in use |
| SOP-007 | Social media publishing | in use |
| SOP-008 | Newsletter distribution | in use |
| SOP-009 | KPI collection and storage | partly |
| SOP-010 | Algorithm optimization | partly |
| SOP-011 | Human intervention and failure recovery | partly |
| SOP-012 | System change management | in use |

## SOP-001 News acquisition

Status: in use

### Objective

Collect every fresh story from the approved sources, so the day's paper has a wide pool to choose from.

### Trigger

The preparation timer on the server runs every five minutes. Collecting for a paper starts 12 hours before its release time: 07:10 UTC for the 19:10 UTC release. The number of hours is set in Admin, Settings, Times.

### Responsible

The server. No AI and no person takes part in collecting. The owner decides which sources are on the list.

### Inputs

- The source list `pipeline/sources.live.yaml`: 204 sources listed, 145 switched on (1 January 2027).
- For each source: a trust level from 1 to 5, a category, and its kind (primary, newsroom, aggregator, social or tip).
- The brief `pipeline/brief.yaml`: the subjects Bought covers.
- Keys for the few sources that need one. They are kept on the server, never in the code.

### Procedure

1. The server reads every switched-on source. It obeys each site's robots.txt and waits between requests to the same site.
2. It drops an item at the door when it has no headline or a broken link, when it is older than 48 hours, when it is off the subjects that source is read for, or when the source has reached its limit for the day. Dropped items are counted but not stored.
3. It stores every other item in the news database with its source, trust level, category, time of publication and link.
4. It marks a story that repeats one already stored as a duplicate.
5. If the list of 50 cannot be fixed yet, the sources are read again once the last reading is 30 minutes old.
6. Sources marked as fast are also read between the daily passes by a light background job, while that lane is switched on.
7. It saves the counts of each run: feeds tried, feeds failed, items seen, new and dropped.

### Business rules

- Only sources on the list are read. A source was added only after its feed, its robots.txt and its terms were checked.
- At most 60 items are taken from one source in one reading.
- A source whose terms forbid this use, or could not be read, stays switched off with a note saying why.
- X is read only with the owner's own key and a spending limit.
- A social post is a signal, never a story by itself. Only the article it links to can become a story.
- Nothing stored is deleted. A story older than 48 hours is marked `expired`.

### Outputs

- New rows in the news database with the status `new`.
- The counts of the run.

### Exceptions

- A source that fails does not stop the others. The failure is recorded and Admin, Home shows which sources failed on the last reading.
- If a reading is already running, the pass waits and uses its result.
- If too few stories pass the later checks, collecting goes on at the next pass.

### When a human is needed

To add, remove or switch a source (a change to the source list, see SOP-012), and to give X a key and a spending limit. Nobody is needed for the daily collecting.

### KPIs

- Feeds tried and feeds failed in each run.
- Items seen, new and dropped in each run.
- Stories stored, and how many ended as picked, duplicate, off the subject, expired or used.

### Where results are recorded

- `news.db`, table `articles` (one row for each story, with its status and the reason).
- `desk.db`, table `runs` (one row for each reading).
- `intake-stats.json` in the paper's own folder on the server.
- Admin: Structure, Settings then Sources, and Settings then All news.

## SOP-002 News selection and rejection

Status: in use

### Objective

Choose the 50 stories of the paper and up to 15 spares from the stored pool, and keep a reason for every story that was left out.

### Trigger

Right after collecting, in the same preparation pass, when no list has been fixed for that date yet.

### Responsible

The server. The algorithm picks with rules and statistics, with no AI. The owner holds the switch "Who picks the stories" and sets the fewest stories for every category.

### Inputs

- Stored stories that are still fresh: published in the 24 hours before the release, with a direct https link to the original report.
- Each story's source trust level, freshness and trend.
- What readers did with the papers of the last 60 days, and the numbers of Bought's own social posts.
- The category sizes of the previous paper.

### Procedure

1. During collecting, a story that is off the subjects in the brief is rejected with a reason that starts with `rules:`. A repeat is rejected with `duplicate_of:` and the story it repeats.
2. Every remaining story gets today's score: the source trust level times two, plus freshness (0 to 5), plus a small trend bonus (0 to 1).
3. The algorithm adds the reader interest it expects and a little for subjects it knows nothing about yet. Both count only as far as its earlier guesses came true (SOP-010).
4. It takes the best 200 to check first, with 20 places kept for each of the six categories.
5. The original page of each of those is checked (SOP-003). If a category has too few stories that pass, up to 60 more of that category are checked.
6. It picks 65: the 50 for the paper and up to 15 spares (SOP-005). It aims for at least 4 and at most 15 stories in every category. If a category is thin that day, the best of the other stories fill the paper. A repeated source or subject counts for less, so the paper stays varied.
7. It tries the picture of each picked story. A paper story without a usable picture changes places with a spare of its own category that has one.
8. It puts the 50 in order. The first 30 are the stories of the three films, ten each. The list is then fixed for that date.

### Business rules

- The paper has 50 different stories. With fewer than 50 that pass the checks, the paper stays private and collecting goes on.
- All six categories stay in the paper: AI, Technology, Business, Founders, Launches, Geopolitics.
- Geopolitics is given at least 7 places, Business 6 and Founders 6, so that each film can be filled.
- A story that was in an earlier paper is never picked again.
- A story known only from social posts or from a tip is never picked by the rules.
- Every reader gets the same paper. There is no personal selection.
- If the algorithm fails, the server picks by the usual ranking instead, so a fault never costs a paper.

### Outputs

- The fixed list of 50 story ids, in order.
- The spares, up to 15.
- A record of what was picked, what was left out, and a short reason for each.

### Exceptions

- The algorithm is switched off, or it fails: the server picks the 50 by the usual ranking (today's score only). That paper has no spares.
- Fewer than 50 stories pass: the status says so and the next pass collects and checks again.

### When a human is needed

To switch the algorithm on or off and to change the fewest stories for every category (Admin, Settings, Times, or Structure). Nobody approves the daily list.

### KPIs

- Stories in the pool, checked, passed and picked.
- Stories rejected, by reason.
- Stories for each category in the paper.
- Spares ready.

### Where results are recorded

- `news.db`, table `articles`: columns `status` and `reject_reason`.
- `intake-selection.json` and `spares.json` in the paper's folder.
- `engine/issues/` in the server's data folder: one file for each date with the picks and the reasons.
- Admin: Structure, and Settings then All news (every stored story and what happened to it).

## SOP-003 News verification

Status: partly

Not built yet: The cross-check against fact-checkers only writes down what it finds (watching). It keeps a story out of the paper only after the owner switches it on in Admin, Settings, Algorithm. It compares headlines, so it can miss a false story and can mark a true one.

### Objective

Make sure every story in the paper is a real and current report from a known source, with enough of the original text to write from.

### Trigger

Together with the selection, on the best 200 stories first. Again when a story is replaced, when the paper is staged, and at the release.

### Responsible

The server does the page checks. The editorial writer reviews each original report before writing. The owner decides doubtful cases.

### Inputs

- The approved source list with its trust levels.
- The original page behind each story's link.
- The stories already chosen and the articles of the previous three papers.

### Procedure

1. Only stories from the approved sources reach this step. The link must lead to the original report, not to a list page of an aggregator such as Hacker News, Google News, Bluesky or Techmeme.
2. The server opens the original page. A page that does not answer is recorded as `unavailable`.
3. It counts the words of the article. Fewer than 120 words is recorded as `thin_source`.
4. It reads the time of publication from the page itself. No such time is `no_original_timestamp`. Two different times on one page is `conflicting_original_timestamps`.
5. The time must lie within the 24 hours before the release (or before now, if the paper is late). If not: `outside_original_date_window`.
6. The same link, the same headline or the same text as another story is `duplicate_report`.
7. It compares the headline and the opening with the stories already chosen and with the previous three papers. A likely repeat of the same event is `possible_repeated_event`.
8. The writer reads every report that is left, confirms what happened and when, and names any story that fails in `editorial-source-review.json`. That blocks the paper until the story is replaced (SOP-005).
9. When the paper is staged and again at the release, the server checks the recorded original dates once more.
10. Before the stories are picked, the server reads the headlines of the fact-checkers on its list (Full Fact, FactCheck.org, Lead Stories, Alt News), at most every six hours. A story whose headline says much the same as one of their verdicts of the last 30 days is marked as disputed.

### Business rules

- The time in a feed, the time of an edit, or the date of a video on the page cannot stand in for the time of publication.
- A recent post on an aggregator does not make an old report new.
- A missing picture or clip does not fail a story.
- Allegations, opinions, a vendor's own test results and announcements are written as what they are.
- No source is invented and no old report is given a new date.
- No AI judges whether a story is true. A disputed story is only written down while the check is watching, and kept out of the paper once it is switched on.

### Outputs

- The list of stories that passed.
- The count of stories that failed, by reason.
- A saved record of each page that was checked.

### Exceptions

- The result for a page is kept for 30 minutes when it failed and for 2 hours when it passed. After that the page is opened again.
- An error on one publisher's page counts against that story only.
- Fewer than 50 stories pass: the paper stays private and collecting goes on.

### When a human is needed

The page checks cannot tell whether a claim is true. They show that a known source published a full report at that time. Whether it is really a new development, and whether the claim holds, is judged by the writer and in doubt by the owner.

### KPIs

- Stories checked and stories passed.
- Stories that failed, for each reason.
- Stories the writer flagged after reading.
- Stories compared with the fact-checkers, and stories marked as disputed.

### Where results are recorded

- `candidate-check.json` and `category-check.json` in the paper's folder.
- `source-screen/` in the paper's folder: one file for each page checked.
- `editorial-source-review.json` and `ready-source-dates.json` in the paper's folder.
- Admin, Structure shows the counts.
- `verification.json` in the paper's folder, and `news.db`, tables `factchecks` and `factcheck_runs`. Admin: Settings, Algorithm, Is it real?

## SOP-004 Content creation and quality control

Status: partly

Not built yet: The production worker is built but is switched off until a full private run has passed. Recent films were rendered on the server using manually started jobs; an entirely unattended end-to-end server run is not yet established.

### Objective

Turn the 50 chosen reports into Bought's own articles, three films and the Listen audio, and prove the paper is complete before it can go online.

### Trigger

The list of 50 is fixed and the server has written `editorial-input.json`. The status is then `awaiting_editorial`.

### Responsible

The editorial AI or operator reviews sources and writes the articles and scripts. Server software produces the media, assembles the paper and runs checks. Recent server production required manually started jobs.

### Inputs

- `editorial-input.json`: the 50 stories with the text of their original reports, and the spares.
- The rules in `DAILY_EDITION.md`, `PRE_PUBLICATION_CHECKLIST.md` and `VIDEO_RULES.md`.
- The approved voice and the approved film backgrounds.

### Procedure

1. Codex reads each original report and writes the article in plain English: a headline that names who did what, then "What happened" and "Why it matters", then the detail.
2. It checks every amount, scale and currency against the original report.
3. It writes the spares in the same way and keeps them apart from the paper.
4. The editorial plan groups 30 different stories into three films: Technology and Geopolitics, Technology and Launches, Business and Founders.
5. Server media software creates the film narration, captions and rendered videos, and Listen audio with one chapter per article.
6. The editorial plan is handed in as `editorial-plan.json`. The server builds the paper from it (status `assembling`).
7. The server checks the whole paper (status `validating`): the count, the articles, the three films, Listen and the files.
8. When every check passes, the server stages the paper privately with a fingerprint of every file (status `ready`).

### Business rules

- At least 50 different, current articles, each backed by its source.
- Each article has at least 120 words and two paragraphs, and a country or economy tag.
- Exactly three films, ten different stories each. There are no films for single stories.
- No invented numbers, sources, pictures or footage. The chosen voice is never replaced by another.
- A missing picture or clip never blocks a story. The story runs as text.
- No paid AI or outside service is used without the owner's approval.
- An unfinished paper stays private.

### Outputs

- `editorial-plan.json` with the 50 articles.
- Three films and the Listen audio.
- A private, checked copy of the paper with `edition-ready.json`.

### Exceptions

- A story fails the writer's review: it is replaced (SOP-005).
- The server production worker can retry failed steps with a delay when enabled. Manual server jobs can also be restarted by an operator; the log does not always identify who restarted one.
- A check fails: the status becomes `blocked` with the reason, Admin, Home shows it, and the last complete paper stays online.
- The paper is not ready three hours before the release: the miss is recorded. A late paper can still go out once it passes every check.

### When a human is needed

An operator may need to start or repair the current server production jobs and arrange editorial review. The software checks counts, fields, files and dates. It cannot judge meaning, a natural voice or how a film looks, so reading the articles and watching the films stays a review task. No single automatic check proves every point of the checklist.

### KPIs

- Articles in the paper (50) and how many had a thin source.
- Ready on time or late, against the ready-by time three hours before the release.
- Time taken by each server stage: collecting, source checks, building and checking.

### Where results are recorded

- The paper's folder on the server: `editorial-input.json`, `editorial-plan.json`, `edition-ready.json`, `preparation.json` and `production-events.jsonl`.
- Admin, Home: the "Next paper" card and the alerts.

## SOP-005 Backup news management

Status: partly

Not built yet: There is no timed wait for a picture and no swap after the paper is online. A spare is used only before the paper goes online, after the writer has reported the failed story.

### Objective

Keep up to 15 checked spare stories ready, so that a story that fails can be replaced quickly by one of the same quality.

### Trigger

A story of the fixed 50 fails before the paper is online: its source, link, date or evidence is not good, or its picture or clip cannot be used.

### Responsible

The server picks the spares, keeps them and makes the swap. The writer (Codex) reports the failed story.

### Inputs

- `spares.json`: up to 15 spares, each with its category and whether its picture worked.
- `editorial-source-review.json`: the ids of the failed stories and the exact fixed list.

### Procedure

1. When the algorithm picks, the stories it picks beyond the 50 are the spares, up to 15: at least one for every category that has one, then more for the larger categories.
2. Pictures are tried before writing. A paper story without a usable picture changes places with a spare of its own category that has one.
3. The spares pass the same source checks and are written like the other stories. They stay out of the paper, the films, Listen, the share pages and the email.
4. The writer names a failed story in the source review and marks the paper as blocked.
5. At the next pass, within five minutes, the server replaces it. For a failed source it takes the best spare of the same category that still passes the checks, and if there is none, a story from the wider pool.
6. For a picture or clip problem it takes only a spare of the same category that has a picture. If there is none, the story stays and runs as text.
7. The new story takes the old one's place in the order. The server records both ids, the reason, whether a spare was used, and which films showed the old story.
8. Those films are made again and Listen is rebuilt. The list is reviewed again before the block is lifted.

### Business rules

- A spare replaces only a story of its own category.
- Nothing is swapped once the paper is online. A held paper and a published paper are never changed by the server.
- Fewer than 15 spares is normal and none is allowed. Spares never hold a paper back and never fill it below 50.
- Spares exist only when the algorithm picks. With the usual ranking, a failed story is replaced from the wider pool.
- A spare that was not used can be picked the next day if it is still fresh.

### Outputs

- The revised list of 50.
- A replacement record for every swap.

### Exceptions

- No spare of that category is left: a failed source is replaced from the wider pool, and a picture problem leaves the story as text.
- Fewer than 50 good stories are left in all: the paper stays private and collecting goes on.

### When a human is needed

The writer has to notice and report the failed story. The server does not find a wrong story by itself after the source checks. After a swap the list must be reviewed again.

### KPIs

- Spares ready for the paper.
- Stories replaced, and how many of them by a spare.
- Stories kept as text because no spare with a picture was left.

### Where results are recorded

- `spares.json` and `editorial-source-review.json` in the paper's folder.
- `selection-revisions/` in the paper's folder: one `replacement-record.json` for each swap.
- Admin, Structure: the spares ready and the stories replaced.

## SOP-006 Newspaper publishing

Status: in use

### Objective

Put the checked paper online at the set time, all at once, and never show an unfinished paper.

### Trigger

The release time: 19:10 UTC every day. It is set in Admin, Settings, Times. The site server looks at the clock and releases a paper whose status is `ready`.

### Responsible

The server. Nobody presses a button.

### Inputs

- `edition-ready.json`: the list of the paper's files with a fingerprint of each.
- The private, checked copy of the paper.
- The recorded original dates of the 50 stories.

### Procedure

1. The paper should be ready three hours before the release: 16:10 UTC.
2. At the release time the server checks again: the paper is the one that was checked, no file has changed, there are at least 50 different stories and three films of ten, every article has "What happened" and "Why it matters", every story's original date is still within 24 hours, and Listen is complete.
3. It copies the files to the public site. Each file is switched in one step, and the files it replaces are saved first.
4. It gives the paper its issue number and adds it to the list of papers.
5. It marks the paper as live with the time. That starts the social posts (SOP-007) and the newsletter (SOP-008).

### Business rules

- A file that changed after the checks stops the release.
- The automatic release never overwrites a paper that is already public.
- The last complete paper stays online while a new one fails its checks.
- A paper marked as held is not released.
- Nothing is swapped after the paper is online.
- No release happens while a new version of the system is being installed.

### Outputs

- The public paper on bought.media with its films and audio.
- The updated list of papers.
- The paper's status `live` and its time of going online.

### Exceptions

- An error while copying: the server puts the saved files back and the status becomes `release_failed`.
- The release failed only because a checked story became older than 24 hours: the next pass puts the failed copy aside, replaces those stories and asks for a fresh review.
- Any other failed release waits for a person.
- A paper that is ready late goes online as soon as it is ready. The miss is recorded, not hidden.

### When a human is needed

After a failed release that the server cannot repair itself, and to hold a paper back.

### KPIs

- Ready on time or late (three hours before the release).
- Online on time or late.
- Stories and films in the paper, and its issue number.

### Where results are recorded

- `edition-ready.json` and `preparation.json` in the paper's folder.
- `desk.db`, table `issues` (state and time of going online).
- The public folder `issues/` and its `index.json`.
- Admin, Home and Structure.

## SOP-007 Social media publishing

Status: in use

### Objective

Post the day's three films on the connected social networks at set times, and never post anything private, old or unapproved.

### Trigger

A paper goes online. The social timer on the server runs every minute. Each network gets three posts, planned at three times counted from the release. Unless the owner changes them, they are 15 minutes, 8 hours 15 minutes and 16 hours 15 minutes after it. Admin shows these times in UTC.

### Responsible

The server's social worker. The owner connects the accounts and holds the Start and Stop switch.

### Inputs

- The public paper with its three films.
- The connected accounts and their keys.
- The switch for each network, the three times, and the Start and Stop switch.

### Procedure

1. Every minute the worker looks for the newest public paper, online for no more than 36 hours. A private or review paper is never used.
2. It plans the three films as three posts for every switched-on network.
3. It posts what is due, only while posting is started. It tries at most three posts a minute.
4. It uploads the film itself where the network takes video.
5. For Instagram the VPS verifies @boughtmediahq and checks for an existing post. It sends the complete published film and caption once through Zernio.
6. The worker checks the job against the Instagram feed. It records the live Reel link, Instagram media ID and publication time. Admin shows manual posts separately.
7. It reads the numbers of each post back from the network, and counts the clicks from posts to the site.
8. It learns from those numbers. The same numbers also go to the algorithm that picks the stories (SOP-010).

### Business rules

- At most three posts a day on each network.
- A post that is more than 12 hours late is skipped, not posted late.
- Paid posting on X stays off until the owner allows it.
- Reddit is used only after it has been approved.
- A network without a working connection keeps its posts as planned. Nothing is reported as posted that was not.
- The film must come from Bought's own site.

### Outputs

- The posts on the networks.
- Each post has a status of planned, sending, submitted, posted, restricted, failed or skipped. Only a confirmed post counts as delivered.
- The numbers of each post.

### Exceptions

- One network failing never stops the others. The error is kept with the post.
- If Instagram, Facebook or Threads needs an account check, the worker holds that network's posts until it passes.
- If an Instagram check times out before sending, the worker checks again in five minutes. If the send itself times out, it looks up the same job. Never submit another copy to resolve an uncertain result.
- Check Admin Home for recent unconfirmed Instagram posts and Social for the affected film, error code when available, and confirmed Reel links.
- Posting is stopped: posts are planned and shown, nothing is sent.

### When a human is needed

To connect or reconnect an account, to pass a check a network asks for, to allow paid X posting, and to start or stop posting.

### KPIs

- Posts planned, posted, failed and skipped for each network.
- Views, likes, shares and replies for each post.
- Clicks from each post to the site.

### Where results are recorded

- `desk.db`, tables `social_posts`, `social_metrics`, `social_clicks` and `social_settings`.
- Admin, Social.

## SOP-008 Newsletter distribution

Status: in use

### Objective

Send every subscriber the latest paper once, in their own morning, and stop mailing anyone who left or whose address fails.

### Trigger

The mail timer on the server runs every minute. A reader is due when their own clock reaches the set morning time (09:00 on the live server; "The email arrives at" in Admin, Settings, Times) on the paper's date, or as soon as the paper is online if that is later.

### Responsible

The server. Amazon SES carries the mail.

### Inputs

- The latest live paper.
- The subscriber list with each reader's status and time zone.
- The send limits.

### Procedure

1. The worker takes the latest live paper. A paper that has been online for more than 36 hours is not sent any more.
2. It lists the subscribed readers whose morning has come and who have not had this paper.
3. Before sending, it writes the address and the paper into the log as `sending`. That is how nobody gets the same paper twice.
4. It sends the email with links to the stories and an unsubscribe link.
5. It writes the result for that address: `sent` or `failed` with the reason.
6. A permanent bounce or a complaint reported by the mail service stops all later mail to that address.

### Business rules

- One email for each reader and paper.
- Signing up works at once, with no confirmation email. A new reader gets the first email on their next morning.
- Every email has a one-click unsubscribe.
- Addresses that unsubscribed, bounced, complained or were blocked get no mail. Bounced and complained addresses cannot sign up again.
- The live server sends at most 1,000 emails in any 24 hours and 30,000 in a UTC month, and keeps ten in reserve.
- A private or old paper is never mailed.
- The reader's country is guessed from the network address when they sign up. The address itself is not stored.

### Outputs

- One email to each due reader.
- A log row for each address and paper.

### Exceptions

- A send fails with a clear refusal: it is tried again after 30 minutes.
- The connection drops before the mail service confirms: the row stays `sending`, one send is kept back, and it is not sent again until a person has looked at the mail service's own record.
- The limit is reached: the remaining readers are held back and counted.
- Mail is not set up: nothing is sent and Admin, Home says so.

### When a human is needed

To check an unconfirmed send, to raise the limits when the list grows (review at 900 readers), and to delete an address.

### KPIs

- Subscribers, by status.
- Emails sent, failed and held back for each paper.
- Sends used against the daily and monthly limits.
- Bounces and complaints.

### Where results are recorded

- `desk.db`, tables `subscribers`, `email_log` and `mail_out`.
- Admin, Settings, Emails: every address with its status, and the files `subscribers.csv` and `send-log.csv`.

## SOP-009 KPI collection and storage

Status: partly

Not built yet: There is no single KPI table. The numbers live in the three databases and the paper files named below. Opens of the newsletter are not tracked; visits that start from a newsletter link are counted. Costs and revenue are typed in by the month (Admin, Settings, Reports), because nobody reports them to the server. There are no numbers for separate agents, because there are none.

### Objective

Count how readers, subscribers, social posts and the pipeline itself behave, without identifying anyone, and keep the numbers where Admin can show them.

### Trigger

All the time: every page view and action on the site, every email sent, every reading of a social post's numbers, every stage of the daily pipeline.

### Responsible

The server.

### Inputs

- Counts sent by the site (`public/js/stats.js`) to `/api/hit`.
- The email log.
- The numbers the social networks give for each post.
- The counts and times of the daily pipeline.

### Procedure

1. The site reports visits, stories opened and time spent reading. On the front page it reports which stories were seen, passed over or copied, the seconds each was on screen, and how far down the reader went.
2. The server leaves out bots. It counts a visitor with a code that changes every day and is forgotten the next day.
3. It adds the counts to totals for each UTC day and hour: visitors, new and returning readers, where they came from, device, language and time zone.
4. Every email is logged for each address and paper (SOP-008).
5. Every post's numbers and clicks are logged (SOP-007).
6. The daily pipeline saves its own counts (collected, checked, rejected by reason, picked) and the time of each stage.
7. Admin, Home shows the reader numbers for the last 7, 30 or 90 days.

### Business rules

- No cookie, no reader id and no stored network address.
- A visitor counts once for each story, day and action.
- One visitor's time is capped, so one open tab cannot bend the numbers.
- Days and hours are UTC.
- Only totals are kept, never one reader's path.

### Outputs

- The numbers on Admin, Home (with the heat map of the front page), Structure, Social and Settings, Emails.
- Settings, All news as a CSV file.

### Exceptions

- A hit from a bot, or a hit that is not well formed, is not counted.
- A visit counts as coming from Email only when it comes from Gmail, Outlook or Yahoo on the web. A visit with no referrer counts as Direct.

### When a human is needed

Nobody is needed to collect. A person reads the numbers and decides what to change.

### KPIs

- Visitors for each day and hour, new and returning.
- Where visitors came from, device, language and time zone.
- For each story: opens and reading time. On the front page: seen, passed over, copied, seconds on screen and depth.
- Subscribers by status, emails sent and failed.
- For each social post: views, likes, shares, replies and clicks.
- Feeds failed, stories collected, checked and picked, and the time of each stage.

### Where results are recorded

- `stats.db`: tables `daily`, `hours`, `dims`, `stories`, `front`, `front_spots`, `front_depth` and `front_place`.
- `desk.db`: tables `subscribers`, `email_log`, `mail_out`, `social_posts`, `social_metrics`, `social_clicks`, `runs` and `jobs`.
- `news.db`: table `articles`.
- The paper's folder: `intake-stats.json`, `candidate-check.json` and `production-events.jsonl`.

## SOP-010 Algorithm optimization

Status: partly

Not built yet: The order of the categories in the paper is fixed. The algorithm changes how many stories a category gets and which stories are picked, not the order of the categories.

### Objective

Let the picking of stories improve from what readers really do, in small and safe steps, and never let a fault in the learning cost a paper.

### Trigger

Once a day, at the first selection of the UTC day.

### Responsible

The server. The algorithm is statistics, with no AI. It has picked the stories since 1 January 2027. The owner can switch it off.

### Inputs

- For each story of the last 60 days: seen, opened, time read, shared, commented, copied, liked, seconds on screen, clicks to the source, and passed over.
- The numbers of Bought's own social posts.
- What each past paper contained.

### Procedure

1. Each action is compared with what is normal for that place in that paper, so a story is not rewarded only for being at the top.
2. The actions are weighed: shares 4, comments 4, reading 3, copying 2, likes 1.5, seconds on screen 1, opens 1, clicks to the source 0.5, passed over minus 1.5.
3. Older papers count less. The weight halves every 14 days.
4. The algorithm learns which categories, subjects, names and sources do better or worse than normal. It needs at least three stories before it believes anything.
5. It tests itself: four times it sets a quarter of the papers aside and checks its guesses against them. What it learned counts only as far as those guesses came true and as far as there is enough evidence.
6. It saves what it learned. The next selection uses it (SOP-002).
7. It moves the size of a category by at most one story from one paper to the next, and keeps it within the limits (at least 4, at most 15).
8. For every paper it records what it picked and why.

### Business rules

- Every category stays in the paper.
- There is no personal selection. Every reader gets the same paper.
- With no reader numbers yet, it changes nothing.
- One of Bought's own posts counts for much less than a story read on the site: 0.3, shared by the stories in its film.
- All its numbers are in one file, `pipeline/engine/tuning.py`. Changing one is a code change (SOP-012).

### Outputs

- The saved model.
- The record of each paper's picks.

### Exceptions

- A fault in the learning or the picking: that paper is picked by the usual ranking and the fault is logged.
- The algorithm is switched off: the server picks by the usual ranking and still records what the algorithm would have picked.

### When a human is needed

To switch it on or off and to set the fewest stories for every category (Admin, Settings, Times, or Structure). A new rule or a new weight needs a code change.

### KPIs

- How far its guesses came true (from 0 to 1) and how much say that gives it.
- Stories, papers and views it learned from.
- The size of each category in the paper.

### Where results are recorded

- `engine/model.json` in the server's data folder.
- `engine/issues/` in the server's data folder: one file for each date.
- Admin, Structure shows the category sizes of the newest paper.

## SOP-011 Human intervention and failure recovery

Status: partly

Not built yet: Alerts are shown only in Admin, Home. The server sends no email or message when something breaks. The nightly backup stays on the same disk unless the owner downloads a copy. Admin has one password for everyone, with no separate access levels.

### Objective

Make sure a person hears about everything the server cannot fix itself, while the last good paper stays online.

### Trigger

An alert on Admin, Home: sources that failed, jobs that failed, a paper less than three hours from its time and not ready, a missed ready-by or release time, a paper that is blocked or held, mail that is not set up, a disk more than 85 percent full, or no backup for two days.

### Responsible

The owner. The server tries first.

### Inputs

- `preparation.json` with the status and the reason.
- The job logs.
- The alerts on Admin, Home.

### Procedure

1. The server tries again by itself. The preparation pass runs every five minutes and goes on from the files it has already saved.
2. It replaces failed stories (SOP-005). It rebuilds a release that failed only because a story became too old (SOP-006).
3. What it cannot fix it shows on Admin, Home with the reason.
4. The owner reads the alert and, if needed, the log.
5. An operator or coding session investigates problems in the articles, media or server and fixes the cause before resuming.
6. After the fix, the next pass goes on from where it stopped.

### Business rules

- The last complete paper stays online while anything fails.
- An unfinished paper is never published and a public paper is never overwritten by the automatic release.
- A held paper and a published paper are not changed by the server.
- A missed time is recorded as missed, even when the paper goes out later.
- An email whose delivery is uncertain is not sent again without a person checking.
- Cloud coding sessions never get production passwords, subscriber data or the deployment key.

### Outputs

- The status and reason in `preparation.json`.
- The alerts.
- After recovery, a paper with the status `ready` or `live`.

### Exceptions

- The server itself is lost: the nightly backup of the databases (03:30 server time, the newest 14 kept) is on the same disk. A copy outside the server exists only when the owner has downloaded one with "Keep a copy" in Admin, Settings, Backup.

### When a human is needed

Whenever the status is `blocked`, `blocked_source_review`, `release_failed` or `held`, when a time is missed, and for every action on the server that needs a password.

### KPIs

- Ready-by time met or missed, release time met or missed.
- Jobs failed in the last 7 days.
- Age of the last backup and how full the disk is.

### Where results are recorded

- `preparation.json` in the paper's folder.
- `desk.db`, table `jobs`, and the job logs.
- `/srv/bought/backups` on the server.
- Admin, Home.

## SOP-012 System change management

Status: in use

### Objective

Change the system without breaking the day's paper: every change is tested first and can be undone.

### Trigger

Someone wants to change the code, a rule, the source list or a page.

### Responsible

The owner approves. The change is written by a developer or a coding session. GitHub runs the tests and the deploy.

### Inputs

- The change on its own branch of the repository.
- The test suite and `.github/workflows/test.yml`.

### Procedure

1. The change is made on a branch off `main`, never on the live server.
2. The tests run: the Python tests on two Python versions, the backend tests and a check of the server configuration.
3. The owner approves and the branch is merged into `main`.
4. When every test has passed on `main`, GitHub connects to the server with a restricted key and asks it to install exactly that version.
5. The server waits for a quiet moment, up to 40 minutes: nothing is being made, published or sent, and the daily release is not due. It then pauses its timers, installs the version and starts again.
6. It checks that the site answers. If not, it puts the previous version back.
7. GitHub checks the public site's health page.

### Business rules

- A push to a branch deploys nothing. Only `main` deploys, and only after all tests pass.
- A change under `deploy/` (the server's own setup) is refused by the automatic deploy. Someone has to install it by hand on the server with `deploy/setup.sh`.
- The server refuses to overwrite edits that were made on the server itself.
- The deploy never touches keys, databases or papers.
- The repository is public. Keys, subscriber data, database files and papers are never committed.
- Cloud coding sessions never get production passwords. The deployment key is kept only in GitHub's production secrets.
- A setting changed in Admin (a time, a switch) works at once and is not a code change.

### Outputs

- The new version live on the server.
- The test and deploy results on GitHub.
- The deploy log on the server.

### Exceptions

- A test fails: nothing is deployed.
- The server stays busy for more than 40 minutes: the deploy stops, nothing has changed, and it is run again later.
- The new version does not answer: the previous version is put back.
- GitHub cannot reach the server: the site stays on the version it has until the deploy is run again.

### When a human is needed

To approve the merge, to install changes under `deploy/` on the server, and for every production action that needs the owner's own session.

### KPIs

- Tests passed or failed for each change.
- Deploys that succeeded, stopped or were undone.
- The version that is live.

### Where results are recorded

- GitHub: the commits and the results of every test and deploy run.
- `/var/log/bought-deploy.log` on the server.
- `deploy/CLOUD_DEPLOY.md` describes how to check and how to recover.
