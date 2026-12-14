#!/usr/bin/env bash
set -euo pipefail
cd /srv/bought-voice-lab
# A separate CPU environment; never the production Python environment.
python3 -m venv .venv-chatterbox
.venv-chatterbox/bin/python -m pip install --upgrade pip
.venv-chatterbox/bin/python -m pip install 'torch==2.11.0+cpu' 'torchaudio==2.11.0+cpu' --index-url https://download.pytorch.org/whl/cpu
mkdir -p third_party
if [ ! -d third_party/chatterbox/.git ]; then git clone https://github.com/resemble-ai/chatterbox.git third_party/chatterbox; fi
git -C third_party/chatterbox checkout ab55923c27757c90cfcc407baa57dc25a7d25217
# English inference needs no Gradio server or optional Japanese/Chinese segmenter.
.venv-chatterbox/bin/python -m pip install 'librosa==0.11.0' s3tokenizer 'transformers==5.2.0' 'diffusers==0.29.0' 'conformer==0.3.2' 'safetensors==0.5.3' pyloudnorm omegaconf 'resemble-perth @ git+https://github.com/resemble-ai/Perth.git@ff1c8ac55a976971245cdd53c18d6131ca00d993'
.venv-chatterbox/bin/python -m pip install --no-deps -e third_party/chatterbox
.venv-chatterbox/bin/python -m pip freeze > research/requirements-chatterbox-vps.lock
