"""Render reviewed scripts with the approved server-cached Chatterbox Nano voice."""
import argparse
import json
import os
import sys
from pathlib import Path


def speak(jobs, reference, output, runtime):
    os.environ["HF_HUB_OFFLINE"] = "1"
    sys.path.insert(0, str(runtime / "src"))
    import numpy as np
    import soundfile as sf
    import torch
    from chatterbox.tts_turbo import ChatterboxTurboTTS

    torch.set_num_threads(2)
    model = ChatterboxTurboTTS.from_local(runtime / "model", device="cpu", nano=True)
    model.s3gen.float()
    model.t3.float()
    model.ve.float()
    model.prepare_conditionals(str(reference), norm_loudness=False)
    output.mkdir(parents=True, exist_ok=True)
    for job in json.loads(jobs.read_text()):
        slug = job["slug"]
        if not slug or slug != Path(slug).name:
            raise ValueError("Narration slug must be a file name")
        torch.manual_seed(42)
        wave = model.generate(job["text"], temperature=.75).detach().cpu().numpy().squeeze()
        active = np.flatnonzero(np.abs(wave) > .0025)
        if not len(active):
            raise ValueError(f"Empty narration: {slug}")
        trimmed = wave[max(0, active[0] - 1440):active[-1] + 2400]
        path = output / f"{slug}.wav"
        part = path.with_suffix(".tmp.wav")
        sf.write(part, trimmed, model.sr)
        part.replace(path)
        print(slug, f"{len(trimmed) / model.sr:.2f}s", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jobs", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--runtime", type=Path, required=True)
    args = parser.parse_args()
    speak(args.jobs, args.reference, args.output, args.runtime)


if __name__ == "__main__":
    main()
