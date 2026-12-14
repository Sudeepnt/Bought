#!/usr/bin/env bash
set -euo pipefail
cd /srv/bought-voice-lab
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install 'torch==2.15.0+cpu' --index-url https://download.pytorch.org/whl/cpu
.venv/bin/python -m pip install pocket-tts soundfile
.venv/bin/python -m pip freeze > research/requirements-vps.lock
