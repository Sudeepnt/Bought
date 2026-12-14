# December 10 private edition verification

Checked 2026-12-10 06:48 UTC.

## Technical result

- Fresh 1,875-candidate intake; 50 filtered picks; 10 source-checked articles selected.
- Five 1920×1080 newspaper MP4s and five separate 1080×1920 Clips MP4s, each 60.00 seconds with audio.
- All ten MP4s fully decoded without FFmpeg errors; the newspaper page builds as 10 stories, five wide videos, five Clips, plus Listen audio.
- Five-video publisher regression: 73 tests passed, one skipped.

## Visual review

| Story | Format | Source imagery | 3D | Spoken words/min |
|---|---:|---:|---:|---:|
| A car that still needs you | 16x9 | 18 s | 42 s | 170.0 |
| The Ubisoft financing deal | 16x9 | 8 s | 52 s | 164.0 |
| An IIS patch race | 16x9 | 8 s | 52 s | 160.9 |
| Odoo’s ten-billion mark | 16x9 | 8 s | 50 s | 158.9 |
| Britain’s cyber basics | 16x9 | 8 s | 50 s | 163.0 |
| WhatsApp’s AI gate | 9x16 | 8 s | 48 s | 158.9 |
| A market says it is speech | 9x16 | 8 s | 52 s | 155.9 |
| AI enters trial paperwork | 9x16 | 8 s | 52 s | 166.0 |
| Fresh money for Navi | 9x16 | 8 s | 50 s | 153.9 |
| Intelligence and AI rivalry | 9x16 | 8 s | 50 s | 152.9 |

The source-image target in VIDEO_RULES.md is about 30 seconds with several distinct assets. Only the Rivian video reaches 18 seconds and three photos; the others currently use one image for eight seconds. This is a visual shortfall despite clean technical exports. Some abstract 3D scenes repeat within a story. The late-release request prioritizes a source-backed issue; these limitations must not be described as meeting the full visual target.

Original article links and publication dates are in editorial-draft.json. Asset hashes and source links are in asset-provenance.json. Archive photos in the IIS and CIA stories are labeled as archive, not current-event evidence.
