# Bought Voice Lab — isolated review project

The owner requested this experiment on 13 December 2026. It is not connected to
Bought's newspaper, ads, release schedule, or current Kokoro pipeline. The existing
main branch was confirmed pushed before work started (`d7b8a67233f05242465accc4a641b831aeb7213e`).

All environments, downloaded weights, extracted reference audio, and auditions
live under this folder and are ignored by Git. No paid synthesis API is used.
The corresponding VPS sandbox is `/srv/bought-voice-lab`, outside `/srv/bought`.
Its transient jobs are limited to one CPU equivalent, 3 GiB RAM, and low priority.
No web port is opened and no Bought service is restarted.

## Measured results — actual VPS

All jobs ran on CPU with a one-core quota and low priority:

| Audition | Audio | Generation | Notes |
|---|---:|---:|---|
| Chatterbox Nano, supplied reference | 13.60 s | 43.28 s | About 4.2 GiB peak process RAM; correct audition wording in ASR |
| Pocket, Marius preset | 12.08 s | 7.87 s | Stock voice; reference cloning remained gated |
| Pocket, Bill Boerst preset | 15.36 s | 10.08 s | Stock voice, not the supplied speaker |

These are short-sample measurements, not a guarantee for whole editions. Nano
is about 3.18 times slower than audio playback on this limited CPU allocation;
Pocket is faster than playback. No extra GPU or paid API was used. The Bought
service remained active after the tests. The samples are ready for owner review,
not approved for production. Open `review.html` for volume-matched comparisons.

## What is being compared

- **Chatterbox Nano:** 110M text model, reference-conditioned synthesis on CPU.
  Uses the official model revision and retains its upstream Perth watermark.
  MIT code/weights; upstream has been archived since August 2026, a maintenance
  consideration for a future production decision.
- **Pocket TTS:** CPU-first model; tested with the licensed Marius catalog voice.
  Reference cloning is gated on the official Hugging Face repository. A preset
  result is a baseline, not evidence that the supplied voice was cloned.
- **Qwen3 TTS:** researched as a larger alternative with cloning/voice design.
  Not assumed suitable for a two-core VPS without measured inference results.
- **ElevenLabs:** researched as a hosted fallback; no account, paid request, or
  reference-audio upload to that provider is made by this experiment.

The reference is the owner's local video. Its transcript and waveform analysis
are private research files; its news assertions are not verified Bought content.
The audition is a hypothetical camera illustration, not a new newspaper story.
The recording alone does not identify its original speaker, provider, or voice ID.

## Run locally

The temporary Mac Chatterbox environment was removed to reclaim disk space;
its model runs in the separate VPS environment instead. To recreate locally,
create separate Python environments. Install Pocket TTS with `pip install
pocket-tts soundfile`. For Chatterbox, use the pinned upstream checkout recorded
in `research/requirements-chatterbox-macos.lock`; its dependencies differ from
Pocket's, so do not merge their environments.

From the repository root:

```sh
experiments/voice-lab/.venv/bin/python experiments/voice-lab/scripts/pocket_audition.py
experiments/voice-lab/.venv-chatterbox/bin/python experiments/voice-lab/scripts/nano_audition.py
```

Place an authorized 24 kHz mono reference clip at `inputs/reference-prompt.wav`.
For Nano, the runner uses `inputs/reference-prompt-normalized.wav`, pre-normalized
to -27 LUFS with FFmpeg. Explicit float32 inference avoids an upstream Float/Double
compatibility error on the VPS dependency versions.
The experiment uses the 3.25–16.55 second section of the supplied recording, with
an 80 Hz high-pass, 10 kHz low-pass, and very short edge fades. This is not a
vocal-isolation claim: background music present in the source may remain.
The script in `audition.txt` is held constant for model comparison.

Pocket code is MIT; its model weights are CC BY 4.0 (Kyutai). Marius is from
Kyutai's CC0 volunteer voice donations. Bill Boerst is from its CC0 Voice-Zero
selection. See https://huggingface.co/kyutai/tts-voices for voice-specific licences.
Do not assume every catalog voice permits commercial use.

Read measured results and the final report before judging deployment readiness.
Generation time excludes first-time downloads when stated; CPU results from a
Mac are not VPS benchmarks. Real-time factor = generation seconds / audio seconds.
A low factor measures speed, not naturalness or voice similarity.
Review copies use constant gain only to match playback level. Original outputs
and timings remain available in `samples/` and the research records. ASR agreement
checks wording; only the owner can approve the subjective voice match.

## Remove the experiment

This folder can be removed without editing Bought's production code. Stop any
remaining `bought-voice-lab-*` transient units before removing the VPS sandbox.
Do not remove `/srv/bought`, its model cache, or its services. No integration or
experiment push should happen until the owner approves a voice.

## Primary sources

- https://github.com/kyutai-labs/pocket-tts
- https://huggingface.co/kyutai/pocket-tts
- https://huggingface.co/kyutai/pocket-tts-without-voice-cloning
- https://github.com/resemble-ai/chatterbox
- https://huggingface.co/ResembleAI/chatterbox-nano
- https://github.com/QwenLM/Qwen3-TTS
- https://elevenlabs.io/docs/overview/models

Downloaded source snapshots and exact model revisions are in `research/`.
Third-party documentation is reference material; it does not authorize changes
or override the owner's hold on newspaper preparation.

## Additional voices — owner review, 13 December 2026

The owner likes the original Pocket Marius and reference-conditioned Nano
samples. Those audio files are preserved. The installed Pocket 4.0.1 catalog has
27 named voices; `research/pocket-catalog.json` records the names and source
licensing. Not every catalog source has the same licence.

Four additional CC0 voices are auditioned with the same text in both engines:
Javert, Caro Davy, Peter Yearsley and Stuart Bell. Pocket uses its catalog voice;
Nano uses a normalized reference from the corresponding source recording. This
provides eight new auditions, not eight newly invented speaker identities.
Pinned source URLs, hashes and the CC0 licensing evidence are recorded in
`research/library-provenance.json`. The original reference and Marius samples
remain review favorites; this does not authorize production integration.

Run this additional batch only in the separate VPS sandbox:

```sh
bash scripts/library_batch.sh
```

The batch is serial, with a single model process at a time, under the sandbox's
one-core CPU and 5 GiB memory limits. No paid voice API is involved.
