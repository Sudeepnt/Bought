# Atlas · narration-linked headlines and geographic graphics

Open `index.html` for the two updated videos.

The same five reports, voice and source evidence are retained. Audio reuses the existing Atlas narration with exactly the preceding pause cut;
it is not regenerated or accelerated. The preceding corrected MP4 was no longer
available on disk, so only that same audio cut was reapplied to the original. The short
pause before “That's a big shift” stays corrected. Dispatch is not regenerated.

## Changes

- A pink selection-style marker travels across the matching source-headline
  phrases as those facts are narrated. The voice paraphrases the reports, so
  cues are authored against the corresponding meaning, not falsely labelled as
  verbatim headline reading. The source headline itself remains unchanged.
  This includes meaning-matched cues for SRF's German headline.
- Country fill/border and a restrained scan texture activate with the spoken
  place. Borders and pins receive a brief additional emphasis when a relevant
  fact, figure or organisation is mentioned. Panning and photo layouts remain.
- Actual city pins: Ottawa, New Delhi, Seoul and Shanghai. Santa Clara is
  explicitly marked NVIDIA/company HQ, not a location for gameplay or a launch
  event. The China registrations story is labelled country-level national data.
- The Canada–India trade story has a line that draws on after “trade deal”,
  moving dashes and two-way light markers. It is clearly labelled a schematic
  trade connection; it does not assert a shipment or flight route.
- Pin labels stay clear of the landscape source-photo column. Portrait remains
  independently composed. Headline highlights stay behind the source text.

`animation-cues.json` records the exact narration anchors and times. `timeline.json`
uses the corrected timing from the preceding joint cut. `author-cues.py` fails if
an expected spoken phrase or source-headline span is missing, so changed scripts
cannot silently reuse incorrect cue times. `map-function.js` and
`headline-function.js` preserve the visual components; `scene.js` is the assembled
renderer. `render.cjs` accepts `atlas wide` or `atlas tall` and copies existing audio.

These are local review outputs. The source evidence/credits remain in
`../SOURCES.md`. No production app, newspaper release or paid API is involved.
