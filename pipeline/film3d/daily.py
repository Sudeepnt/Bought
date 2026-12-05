"""Make the 3D films for an issue on the server and publish them.
    python -m pipeline.film3d.daily --issue 2026-12-05 [--only id,id] [--aspects 16] [--publish]
For every story with an explainer (out/issues/<date>/explainers/<id>/plan.json) the narration lines come from that plan. A hand-made plan in stories3d.py wins
when its id matches; any other story gets scenes by rule (auto3d.py). The finished 16x9 (and 9x16) files replace the flat ones, then publish re-uploads them."""
import argparse, json, os, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parents[1]; sys.path.insert(0, str(REPO)); sys.path.insert(0, str(HERE))
import make3d, auto3d
from stories3d import STORIES

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--issue", required=True); ap.add_argument("--only", default=""); ap.add_argument("--aspects", default="16"); ap.add_argument("--publish", action="store_true"); ap.add_argument("--budget", type=float, default=0, help="hours: do not start a new film after this long (the flat video stays for the rest)")
    a = ap.parse_args(); root = REPO / "pipeline/out/issues" / a.issue; ex = root / "explainers"; issue = json.loads((root / "issue.json").read_text())
    titles = {s["id"]: s for s in issue["stories"]}; want = [x for x in a.only.split(",") if x]; done = []; t0 = time.time()
    for d in sorted(ex.iterdir()):
        if not (d / "plan.json").exists() or (want and not any(d.name.startswith(w) for w in want)): continue
        if a.budget and time.time() - t0 > a.budget * 3600: print("budget used, flat video kept for", d.name, flush=True); continue
        plan = json.loads((d / "plan.json").read_text()); lines = [sc["narration"] for sc in plan.get("scenes", []) if sc.get("narration")]
        if len(lines) < 3: print("skip", d.name, "too few lines"); continue
        st = titles.get(d.name, {}); hand = next((S for S in STORIES if d.name.startswith(S["id"]) and len(S["scenes"]) == len(lines)), None)
        S = dict(hand) if hand else auto3d.spec(d.name, st.get("t", lines[0]), (st.get("src") or ["the source"])[0] if isinstance(st.get("src"), list) else "the source", lines, tag=(st.get("kick") or "").upper())
        S["id"] = d.name if not hand else S["id"]
        print(f"[{d.name[:8]}] {'hand-made' if hand else 'by rule'} plan, {len(lines)} lines", flush=True)
        only = None if len(a.aspects) > 2 else a.aspects
        S2 = dict(S); S2["id"] = d.name
        try: make3d.build(S2, only="16" if a.aspects == "16" else None, lines=lines)
        except Exception as e: print("film failed, flat video kept for", d.name, repr(e)[:300], flush=True); continue
        out = make3d.OUT / d.name
        for name, w in (("16x9", 1280), ("9x16", 720)):
            src = out / f"{name}.mp4"
            if not src.exists(): continue
            tmp = out / f"{name}.web.mp4"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vf", f"scale={w}:-2", "-c:v", "libx264", "-preset", "medium", "-crf", "28", "-maxrate", "3500k", "-bufsize", "7000k",
                            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "112k", "-movflags", "+faststart", str(tmp)], check=True)
            for f in (f"{name}.jpg",): 
                if (out / f).exists(): os.replace(out / f, d / f)
            os.replace(tmp, d / f"{name}.mp4")
        if (out / "captions.vtt").exists(): os.replace(out / "captions.vtt", d / "captions.vtt")
        done.append(d.name)
    print("made", len(done), "films")
    if a.publish and done:
        subprocess.run([sys.executable, "-m", "pipeline", "funnel", "publish", "--issue", a.issue], check=True, cwd=REPO)
if __name__ == "__main__": main()
