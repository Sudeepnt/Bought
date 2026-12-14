# Bought — ten reusable theme videos

Open index.html to compare the ten local 9:16 MP4s. The five story set and voice
are held constant. These are archival format previews, visibly dated 9–12 Dec.
No map/globe, production changes, public upload, paid API or Git push.

Renderer: scene.html + scene.js; input: timeline.json; shared soundtrack.m4a.
`node render.cjs --stills` renders representative frames.
`node render.cjs` exports all ten 1080x1920 / 24 fps H.264-AAC videos.
`node render.cjs contact-sheet` exports just that theme.
`python validate.py` performs complete decode, timing/audio checks and frame QC.
The audio preparation uses the preserved raw WAV and prior corrected source
clips; see prepare.py and research/ for exact lineage and silence audits.

The owner has requested all ten for comparison; no final daily theme is selected.
