# film3d handoff (2026-12-04, night)

## Done
- Dec 5 issue is live on bought.media with 10 new 3D films (71-88 s, voice + music + sounds on words, 16x9 and 9x16). Rendered on the Mac, web-encoded, copied into
  `/srv/bought/pipeline/out/issues/2026-12-05/explainers/<id>/`, then `python -m pipeline funnel publish --issue 2026-12-05` re-uploaded them to R2.
- Checked on the live page from the VPS (headless Chromium): no JS errors, 10 videos, one plays at a time, captions off by default, CC button turns them on.
- Engine: this folder (three.js scenes in `engine3d.js`, what is on screen per story in `stories3d.py`, `make3d.py` builds voice, music, sounds, renders).
- Runs on the VPS: models venv `/srv/bought/models/tts/venv` (Kokoro), `/srv/bought/models/fw` (faster-whisper, av==15.1.0), `HF_HOME=/srv/bought/models/hf`, software GL (swiftshader).
  One 16x9 film takes ~20-25 min on one core. Test run: `/srv/bought/film3d-out/28ab3206/` (log `/srv/bought/film3d-out/full.log`).
- Everything else from the Mac Desktop (3D experiments, references, kits) is in `/srv/bought-archive/desktop/`.

## Run one film on the VPS
    cd /srv/bought && cpu_guard.py run-job film3d -- /usr/bin/env HF_HOME=/srv/bought/models/hf BOUGHT_FW_PYTHON=/srv/bought/models/fw/bin/python \
      FILM3D_OUT=/srv/bought/film3d-out PYTHONPATH=/srv/bought /srv/bought/models/tts/venv/bin/python -m pipeline.film3d.make3d --only 16 <id prefix>

## Not done (next)
1. Wire film3d into the daily publish: today `funnel prepare` still renders the old flat explainers. Needed: a story spec per day (today `stories3d.py` is hand-written for the 10
   Dec 5 stories and `paper.json` here is that day's text), a generic mapper from a story's narration to scene kinds (rules first, a small model later), then web-encode
   (`webenc.sh`: 1280 wide for 16x9, 720 for 9x16, about 5 MB each) and drop the files into the explainers folder before publish.
2. Render budget: 10 films x 2 aspects is ~7 h on one core; use 16x9 only on the VPS, or run overnight outside 05:30-07:00 UTC. Watch the CPU guard.
3. First load of a video from the free r2.dev address can be slow (one cold fetch took 32 s). Needs the R2 custom domain on bought.media (user, Cloudflare) and bucket CORS.
4. Label overlap on some bar and flow scenes; 9:16 framing is looser than 16:9.
5. Audio episode and language translations of the Dec 5 issue not checked.
