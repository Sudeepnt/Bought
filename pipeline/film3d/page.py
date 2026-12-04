"""The HTML page around engine3d.js."""
import json
from pathlib import Path
HERE = Path(__file__).resolve().parent
FONTS = (HERE.parents[1] / "public/fonts/fonts.css").as_uri()

def write(path, data):
    W, H = data["size"]; port = W < H; acc = data["accent"]
    css = f"""
html,body{{margin:0;background:#06080c;overflow:hidden;width:{W}px;height:{H}px;--acc:{acc}}}
#hud{{position:absolute;inset:0;z-index:5;pointer-events:none;font-family:Geist,sans-serif;color:#e8edf5}}
#vig{{position:absolute;inset:0;background:radial-gradient(ellipse at 50% 46%,transparent 42%,rgba(0,0,0,.72) 100%)}}
#stagefade{{position:absolute;inset:0;background:#06080c;opacity:0}}
#tag{{position:absolute;left:{'6%' if port else '4%'};top:{'4.2%' if port else '6%'};font:600 {24 if port else 22}px 'Geist Mono',monospace;letter-spacing:.2em;text-transform:uppercase;color:#9aa6b8}}
#tag:before{{content:"";display:inline-block;width:12px;height:12px;border-radius:50%;background:var(--acc);margin-right:14px}}
#hook{{position:absolute;left:{'7%' if port else '6%'};right:{'7%' if port else '30%'};top:50%;margin-top:{'-14%' if port else '-9%'};font:italic 700 {104 if port else 96}px/1.06 Fraunces,serif;color:#f4f6fb;text-shadow:0 8px 50px rgba(0,0,0,.8);transform-style:preserve-3d}}
#hook.cap{{top:auto;margin-top:0;bottom:{'6%' if port else '7%'};left:{'7%' if port else '5%'};right:{'7%' if port else '38%'};font-size:{58 if port else 50}px;text-shadow:0 6px 40px rgba(0,0,0,.95)}}
#hook span{{display:inline-block;white-space:pre}}
#big{{position:absolute;left:{'7%' if port else '5%'};bottom:{'27%' if port else '22%'};font:800 {200 if port else 190}px/0.9 Fraunces,serif;color:var(--acc);letter-spacing:-.02em;text-shadow:0 10px 60px rgba(0,0,0,.8)}}
#sub{{position:absolute;left:{'7%' if port else '5%'};bottom:{'22.5%' if port else '16%'};font:500 {30 if port else 28}px 'Geist Mono',monospace;color:#c8d1df;max-width:{'84%' if port else '55%'};letter-spacing:.04em;text-shadow:0 4px 20px rgba(0,0,0,.9)}}
#card{{position:absolute;left:{'7%' if port else '5%'};bottom:{'7%' if port else '6%'};background:#efe9da;color:#13151a;padding:22px 28px;font:600 {25 if port else 24}px/1.4 'Geist Mono',monospace;max-width:{'80%' if port else '40%'};text-transform:uppercase;box-shadow:0 22px 60px rgba(0,0,0,.6);letter-spacing:.02em;display:none}}
#card div:first-child{{color:#b4410f}}
.l3{{position:absolute;left:0;top:0;white-space:nowrap;font:600 {26 if port else 24}px 'Geist Mono',monospace;color:#d6deea;background:rgba(6,8,12,.62);padding:4px 10px;letter-spacing:.07em;text-transform:uppercase;border-left:3px solid #55637d}}
.l3.hot{{border-left-color:var(--acc);color:#fff}}
.l3.lv{{font:800 {54 if port else 48}px Fraunces,serif;background:none;border:0;text-transform:none;letter-spacing:0;color:#fff;text-shadow:0 4px 24px rgba(0,0,0,.9)}}
.l3.lv.hot{{color:var(--acc)}}
#end{{position:absolute;inset:0;display:none;flex-direction:column;align-items:center;justify-content:center;gap:26px;text-align:center}}
#end b{{font:800 {190 if port else 200}px/1 Fraunces,serif;color:#f4f6fb;letter-spacing:-.03em}}#end b i{{color:var(--acc);font-style:normal}}
#end span{{font:500 {30 if port else 28}px 'Geist Mono',monospace;letter-spacing:.14em;color:#9aa6b8;text-transform:uppercase}}
#endsrc{{font-size:{22 if port else 21}px!important;max-width:80%;line-height:1.5;color:#778399!important}}
"""
    html = (f'<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="{FONTS}"><style>{css}</style>'
            '<div id="hud"><div id="vig"></div><div id="tag"></div><div id="hook"></div><div id="big"></div><div id="sub"></div><div id="card"></div>'
            '<div id="end"><b>Bought<i>.</i></b><span>Tech, AI and business, made simple</span><span id="endsrc"></span></div><div id="stagefade"></div></div>'
            f'<script>window.DATA={json.dumps(data)}</script><script src="{(HERE / "three.min.js").as_uri()}"></script><script src="{(HERE / "engine3d.js").as_uri()}"></script>')
    Path(path).write_text(html, encoding="utf-8")
