"""Home's heat map of the paper: the newspaper drawn small, with heat (green, yellow, red) over the parts readers go for.

The drawing is the one from the Advertise page (public/js/advertise.js, mapHTML), which stays hidden, without its ad spots.
It follows the newest issue's real layout, so a part that issue doesn't have isn't drawn. Numbers: interest_data.paper().
One map for everything (the owner, 1 January 2027; there were four views before): a part is as warm as readers got to it, stayed
on it, tapped it and copied from it, and on top of that it glows where they touched (front_spots, 12 x 8 squares to a part).
The drawing is always there; it colours in from the first reader on, and says so while there are few.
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

# key, how much it counts in the heat, value from a part's totals, how it is said, in a tooltip, in a short line
MEASURES = (("seen", 2, lambda p: p["seen"] / p["readers"] if p["readers"] else None, pct, "of readers got to it", "seen by {}"),
            ("time", 3, lambda p: p["secs"] / p["seen"] if p["seen"] else None, brief, "on screen, per reader who saw it", "{} on screen"),
            ("tap", 3, lambda p: p["tapped"] / p["readers"] if p["readers"] else None, pct, "of readers tapped something here", "{} tapped"),
            ("copy", 2, lambda p: p["copied"] / p["readers"] if p["readers"] else None, pct, "of readers copied text here", "{} copied"))

CSS = """
.pm-body{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:28px;align-items:start}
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
.pm-list small{grid-column:1/-1;color:var(--muted);font-size:12.5px}
"""

# Heat adds up like on any heat map, then strength becomes colour. Without scripts the numbers are still there.
JS = """(()=>{const tm=document.querySelector('.tm'),cv=tm.querySelector('canvas'),g=cv.getContext('2d'),Q=3,small=document.createElement('canvas'),sg=small.getContext('2d');
const p=document.createElement('canvas');p.width=256;p.height=1;const q=p.getContext('2d'),l=q.createLinearGradient(0,0,256,0);
[[0,'#5fc43a'],[.38,'#7ed321'],[.56,'#f7ee1d'],[.74,'#ffb412'],[.9,'#ff4d1c'],[1,'#ee1c1c']].forEach(s=>l.addColorStop(...s));q.fillStyle=l;q.fillRect(0,0,256,1);const pal=q.getImageData(0,0,256,1).data;
function draw(){const box=tm.getBoundingClientRect(),W=cv.width=Math.round(box.width),H=cv.height=Math.round(box.height);if(!W||!H)return;
const w=small.width=Math.ceil(W/Q),h=small.height=Math.ceil(H/Q),F=new Float32Array(w*h);
const warm=(x,y,rx,ry,v)=>{x/=Q;y/=Q;rx/=Q;ry/=Q;for(let j=Math.max(0,Math.floor(y-ry));j<=Math.min(h-1,y+ry);j++)for(let i=Math.max(0,Math.floor(x-rx));i<=Math.min(w-1,x+rx);i++){const d=Math.hypot((i-x)/rx,(j-y)/ry);if(d<1)F[j*w+i]+=v*(1+Math.cos(Math.PI*d))/2}};
const parts=[...tm.querySelectorAll('[data-heat]')].map(el=>[el,JSON.parse(el.dataset.heat)]),most=Math.max(0,...parts.flatMap(([,m])=>m.spots.map(s=>s[1])));
for(const [el,m] of parts){const r=el.getBoundingClientRect(),x=r.left-box.left,y=r.top-box.top;
if(m.v)warm(x+r.width/2,y+r.height/2,r.width/2+14,r.height/2+16,.14+.58*m.v);
for(const [c,v] of m.spots)warm(x+(c%12+.5)/12*r.width,y+(Math.floor(c/12)+.5)/8*r.height,Math.max(30,r.width/12*1.5),Math.max(26,r.height/8*2),.45*v/most)}
const d=sg.createImageData(w,h),a=d.data;
for(let i=0;i<F.length;i++){if(!F[i])continue;const t=Math.round(255*Math.min(1,F[i])),k=i*4;a[k]=pal[t*4];a[k+1]=pal[t*4+1];a[k+2]=pal[t*4+2];a[k+3]=Math.min(205,t*3)}
sg.putImageData(d,0,0);g.imageSmoothingQuality='high';g.drawImage(small,0,0,w*Q,h*Q)}
new ResizeObserver(draw).observe(tm)})();"""


def _ready(p) -> bool:
    return bool(p) and p["readers"] > 0


def _tip(name: str, p) -> str:
    if not _ready(p):
        return f"{name}: nothing measured yet"
    return f"{name}: " + ", ".join(f"{say(value(p))} {means}" for _, _, value, say, means, _ in MEASURES)


def _facts(p) -> str:
    return " · ".join(short.format(say(value(p))) for _, _, value, say, _, short in MEASURES if value(p))


def heat(parts: dict, names) -> dict:
    """{part: 0..1}. Each measure against the part that has most of it, weighted, then against the warmest part. A measure
    nobody has anything of yet is left out, so a paper that was only looked at is not cold for want of taps."""
    ready = {k: parts[k] for k in names if _ready(parts.get(k))}
    top = {k: max((value(p) or 0 for p in ready.values()), default=0) for k, _, value, *_ in MEASURES}
    whole = sum(w for k, w, *_ in MEASURES if top[k])
    raw = {name: sum(w * (value(p) or 0) / top[k] for k, w, value, *_ in MEASURES if top[k]) / whole for name, p in ready.items()} if whole else {}
    most = max(raw.values(), default=0)
    return {name: v / most for name, v in raw.items()} if most else {}


def _drawing(d: dict) -> str:
    lay, parts = d["layout"], d["parts"]
    drawn = [*lay["front"], "films", "thread", "join", *(f"p{n}.{k}" for n, *_ in lay["pages"] for k in (1, 2, 3, "more", "brief"))]
    warmth = heat(parts, drawn)

    def box(key, label, kind="", full=None):
        p, warm = parts.get(key), ""
        if key in warmth and kind != "h":
            warm = json.dumps({"v": round(warmth[key], 3), "spots": [[c, round(n / p["readers"], 4)] for c, n in sorted(p["spots"].items()) if 0 <= c < SPOTS]})
        said = f'<b>{round(100 * warmth[key])}</b>' if key in warmth else "<b>–</b>"
        if kind == "h":                                      # a page's own line: the list beside the map ranks whole pages
            said = ""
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
    """The same as a list, a whole page of the paper as one line: which section readers go for. (sentence, list)"""
    rows = {NAMES[k]: k for k in [*d["layout"]["front"], *["films"] * bool(d["layout"]["films"]), "thread", "join"]}
    rows |= {name: f"p{n}" for n, name, *_ in d["layout"]["pages"]}
    warmth = heat(d["parts"], rows.values())
    known = sorted(((name, warmth[k], d["parts"][k]) for name, k in rows.items() if k in warmth), key=lambda x: -x[1])
    if not known:
        return '<p class="says">No readers have been counted in these days yet. The map colours in as soon as someone reads the paper.</p>', ""
    best = known[0]
    lines = "".join(f'<li><span>{e(name)}</span><b>{round(100 * v)}</b><i style="--w:{v * 100:.0f}%;--c:{RAMP[max(1, min(int(v * len(RAMP)), len(RAMP) - 1))]}"></i><small>{e(_facts(p))}</small></li>'
                    for name, v, p in known)
    return f'<p class="says"><b>Readers like {e(best[0])} most.</b> {e(_facts(best[2]).capitalize())}.</p>', f'<ol class="pm-list">{lines}</ol>'


def card(d: dict | None) -> str:
    """HTML for one card. d is interest_data.paper()."""
    if not d:
        return ""
    said, ranked = _ranking(d)
    scale = "".join(f'<i style="background:{c}"></i>' for c in RAMP)
    counted = (f'From {num(d["issues"])} issue{"" if d["issues"] == 1 else "s"}. ' if d["issues"] else "No numbers yet. They fill in as soon as someone reads the paper. ")
    came = max((p["readers"] for p in d["parts"].values()), default=0)
    counted += f'Only {num(came)} reader{"" if came == 1 else "s"} so far, so this can still change a lot.' if 0 < came < ENOUGH else ""
    return (f'<style>{CSS}</style><div class="card" id="map"><h2>Which parts of the paper readers like <small>drawn like the issue of {e(ch.short_day(d["issue"]))}</small></h2>'
            f'<div class="pm">{said}<div class="pm-body"><div>{_drawing(d)}<div class="scale">less<span>{scale}</span>more. The numbers go from 0 to 100: how many readers got to a part, how long they stayed, and what they '
            f'tapped or copied, all in one. It glows most where they touched. {counted}</div></div><div>{ranked}</div></div></div></div><script>{JS}</script>')
