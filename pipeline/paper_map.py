"""Home's heat map of the paper: the newspaper drawn small, with heat (green, yellow, red) over the parts readers go for.

The drawing is the one from the Advertise page (public/js/advertise.js, mapHTML), which stays hidden, without its ad spots.
It follows the newest issue's real layout, so a part that issue doesn't have isn't drawn. Numbers: interest_data.paper().
Taps glow where readers touched (front_spots, 12 x 8 squares to a part). Time, Seen and Copied are counted per part, so their
heat sits in the middle of it. It shows from the first reader on, and says so while there are few.
"""
from __future__ import annotations

import json
from html import escape as e

from . import charts as ch
from .charts import num
from .analytics import SPOTS
from .interest_page import ENOUGH, RAMP, brief, pct

NAMES = {"lead": "Lead story", "brief": "Today in 30 seconds", "tops": "Top stories", "pulse": "The Pulse · poll", "numbers": "Day in numbers", "index": "In this issue",
         "films": "The films", "thread": "Open thread", "join": "Email sign-up"}

# key, the button, a sentence's start, value from a part's totals, how it is said
MEASURES = (("tap", "Taps", "Most tapped", lambda p: p["tapped"] / p["readers"] if p["readers"] else None, pct, "of readers tapped something here"),
            ("time", "Time", "Longest looked at", lambda p: p["secs"] / p["seen"] if p["seen"] else None, brief, "on screen, per reader who saw it"),
            ("seen", "Seen", "Seen by most", lambda p: p["seen"] / p["readers"] if p["readers"] else None, pct, "of readers got to it"),
            ("copy", "Copied", "Most copied", lambda p: p["copied"] / p["readers"] if p["readers"] else None, pct, "of readers copied text here"))

CSS = """
.pm>input{position:absolute;opacity:0;pointer-events:none}.pm>label{display:inline-block;padding:5px 14px;border-radius:7px;font-size:13.5px;font-weight:600;color:var(--muted);background:#f1f2f5;cursor:pointer;margin:0 4px 12px 0}
.pm>input:checked+label{background:var(--ink);color:#fff}.pm>input:focus-visible+label{outline:2px solid #2a78d6;outline-offset:2px}
.pm-body{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:28px;align-items:start}.pm [class^=v-]{display:none}
.tm{position:relative;isolation:isolate;overflow:hidden;border:1px solid var(--rule);border-radius:12px;padding:18px 20px;display:grid;gap:10px;background:#fff}.tm canvas{position:absolute;inset:0;width:100%;height:100%;z-index:1;pointer-events:none}.tm-row{display:grid;gap:14px;grid-template-columns:minmax(0,1fr)}
.tm-row.c2{grid-template-columns:repeat(2,minmax(0,1fr))}.tm-row.c3{grid-template-columns:repeat(3,minmax(0,1fr))}
.tm-ed{padding:4px 0;font-size:12.5px;line-height:1.25;color:var(--ink);display:flex;flex-wrap:wrap;align-items:center;align-content:start;justify-content:space-between;gap:7px 8px;min-width:0}
.tm-ed>span,.tm-ed>b{position:relative;z-index:2;font-weight:600}.tm-ed b{font-variant-numeric:tabular-nums}.tm-ed.few{color:var(--muted)}.tm-ed.mast{justify-content:center;font:700 24px Georgia,serif;padding:0 0 8px;border-bottom:3px double #b9bdc6}
.tm-ed>u{flex:0 0 100%;display:block;height:var(--tall,44px);--ln:repeating-linear-gradient(#dfe2e8 0 4px,transparent 4px 11px);background:linear-gradient(#cdd1d9,#cdd1d9) no-repeat 0 0/34% 100%,linear-gradient(#aeb3be,#aeb3be) no-repeat 100% 0/calc(66% - 10px) 7px,var(--ln) no-repeat 100% 14px/calc(66% - 10px) 100%}
.tm-ed.big>u{--tall:104px}.tm-ed.text>u{--tall:37px;background:var(--ln)}.tm-ed.films>u{--tall:112px;background:repeating-linear-gradient(90deg,#cdd1d9 0 calc((100% - 28px)/3),transparent 0 calc((100% - 28px)/3 + 14px))}
.tm-ed.h{padding:12px 0 4px;border-top:2px solid #3b3f49;font-size:13px}.tm-ed.h b{color:var(--muted)}.tm-ed.none{color:var(--muted);padding:2px 0}
.tm-ed[data-tip]:hover>span{text-decoration:underline;text-underline-offset:3px}
.pm .says{margin:0 0 12px}.pm-list{list-style:none;margin:0;padding:0}.pm-list li{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:3px 10px;font-size:13.5px;padding:5px 0}.pm-list i{grid-column:1/-1;height:6px;border-radius:3px;background:linear-gradient(var(--c),var(--c)) no-repeat left/var(--w) 100%,#f1f2f5}.pm-list b{font-variant-numeric:tabular-nums}.pm-list .few{color:var(--muted)}
@media (max-width:760px){.pm-body{grid-template-columns:minmax(0,1fr);gap:16px}.tm{padding:12px}.tm-row{gap:10px}.tm-ed{font-size:12px}}
""" + "".join(f"#pm-{k}:checked~* .v-{k}{{display:block}}" for k, *_ in MEASURES)

# Heat adds up like on any heat map, then strength becomes colour. Without scripts the numbers are still there.
JS = """(()=>{const tm=document.querySelector('.tm'),cv=tm.querySelector('canvas'),g=cv.getContext('2d'),Q=3,small=document.createElement('canvas'),sg=small.getContext('2d');
const p=document.createElement('canvas');p.width=256;p.height=1;const q=p.getContext('2d'),l=q.createLinearGradient(0,0,256,0);
[[0,'#5fc43a'],[.38,'#7ed321'],[.56,'#f7ee1d'],[.74,'#ffb412'],[.9,'#ff4d1c'],[1,'#ee1c1c']].forEach(s=>l.addColorStop(...s));q.fillStyle=l;q.fillRect(0,0,256,1);const pal=q.getImageData(0,0,256,1).data;
function draw(){const on=document.querySelector('.pm>input:checked').id.slice(3),box=tm.getBoundingClientRect(),W=cv.width=Math.round(box.width),H=cv.height=Math.round(box.height);if(!W||!H)return;
const w=small.width=Math.ceil(W/Q),h=small.height=Math.ceil(H/Q),F=new Float32Array(w*h);
const warm=(x,y,rx,ry,v)=>{x/=Q;y/=Q;rx/=Q;ry/=Q;for(let j=Math.max(0,Math.floor(y-ry));j<=Math.min(h-1,y+ry);j++)for(let i=Math.max(0,Math.floor(x-rx));i<=Math.min(w-1,x+rx);i++){const d=Math.hypot((i-x)/rx,(j-y)/ry);if(d<1)F[j*w+i]+=v*(1+Math.cos(Math.PI*d))/2}};
let spots=false;for(const el of tm.querySelectorAll('[data-heat]')){const m=JSON.parse(el.dataset.heat),r=el.getBoundingClientRect(),x=r.left-box.left,y=r.top-box.top;
if(on==='tap')for(const [c,v] of m.spots){spots=true;warm(x+(c%12+.5)/12*r.width,y+(Math.floor(c/12)+.5)/8*r.height,Math.max(30,r.width/12*1.5),Math.max(26,r.height/8*2),v)}
else if(m[on])warm(x+r.width/2,y+r.height/2,r.width/2+14,r.height/2+16,.1+.9*m[on])}
const top=spots?F.reduce((a,b)=>Math.max(a,b),0):1,d=sg.createImageData(w,h),a=d.data;
for(let i=0;i<F.length;i++){if(!F[i])continue;const s=Math.min(1,F[i]/top),t=Math.round(255*(spots?Math.pow(s,.6):s)),k=i*4;a[k]=pal[t*4];a[k+1]=pal[t*4+1];a[k+2]=pal[t*4+2];a[k+3]=Math.min(205,t*3)}
sg.putImageData(d,0,0);g.imageSmoothingQuality='high';g.drawImage(small,0,0,w*Q,h*Q)}
document.querySelectorAll('.pm>input').forEach(i=>i.addEventListener('change',draw));new ResizeObserver(draw).observe(tm)})();"""


def _ready(p) -> bool:
    return bool(p) and p["readers"] > 0


def _tip(name: str, p) -> str:
    if not _ready(p):
        return f"{name}: nothing measured yet"
    return f"{name}: " + ", ".join(f"{say(value(p))} {means}" for _, _, _, value, say, means in MEASURES)


def _drawing(d: dict) -> str:
    lay, parts = d["layout"], d["parts"]
    drawn = [*lay["front"], "films", "thread", "join", *(f"p{n}.{k}" for n, *_ in lay["pages"] for k in (1, 2, 3, "more", "brief"))]
    top = {k: max([value(parts[x]) or 0 for x in drawn if _ready(parts.get(x))], default=0) for k, _, _, value, *_ in MEASURES}

    def box(key, label, kind="", full=None):
        p, warm = parts.get(key), ""
        if _ready(p) and kind != "h":
            warm = json.dumps({k: round((value(p) or 0) / top[k], 3) if top[k] else 0 for k, _, _, value, *_ in MEASURES}
                              | {"spots": [[c, round(n / p["readers"], 4)] for c, n in sorted(p["spots"].items()) if 0 <= c < SPOTS]})
        said = "".join(f'<b class="v-{k}">{say(value(p)) if p else "–"}</b>' for k, _, _, value, say, _ in MEASURES)
        return (f'<div class="tm-ed {kind}{"" if warm or kind == "h" else " few"}"{f""" data-heat="{e(warm)}" """ if warm else ""} data-tip="{e(_tip(full or label, p))}">'
                f"<span>{e(label)}</span>{said}{'' if kind == 'h' else '<u></u>'}</div>")

    row = lambda cells, kind="": f'<div class="tm-row {kind}">{"".join(cells)}</div>' if cells else ""
    films = row([box("films", f'{NAMES["films"]} ({lay["films"]})', "films")]) if lay["films"] else ""
    out = [row(['<div class="tm-ed mast">Bought.</div>'])]
    out += [row([box(k, NAMES[k], "big" if k == "lead" else "text")]) for k in lay["front"] if k in ("lead", "brief", "tops")]
    out += [films] if not lay["films_on"] else []
    small = [box(k, NAMES[k], "text") for k in lay["front"] if k in ("pulse", "numbers", "index")]
    out.append(row(small, {2: "c2", 3: "c3"}.get(len(small), "")))
    for n, name, cards, briefs in lay["pages"]:
        out.append(row([box(f"p{n}", f"Page {n + 1} · {name}", "h")]))
        first = [box(f"p{n}.{k}", f"Story {k}", full=f"{name}, story {k}") for k in range(1, min(cards, 3) + 1)]
        rest = [box(f"p{n}.more", f"More stories ({cards - 3})", "text", full=f"{name}, more stories")] if cards > 3 else []
        rest += [box(f"p{n}.brief", f"In brief ({briefs})", "text", full=f"{name}, in brief")] if briefs else []
        out += [row(first, {2: "c2", 3: "c3"}.get(len(first), "")), row(rest, "c2" if len(rest) == 2 else "")]
        out += ['<div class="tm-ed none">All its stories are in the films.</div>'] if not first and not rest else []
        out += [films] if lay["films_on"] == n else []
    out += [row([box("p7", "Page 8 · Back page", "h")]), row([box("thread", NAMES["thread"], "text"), box("join", NAMES["join"], "text")], "c2")]
    return f'<div class="tm" role="group" aria-label="Heat map of the paper"><canvas aria-hidden="true"></canvas>{"".join(out)}</div>'


def _ranking(d: dict) -> tuple[str, str]:
    """The same numbers as a list, a whole page of the paper as one line: which section readers go for. (sentence, list)"""
    rows = [(NAMES[k], d["parts"].get(k)) for k in [*d["layout"]["front"], *["films"] * bool(d["layout"]["films"]), "thread", "join"]]
    rows += [(name, d["parts"].get(f"p{n}")) for n, name, *_ in d["layout"]["pages"]]
    said = out = ""
    for k, _, start, value, say, means in MEASURES:
        known = sorted(((name, value(p) or 0) for name, p in rows if _ready(p)), key=lambda x: -x[1])
        if not known or not known[0][1]:
            said += f'<div class="v-{k}"><p class="says">Nothing yet. It fills in as people read.</p></div>'
            continue
        best = known[0]
        lines = "".join(f'<li><span>{e(name)}</span><b>{say(v)}</b><i style="--w:{v / best[1] * 100:.0f}%;--c:{RAMP[max(1, min(int(v / best[1] * len(RAMP)), len(RAMP) - 1))]}"></i></li>' for name, v in known)
        said += f'<div class="v-{k}"><p class="says"><b>{start}: {e(best[0])}.</b> {say(best[1])} {means}.</p></div>'
        out += f'<div class="v-{k}"><ol class="pm-list">{lines}</ol></div>'
    return said, out


def card(d: dict | None) -> str:
    """HTML for one card. d is interest_data.paper()."""
    if not d:
        return ""
    said, ranked = _ranking(d)
    pick = "".join(f'<input type="radio" name="pm" id="pm-{k}"{" checked" if n == 0 else ""}><label for="pm-{k}">{label}</label>' for n, (k, label, *_) in enumerate(MEASURES))
    scale = "".join(f'<i style="background:{c}"></i>' for c in RAMP)
    counted = (f'From {num(d["issues"])} issue{"" if d["issues"] == 1 else "s"}. ' if d["issues"] else "No numbers yet. They fill in as soon as someone reads the paper. ")
    came = max((p["readers"] for p in d["parts"].values()), default=0)
    counted += f'Only {num(came)} reader{"" if came == 1 else "s"} so far, so this can still change a lot.' if 0 < came < ENOUGH else ""
    return (f'<style>{CSS}</style><div class="card" id="map"><h2>Which parts of the paper readers like <small>drawn like the issue of {e(ch.short_day(d["issue"]))}</small></h2>'
            f'<div class="pm">{pick}<div>{said}</div><div class="pm-body"><div>{_drawing(d)}<div class="scale">less<span>{scale}</span>more. {counted}</div></div><div>{ranked}</div></div></div></div><script>{JS}</script>')
