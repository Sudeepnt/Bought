"""Attach the checked private December 10 exports to the frozen issue/feed."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parent
videos = root / "videos"
media = root / "media"
media.mkdir(exist_ok=True)
draft = json.loads((root / "editorial-draft.json").read_text())
wide = set(draft["landscape_story_ids"])
clips = set(draft["clip_story_ids"])
assert len(wide) == len(clips) == 5 and not wide & clips

provenance = {
    "0375c3d017bc3142": "https://rivian.com/stories/rivian-autonomy-and-ai-day-2026",
    "rivian-p2p": "https://rivian.com/stories/rivian-autonomy-and-ai-day-2026",
    "rivian-d2": "https://rivian.com/stories/rivian-autonomy-and-ai-day-2026",
    "ae39e5ceab3025dd": "https://staticctf.ubisoft.com/8aefmxkxpxwl/20MqG43MNIW0dCq5QxAHww/6804b4f9a6343a7e8fc3177b53637118/PR_09_12_2026_EN.pdf",
    "33956c8b72114a89": "https://commons.wikimedia.org/wiki/File:Floridaserversfront1.jpg",
    "0eeb31ffd3474741": "https://finance.yahoo.com/healthcare/articles/29-old-founder-using-ai-140000691.html",
    "1a5cee8a505d04c2": "https://commons.wikimedia.org/wiki/File:Aerial_view_of_CIA_headquarters,_Langley,_Virginia_14760v.jpg",
}
raw = {x["id"]: x for x in map(json.loads, (root / "selected-raw.jsonl").read_text().splitlines())}
assets = []
for image in sorted((videos / "assets").glob("*.jpg")):
    uid = image.stem
    if uid == "warren":  # Unused reference asset from the reusable renderer.
        continue
    assets.append({
        "file": image.name,
        "sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
        "source": provenance.get(uid) or raw.get(uid, {}).get("image_url"),
        "kind": "archive photograph" if uid in {"33956c8b72114a89", "1a5cee8a505d04c2"} else "source or press image",
        "credit": ("Wikimedia Commons / public domain" if uid == "33956c8b72114a89" else
                   "Carol M. Highsmith / Library of Congress / public domain" if uid == "1a5cee8a505d04c2" else
                   "Valkai via Forbes / Yahoo Finance" if uid == "0eeb31ffd3474741" else
                   "Source publisher or company"),
    })
(root / "asset-provenance.json").write_text(json.dumps(assets, indent=2) + "\n")

for uid in sorted(wide | clips):
    ratio = "16x9" if uid in wide else "9x16"
    src = videos / uid / f"{ratio}.mp4"
    assert src.exists() and src.stat().st_size > 1_000_000
    dest = media / f"{uid}-{ratio}-private-v1.mp4"
    shutil.copy2(src, dest)
    poster = media / f"{uid}-{ratio}-private-v1.jpg"
    # The Rivian image at eight seconds depicts the current vehicle interior.
    stamp = "8" if uid == "0375c3d017bc3142" else "29"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", stamp, "-i", str(src),
                    "-frames:v", "1", "-q:v", "3", str(poster)], check=True)

for name in ("issue", "feed"):
    path = root / f"{name}.json"
    data = json.loads(path.read_text())
    for slot in ("prime", "cards", "glance"):
        for story in data[slot]:
            uid = story["id"]
            if uid in wide:
                story.update(video_url=f"media/{uid}-16x9-private-v1.mp4",
                             poster_url=f"media/{uid}-16x9-private-v1.jpg",
                             duration_s=60)
            elif uid in clips:
                story.update(reel_url=f"media/{uid}-9x16-private-v1.mp4",
                             reel_poster_url=f"media/{uid}-9x16-private-v1.jpg",
                             duration_s=60)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
print("Packaged five newspaper videos and five separate Clips in private issue")
