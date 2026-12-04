# film3d: the 3D news films

Real 3D (three.js) films with voice (Kokoro), a made-in-code music bed and sounds timed to the spoken words.
`stories3d.py` says what is on screen under each narration scene; `engine3d.js` draws the scene kinds (type, grid, bars, racks, globe,
flow, ring, ribbon, stack, strata, terrain, end); `make3d.py` does voice, music, sounds, renders 16x9 and 9x16 with Playwright.

    python -m pipeline.film3d.make3d [--only 16|9] [--stills] <id prefix> ...      (needs the models venv: Kokoro, numpy)
    pipeline/film3d/webenc.sh                                                        web-sized copies (about 5 MB each)

Env: FILM3D_OUT (default pipeline/film3d/out), BOUGHT_FW_PYTHON (python with faster-whisper, for word times).
Narration comes from paper.json (the editor file's text). Captions are not drawn into the picture; captions.vtt goes beside the video.
