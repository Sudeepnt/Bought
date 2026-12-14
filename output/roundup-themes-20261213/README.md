# Bought · Two themes, four previews

Open [review.html](review.html). Each export is 92.13 seconds, five stories.

- Atlas: [16:9](atlas-wide.mp4) / [9:16](atlas-tall.mp4)
- Dispatch: [16:9](dispatch-wide.mp4) / [9:16](dispatch-tall.mp4)

Same spoken script and soundtrack. Original approved reference-conditioned
Chatterbox Nano, no post-generation speed change. Independently composed ratios.
No custom 3D. Headlines, map outlines, genuine source photos and one official
six-second demo excerpt. Source dates are shown (9–12 December).

[Script](script.txt) · [Reference study](REFERENCE-BREAKDOWN.md) ·
[Sources and credits](SOURCES.md) · [Export validation](validation.json).

Everything remains in this private review folder and the isolated voice lab.
Production application, release services and newspaper media were not changed.
No Git push or publication was performed.

Rebuild locally: generate approved-voice WAVs in the isolated VPS sandbox,
then run `research/build-audio.py` using the existing faster-whisper environment.
Run `node render.cjs atlas wide`, `atlas tall`, `dispatch wide`, `dispatch tall`.
The renderer streams frames into FFmpeg. It does not write full frame sequences.
Run `python3 research/validate.py` after all four exports complete.
