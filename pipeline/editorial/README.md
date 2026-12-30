# The editor file

The desk pages for this flow (Video toggles, Export, Import, Publish) were removed on 2026-12-30. The code below stays; nothing in
the desk calls the export and import any more.

The rules choose the 50 stories; the owner fixes the list on the desk. Then Claude, in a chat, writes the paper: each
story's text in its own words, the order, the front page, and the plan of each video the owner asked for. Code checks every
word of it before anything reaches a reader.

```
 desk: Finalize          a job fetches each story's article page once (robots.txt honoured): ~600 words of text,
                         its pictures (alt, caption, credit, size, fingerprint, thumbnail), the names in it
 desk: Video toggles     up to funnel_video_count stories; none means no videos (setting video_auto: the old top N)
 desk: Export bundle     bought-briefing-<date>.zip: briefing.json, paper.schema.json, check_paper.py, contact sheets,
                         FOR-CLAUDE.txt. "Export in 2 parts" splits the stories, repeats the rest. Refused, with the
                         reason, when the briefing would be incomplete.
 chat                    Claude writes paper.json and runs check_paper.py until it prints OK
 desk: Import            one or more files, merged by story id (a fix file replaces only its stories); the same checks;
                         a report per story (ready / warning / needs fix), the text as readers will see it, every video's
                         theme poster in both ratios, Hold per story, Copy fix request
 desk: Publish           needs an imported file, or the explicit "Publish without editor file"
 prepare job             the issue is cut, then the file is applied: placement, text, videos (paper file, else Haiku,
                         else the rules' plan); a held or failing story keeps the rule-made text and no editor video
```

| File | What |
| --- | --- |
| `check.py` | The only checker: normalise, the day's schema (`build_schema`), a small JSON Schema validator, the editorial checks, the report, the fix request. Standard library only. |
| `briefing.py` | The briefing (stories with context, catalogue, brand, history, rules), the export blockers, contact sheets, the zip. |
| `paper.py` | The desk side: Video toggles, export, import and merge, holds, the publish gate, applying the file to the issue, pictures for videos. |
| `store.py` | The context store (migrations safe to run twice): `story_context`, `story_images`, `entities`, `story_entities`, `theme_recipes`, `themes_used`; history and related past stories; the brand block read from `public/`. |
| `brief.md` | The editor's instructions, copied into every briefing. Edit it to change how the paper is written. |
| `desk_pages.py` | `/admin/library-requests`, `/admin/entities` and the recipe themes on Explainers. |
| `schemas/briefing.schema.json` | The briefing's shape (a test validates every exported briefing). |

Hard errors (they hold that story, never the issue): unknown or missing ids; a section outside its range, not one lead and
three tops (the whole file's placement then falls back to the rules, the text still applies); 7 or more words in a row from
the source; a number or date not in the source; an id that is not in the catalogue or that story; a story picture in a video
without a `free` or `cleared` licence or with `explainer_source_images` off; links or markup; a palette that fails contrast; a
theme too close to one of the last 14 issues or to another video today; more presets than allowed. Warnings: names not in
the source, allegation words without attribution, an image used twice, a video outside 60-90 s, scene order advice.

Tests: `pipeline/tests/test_editorial.py` (the store, the bundle, every hard error, normalising, merging, the paper, 100
random briefings answered by a stand-in editor with no hard error, theme rules, recipe fuzz, one full run to the paper
playing the video, the desk over HTTP).
