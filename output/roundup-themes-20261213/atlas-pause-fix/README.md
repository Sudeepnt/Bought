# Atlas · corrected pause

Open `index.html` for the corrected 16:9 and 9:16 videos.

Root cause: the generated trade narration contained 2.457 seconds of internal
silence before “That's a big shift”. The earlier audio builder trimmed only the
edges; transcript checks confirmed words but did not flag internal pauses.

Current edit: remove original 10.583333–12.750000 seconds (52 frames at 24 fps)
from both picture and sound. This removes 2.166667 seconds and leaves about
0.290 seconds of the measured silence. Five-ms fades lie inside the remaining
silence to avoid an audio discontinuity. Captions are part of the source picture,
so the joint cut moves them with the voice. No voice or theme regeneration.
The original four exports remain as historical review files; these two corrected
exports are separate. Dispatch hashes are verified unchanged in edit-report.json.

Prevention: `experiments/voice-lab/scripts/pause_qc.py` detects long internal
silences, trims unplanned ones above 0.75 seconds to 0.30 s, and fails if any
remain. It runs in the preview audio builder BEFORE ASR alignment and music.
Intentional intervals can be supplied as `intentional_pauses` in the brief,
relative to the edge-trimmed chunk. The real trade WAV was used for the guard
check; its full audit is in pause-guard-check.json. This did not rebuild any video.
The mandatory VIDEO_RULES.md records Atlas-only direction and pause quality control.
Production code and release automation were not changed or published.
