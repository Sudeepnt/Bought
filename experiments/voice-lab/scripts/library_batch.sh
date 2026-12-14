#!/usr/bin/env bash
set -euo pipefail
cd /srv/bought-voice-lab
.venv/bin/python scripts/pocket_library.py
for voice in javert caro_davy peter_yearsley stuart_bell; do
  label="nano-${voice//_/-}"
  .venv-chatterbox/bin/python scripts/nano_audition.py --label "$label" --reference "inputs/library/$voice-normalized.wav"
done
