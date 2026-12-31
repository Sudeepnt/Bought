"""The desk's Dashboard and News pages. Everything from a feed is escaped: headlines are untrusted text."""
from __future__ import annotations

from datetime import datetime
from html import escape as e
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from . import admin_pages as pages
from . import charts as ch
from .charts import num
from .dashboard import NEWS_FILTERS

IST = ZoneInfo("Asia/Kolkata")

TIP_JS = r"""
const tip=document.getElementById("tip");
function show(el,x,y){tip.textContent=el.dataset.tip;tip.hidden=false;const r=tip.getBoundingClientRect();let l=x+14,t=y+14;if(l+r.width>innerWidth-8)l=x-r.width-14;if(t+r.height>innerHeight-8)t=y-r.height-14;tip.style.left=Math.max(8,l)+"px";tip.style.top=Math.max(8,t)+"px"}
function at(ev){const el=ev.target.closest&&ev.target.closest("[data-tip]");if(!el){tip.hidden=true;return}show(el,ev.clientX,ev.clientY)}
document.addEventListener("pointermove",at);document.addEventListener("pointerdown",at);
document.addEventListener("scroll",()=>{tip.hidden=true},{passive:true});
document.addEventListener("focusin",ev=>{const el=ev.target.closest&&ev.target.closest("[data-tip]");if(el){const r=el.getBoundingClientRect();show(el,r.left+r.width/2,r.top)}else tip.hidden=true});
"""

COPY_JS = r"""
const toast=document.getElementById("copy-status"),res=document.getElementById("copy-result"),file=document.getElementById("copy-file");
function say(t,c){toast.textContent=t;toast.className="note toast "+(c||"ok");toast.hidden=!t}
function el(tag,text,cls){const n=document.createElement(tag);if(text)n.textContent=text;if(cls)n.className=cls;return n}
function line(t,c){res.replaceChildren(el("p",t,"note "+(c||"ok")))}
document.querySelectorAll("a[data-export]").forEach(a=>a.addEventListener("click",ev=>{ev.preventDefault();const t=Math.random().toString(36).slice(2);
say("Making the copy: every database is checked and every file is read back. The download starts by itself in a moment.");location.href="/admin/copy/export?t="+t;
const iv=setInterval(()=>{if(document.cookie.split("; ").includes("bought_copy="+t)){clearInterval(iv);say("Your copy is downloading. Keep it somewhere off this server: your computer, a drive or cloud storage.");setTimeout(()=>{toast.hidden=true},15000)}},500)}));
file.addEventListener("change",()=>{const f=file.files[0];if(!f)return;const x=new XMLHttpRequest();x.open("POST","/admin/copy/check");x.setRequestHeader("Content-Type","application/zip");
line("Uploading "+f.name+"…");x.upload.onprogress=e=>{if(e.lengthComputable)line("Uploading "+f.name+": "+Math.floor(e.loaded/e.total*100)+"%")};
x.upload.onload=()=>line("Uploaded. Checking every file against its checksum…");x.onerror=()=>{line("The upload stopped. Check the connection and try again.","bad");file.value=""};
x.onload=()=>{let r;try{r=JSON.parse(x.responseText)}catch(e){r={error:"The server answered "+x.status+"."}}file.value="";if(!r.ok){line(r.error||"That did not work.","bad");return}
const box=el("div","","card copy-ok"),dl=el("div","","facts");box.append(el("p","This copy is whole: every file matches its checksum. It holds:","hint"));
r.facts.forEach(([k,v])=>{const d=el("div");d.append(el("span",k),el("b",v));dl.append(d)});box.append(dl,el("p","Importing replaces everything on this server (databases, issues, videos, pictures, logs) with what is in this copy. What is here now is kept, so you can undo it.","hint"));
const go=el("button","Replace everything with this copy","b danger");box.append(go);res.replaceChildren(box);
go.addEventListener("click",()=>{if(!confirm("Replace everything on this server with the copy made "+r.made+"?"))return;go.disabled=true;go.textContent="Putting the copy back…";
fetch("/admin/copy/import",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:r.id})}).then(a=>a.json().catch(()=>({error:"The server answered "+a.status+"."}))).then(a=>{
if(a.ok){line(a.message);const b=el("a","Reload the page","b");b.href="/admin/backup";res.append(b)}else{line(a.error||"That did not work.","bad")}}).catch(()=>line("The connection dropped. Reload the page to see what happened.","bad"))})};x.send(f)});
const undo=document.getElementById("copy-undo");if(undo)undo.addEventListener("submit",ev=>{if(!confirm("Undo it? This server goes back to how it was just before that step."))ev.preventDefault()});
"""

CSS = """
.dash h2{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}.dash h2 small{font:400 12.5px -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:var(--muted)}
.range{display:inline-flex;background:#f1f2f5;border-radius:8px;padding:3px;gap:2px}.range a{padding:5px 12px;border-radius:6px;text-decoration:none;font-size:13.5px;font-weight:600;color:var(--muted)}.range a.on{background:var(--paper);color:var(--ink);box-shadow:0 1px 2px rgba(0,0,0,.08)}
.kpis{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:12px;margin-bottom:16px}
.kpi{background:var(--paper);border:1px solid var(--rule);border-radius:10px;padding:12px 14px;display:flex;flex-direction:column;gap:2px;min-height:112px}
.kpi span{font-size:12.5px;color:var(--muted)}.kpi b{font-size:30px;font-weight:650;line-height:1.15;letter-spacing:-.02em}.kpi em{font-style:normal;font-size:12.5px;color:var(--muted)}
.kpi .up{color:#256b44}.kpi .down{color:#9b3a26}.kpi .spark{width:100%;height:28px;margin-top:auto}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:14px}.two>.card{margin-bottom:0}.two+.card,.two+.two{margin-top:14px}
.three{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:14px;margin-bottom:14px}.three>.card{margin-bottom:0}
.chart{display:block;width:100%;height:auto;overflow:visible}.chart .ax{font:11px -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;fill:#667085;font-variant-numeric:tabular-nums}.chart .val{font:600 12px -apple-system,BlinkMacSystemFont,sans-serif;fill:var(--ink)}
.chart .hit{fill:transparent;cursor:default}.chart .hl{fill:transparent}.chart .col:hover .hl{fill:rgba(29,27,24,.05)}.chart .pt line,.chart .pt circle{opacity:0}.chart .pt:hover line,.chart .pt:hover circle{opacity:1}
.hbars{display:flex;flex-direction:column;gap:7px}.hb{display:grid;grid-template-columns:minmax(80px,34%) 1fr;gap:10px;align-items:center;font-size:13px}.hb-l{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#344054}
.hb-t{display:flex;align-items:center;gap:7px;min-width:0}.hb-t i{display:block;height:14px;border-radius:0 4px 4px 0;flex:none;max-width:calc(100% - 70px)}.hb-t b{font-weight:600;font-variant-numeric:tabular-nums}.hb-t small{color:var(--muted);font-size:11.5px}
.hb:hover .hb-l{color:var(--ink)}
#tip{position:fixed;z-index:50;pointer-events:none;background:var(--ink);color:#ffffff;font-size:12.5px;line-height:1.35;padding:6px 9px;border-radius:7px;max-width:280px;box-shadow:0 4px 14px rgba(0,0,0,.18)}
.alerts{display:flex;flex-direction:column;gap:6px;margin-bottom:14px}.alert{display:flex;gap:9px;align-items:flex-start;padding:9px 12px;border-radius:8px;font-size:14px}.alert .ic{font-weight:700;width:18px;text-align:center;flex:none}
.alert.serious{background:#fdecea;color:#8f2517}.alert.warning{background:#fff4d9;color:#6a4d05}.alert.good{background:#e7f6ec;color:#1f5535}
.pill{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;white-space:nowrap}.pill.ok{background:#e7f6ec;color:#1f5535}.pill.now{background:#fff4d9;color:#6a4d05}.pill.muted{background:#f1f2f5;color:#475467}.pill.bad{background:#fdecea;color:#8f2517}
.facts{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px 18px;margin:0 0 12px}.facts div span{display:block;font-size:12px;color:var(--muted)}.facts div b{font-size:18px;font-weight:650}
.filters{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:10px}.filters input[type=search]{width:260px;max-width:100%}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px}.chips a{padding:5px 11px;border-radius:99px;background:#f1f2f5;text-decoration:none;font-size:13px;font-weight:600;color:#475467}.chips a.on{background:var(--ink);color:#fff}.chips a i{font-style:normal;font-weight:400;opacity:.75;margin-left:4px}
td.hl a{text-decoration:none;font-weight:550;font-size:14.5px}td.hl a:hover{text-decoration:underline}td.hl small{display:block;color:var(--muted);font-size:12px;margin-top:2px}
td.hl{min-width:240px}.dash td.n{white-space:nowrap}.cw{overflow-x:auto;-webkit-overflow-scrolling:touch}
@media (max-width:640px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.kpi{min-height:0;padding:10px 11px}.kpi b{font-size:24px}.kpi em{font-size:11.5px}
.cw .chart{min-width:620px}.cw.half .chart{min-width:440px}.range a{padding:5px 9px}.facts{grid-template-columns:repeat(2,minmax(0,1fr))}.hb{grid-template-columns:minmax(70px,38%) 1fr}}
.toast{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:60;width:max-content;max-width:min(560px,92vw);box-shadow:0 6px 20px rgba(0,0,0,.18);margin:0}
.copy .facts{margin-top:12px}.copy-ok{margin:12px 0 0}.b.danger{background:#9b3a26}.b:disabled{opacity:.6;cursor:wait}.copy input[type=file]{font:inherit;max-width:100%}
.steps{list-style:none;display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:14px 0 12px;padding:0}.steps li{border-top:4px solid var(--rule);padding-top:9px;color:var(--muted)}.steps b{display:block;font-size:14px;font-weight:600}.steps span{font-size:13px}.steps small{display:block;font-size:12px}
.steps .done{border-color:#2f9e5f}.steps .done b{color:var(--ink)}.steps .on{border-color:#2a78d6}.steps .on b{color:var(--ink)}.steps .stuck{border-color:#d8513f}.steps .stuck b{color:#8f2517}.says{margin:0;font-size:15px}.paper h2{margin:0}
details.more{margin-top:16px}details.more>summary{padding:14px 18px;border:1px solid var(--rule);border-radius:12px}details.more[open]>summary{margin-bottom:16px}details.more>div,.gap{margin-top:16px}details.more .card{margin-bottom:0}
@media (max-width:640px){.steps{grid-template-columns:1fr 1fr;gap:14px 8px}}
.pager{display:flex;gap:8px;align-items:center;justify-content:space-between;margin-top:10px;font-size:13.5px;color:var(--muted)}
"""


def _tip_page(title: str, active: str, body: str, date: str) -> str:
    html = pages.shell(title, active, f'<div class="dash">{body}</div><div id="tip" role="tooltip" hidden></div><script>{TIP_JS}</script>', date)
    return html.replace("</style>", CSS + "</style>", 1)


def _delta(pct, word="than the period before") -> str:
    if pct is None:
        return "<em>nothing to compare yet</em>"
    if pct > 999:
        return f'<em><span class="up">▲ {pct // 100 + 1}×</span> {e(word.replace("than", "on"))}</em>'
    if pct == 0:
        return f"<em>same as {word.replace('than ', '')}</em>"
    return f'<em><span class="{"up" if pct > 0 else "down"}">{"▲" if pct > 0 else "▼"} {abs(pct)}%</span> {"more" if pct > 0 else "less"} {e(word)}</em>'


def kpi(label: str, value, foot: str = "", spark_values=None, tip: str = "") -> str:
    return (f'<div class="kpi"{f" data-tip={chr(34)}{e(tip)}{chr(34)}" if tip else ""}><span>{e(label)}</span><b>{value if isinstance(value, str) else num(value)}</b>{foot}'
            f'{ch.spark(spark_values) if spark_values else ""}</div>')


def secs(v) -> str:
    if v is None:
        return "–"
    v = int(v)
    return f"{v // 60}m {v % 60:02d}s" if v >= 60 else f"{v}s"


def size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def pts(minor) -> str:
    return num(int(minor or 0) // 100)


def table(head: list[str], rows: list[list], numeric=(), story=None) -> str:
    """numeric: columns aligned right; story: the column that holds a headline."""
    cls = lambda i: ' class="n"' if i in numeric else ' class="hl"' if i == story else ""
    th = "".join(f'<th{" class=n" if i in numeric else ""}>{h}</th>' for i, h in enumerate(head))
    body = "".join("<tr>" + "".join(f"<td{cls(i)}>{c}</td>" for i, c in enumerate(r)) + "</tr>" for r in rows)
    return f'<div class="wrap"><table><tr>{th}</tr>{body}</table></div>'


def alerts(items: list[tuple[str, str]]) -> str:
    if not items:
        return '<div class="alerts"><div class="alert good"><span class="ic">✓</span><span>All good. Nothing needs you.</span></div></div>'
    icon = {"serious": "!", "warning": "▲"}
    return '<div class="alerts">' + "".join(f'<div class="alert {tone}"><span class="ic" aria-label="{tone}">{icon[tone]}</span><span>{text}</span></div>' for tone, text in items) + "</div>"


def copy_facts(info: dict) -> list[list[str]]:
    made = datetime.strptime(info["made_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=ZoneInfo("UTC")).astimezone(IST).strftime("%a %d %b %Y, %H:%M IST") if info.get("made_at") else "–"
    n = lambda v: "–" if v is None else num(v)
    return [["Made", made], ["Size", size(info["bytes"])], ["Files", num(info["files"])], ["Databases", num(info["databases"])],
            ["Stories stored", n(info["stories"])], ["Subscribers", n(info["subscribers"])], ["Published issues", num(info["issues"])],
            ["Latest issue", pages.day(info["latest"]) if info.get("latest") else "None"]]


def copy_card(copy: dict) -> str:
    last = pages.ist(copy["last"]) if copy.get("last") else "Never from this page"
    point = copy.get("point")
    undo = ""
    if point:
        what = "the last import" if point.get("label") == "before-import" else "the last undo"
        undo = (f'<form method="post" action="/admin/copy/undo" id="copy-undo" class="row" style="margin-top:14px"><button class="b g">Undo {what}</button>'
                f'<span class="hint">Puts back what this server held before {what} ({pages.ist(point.get("made_at"))}).</span></form>')
    supa = copy.get("supa")
    supa_line = ""
    if supa:
        if supa["error"] or supa["stale"]:
            why = supa["error"] or ("Not saved yet." if not supa["ok_at"] else "Not saved for more than 2 days.")
            supa_line = f'<p class="note warn" style="margin:0 0 12px"><b>Ads and sign-in accounts (Supabase) are not safely saved.</b> {e(why)}{" Last good copy: " + e(pages.ist(supa["ok_at"])) + "." if supa["ok_at"] else ""}</p>'
        else:
            supa_line = f'<p class="hint" style="font-size:13.5px;margin-bottom:12px">Ads, wallets and sign-in accounts (Supabase) are in the copy too: saved {e(pages.ist(supa["ok_at"]))}, and again with every download and every night.</p>'
    return f"""<div class="card copy" id="copy"><h2>Keep a copy <small>everything on this server, in one file</small></h2>
<p class="hint" style="font-size:13.5px;margin-bottom:12px">One zip with every database (subscribers, the desk, every stored story, reader counts), every issue the funnel made and the site published, the videos, pictures, podcasts, translations and logs, plus a checksum for each file. If this server is lost, set up a new one and import the file here: it comes back exactly as it was when the copy was made. Not in the file: the desk password and the keys in bought.env (R2, mail, payments, sign-in code), so keep those in your password manager. Ad accounts, bids and wallets live in Supabase (their rows are saved into the copy, see below), and ad and issue videos in Cloudflare R2, which don't depend on this server.</p>
{supa_line}<div class="row"><a class="b" href="/admin/copy/export" data-export>Download a copy</a><span class="hint">Last downloaded: {e(last)}</span></div>
<h3 class="h3" style="margin-top:18px">Import a copy</h3>
<p class="hint" style="font-size:13.5px">Choose a copy you downloaded. It is checked first; nothing changes until you confirm.</p>
<p><input type="file" id="copy-file" accept=".zip,application/zip"></p><div id="copy-result"></div>{undo}</div>"""


STEPS = ("Collect news", "Write and make films", "Ready", "Online")
SAYS = {"collecting": "Collecting news now.", "checking_sources": "Checking the original articles now.", "awaiting_editorial": "The stories are chosen. Writing and films are next.",
        "assembling": "Putting the paper together.", "validating": "Doing the last checks."}


def paper_step(stage: str, prep: dict, start: datetime, now: datetime) -> tuple[int, str, bool]:
    """(steps finished, one plain sentence, is it stuck)"""
    status = str(prep.get("status") or "")
    if stage == "live":
        return 4, "This paper is online.", False
    if status.startswith("held"):
        return 0, "On hold. Nothing happens until the hold is taken off.", True
    if stage == "failed" or status.startswith(("blocked", "release_failed")):
        return (2 if status == "release_failed" else 0 if stage == "review" else 1), "Stopped. See the message above.", True
    if stage == "ready" or status == "ready":
        return 3, "Ready. It goes online by itself.", False
    if status in SAYS:
        return (0 if status in ("collecting", "checking_sources") else 1), SAYS[status], False
    if now < start:
        return 0, "Not started yet.", False
    return (1 if stage in ("finalized", "building") else 0), "Being made.", False


def paper_card(date: str, stage: str, prep: dict, settings: dict, now: datetime) -> str:
    (_, start), (_, ready), (_, due) = pages.times(date, settings)
    done, says, stuck = paper_step(stage, prep, start, now)
    left = int((due - now).total_seconds())
    when = f"Online in {left // 3600}h {left % 3600 // 60:02d}m" if left > 0 and stage != "live" else "" if stage == "live" else "Late"
    marks = ""
    for n, (name, at) in enumerate(zip(STEPS, (f"starts {pages.clock(start)}", "", f"by {pages.clock(ready)}", pages.clock(due)))):
        state = "done" if n < done else "stuck" if n == done and stuck else "on" if n == done and (now >= start or done) else ""
        marks += f'<li class="{state}"><b>{name}</b><span>{at}</span></li>'
    return (f'<div class="card paper"><div class="row" style="justify-content:space-between"><h2>Next paper: {pages.day(date)}</h2><span class="pill {"bad" if when == "Late" or stuck else "ok" if done >= 3 else "now"}">{when or "Online"}</span></div>'
            f'<p class="says">{says}</p><ol class="steps">{marks}</ol><p class="hint"><a href="/admin/settings">Change the times</a> · <a href="/" target="_blank" rel="noopener">Open today\'s paper</a></p></div>')


def dashboard(r: dict, flow: dict, subs: dict, ads: dict, warnings: list, days: int, publish_hour: int, now: datetime, date: str,
              paper: str = "", paper_map: str = "", interest: tuple = ("", ""), learned: str = "", production: str = "", message: str = "", error: str = "") -> str:
    """Home: what needs you, the next paper, the main numbers, what readers like. Everything else waits under "More numbers"."""
    series = r["series"]
    rng = "".join(f'<a href="/admin/dashboard?days={d}" class="{"on" if d == days else ""}">{d} days</a>' for d in (7, 30, 90))
    today_foot = f'<em>{"+" if r["today"] >= r["yesterday"] else ""}{num(r["today"] - r["yesterday"])} on yesterday</em>'
    status = subs["status"]
    kpis = "".join([
        kpi("Visitors today", r["today"], today_foot, None, "Daily estimate based on IP address and browser information"),
        kpi("Visitors a day", r["avg"], _delta(r["avg_change"]), [d["visitors"] for d in series], f"Average of the daily estimates, last {days} days"),
        kpi("Email subscribers", status.get("confirmed", 0), f'<em>+{num(subs["joined"])} joined · {num(subs["left"])} left</em>', [v for _, v in subs["line"]]),
        kpi("Stories opened", r["reads"], _delta(r["reads_change"]), [d["reads"] for d in series]),
        kpi("Time on a story", secs(r["avg_secs"]), "<em>average</em>"),
        kpi("News collected today", flow["today"], f'<em>{num(flow["scraped"])} stored in all</em>', [v for _, v in flow["per_day"]]),
    ])
    less = [["First-time browser visits", num(r["people"])], ["Published stories", f'{num(flow["used"])} in {num(flow["issues"])} issue{"" if flow["issues"] == 1 else "s"}'],
            ["Ads", f'{pts(ads["bought_minor"])} points sold · {num(ads["advertisers"])} advertisers' if ads.get("live") else "Off"]]
    hours_chart = ch.columns([(f"{h:02d}", [v]) for h, v in enumerate(r["hours"])], [("Visits", ch.S1)], lambda k, v: f"{k}:00–{k}:59 India time · {num(v[0])} visits", "Visits by hour, India time", height=200, label_every=3, mark=publish_hour, width=560)
    dims = r["dims"]
    lang_names = {"en": "English", "hi": "Hindi", "ta": "Tamil", "te": "Telugu", "bn": "Bengali", "mr": "Marathi", "kn": "Kannada", "ml": "Malayalam", "gu": "Gujarati", "es": "Spanish", "fr": "French", "de": "German", "ja": "Japanese", "zh": "Chinese", "ar": "Arabic", "pt": "Portuguese"}
    named = lambda key, names: [(names.get(k, k), v) for k, v in dims.get(key, [])]
    facts = "".join(f"<div><span>{k}</span><b>{v}</b></div>" for k, v in less)
    body = f"""<div class="row" style="justify-content:space-between;align-items:flex-end"><h1>Home</h1><nav class="range" aria-label="Range">{rng}</nav></div>
<div style="height:14px"></div>{pages.notes(message, error)}{alerts(warnings)}
{paper}
<div class="kpis">{kpis}</div>
{paper_map}
{interest[0]}
<div class="gap"></div>{learned}
<details class="more"><summary>More numbers</summary>
{interest[1]}
<div class="two"><div class="card"><h2>When readers come <small>visits by hour, India time; the line is when the paper goes online</small></h2>{hours_chart}</div>
<div class="card"><h2>Where they come from</h2>{ch.bars(dims.get("from", []))}</div></div>
<div class="three"><div class="card"><h2>Device</h2>{ch.bars(dims.get("device", []))}</div><div class="card"><h2>Reading language</h2>{ch.bars(named("lang", lang_names))}</div><div class="card"><h2>Time zones</h2>{ch.bars(dims.get("zone", []))}</div></div>
{production}
<div class="card"><div class="facts" style="margin:0">{facts}</div></div></details>"""
    return _tip_page("Home", "dash", body, date)


def backup_page(copy: dict, date: str, message: str = "", error: str = "") -> str:
    return _tip_page("Backup", "backup", f"""<h1>Backup</h1><p class="sub">Save everything on this server in one file, or put it back.</p>{pages.notes(message, error)}
{copy_card(copy)}<p id="copy-status" class="note toast ok" role="status" hidden></p><script>{COPY_JS}</script>""", date)


def news_page(d: dict, date: str) -> str:
    link = lambda **over: "/admin/news?" + urlencode({k: v for k, v in {"show": d["show"], "q": d["q"], "source": d["source"], "section": d["section"], **over}.items() if v not in ("", None, 1)})
    chips = "".join(f'<a href="{e(link(show=k, page=None))}" class="{"on" if k == d["show"] else ""}">{e(label)}<i>{num(d["counts"][k])}</i></a>' for k, (label, _) in NEWS_FILTERS.items())
    opt = lambda values, chosen, blank: f'<option value="">{blank}</option>' + "".join(f'<option{" selected" if v == chosen else ""}>{e(v)}</option>' for v in values)
    rows = []
    for s in d["items"]:
        rows.append(f'<tr><td class="hl"><a href="{pages.safe_link(s["link"])}" target="_blank" rel="noopener noreferrer">{e(s["title"])}</a><small>{e(s["section"])} · {e(s["source"])} · published {pages.ist(s["published_at"])}</small></td>'
                    f'<td><span class="pill {s["tone"]}">{e(s["what"])}</span></td><td data-l="Scraped">{pages.ist(s["fetched_at"])}</td>'
                    f'<td class="n" data-l="Readers">{num(s["readers"]) if s["reads"] else "–"}</td><td class="n" data-l="Opens">{num(s["reads"]) if s["reads"] else "–"}</td><td class="n" data-l="Avg time">{secs(s["avg_secs"])}</td><td class="n" data-l="Shares">{num(s["shares"]) if s["shares"] else "–"}</td></tr>')
    table_html = (f'<div class="wrap"><table class="stack"><tr><th>Story</th><th>What happened</th><th>Scraped</th><th class="n">Readers</th><th class="n">Opens</th><th class="n">Avg time</th><th class="n">Shares</th></tr>{"".join(rows)}</table></div>'
                  if rows else '<p class="empty">No story matches.</p>')
    first = (d["page"] - 1) * 100 + 1 if d["total"] else 0
    pager = (f'<div class="pager"><span>{num(first)}–{num(first + len(d["items"]) - 1 if d["items"] else 0)} of {num(d["total"])}</span><span class="row">'
             + (f'<a class="b g" href="{e(link(page=d["page"] - 1))}">‹ Newer</a>' if d["page"] > 1 else "")
             + (f'<a class="b g" href="{e(link(page=d["page"] + 1))}">Older ›</a>' if d["page"] < d["pages"] else "") + "</span></div>")
    csv = "/admin/news.csv?" + urlencode({k: v for k, v in {"show": d["show"], "q": d["q"], "source": d["source"], "section": d["section"]}.items() if v})
    body = f"""<div class="row" style="justify-content:space-between;align-items:flex-end"><div><h1>All news</h1><p class="sub">Every story the funnel has stored, what happened to it, and how readers took it. Newest first.</p></div><a class="b g" href="{e(csv)}">Download as CSV</a></div>
<div class="chips">{chips}</div>
<form method="get" action="/admin/news" class="filters"><input type="hidden" name="show" value="{e(d["show"])}"><input type="search" name="q" value="{e(d["q"])}" placeholder="Search headlines and summaries" aria-label="Search">
<select name="section" aria-label="Section">{opt(d["sections"], d["section"], "All sections")}</select><select name="source" aria-label="Source">{opt(d["sources"], d["source"], "All sources")}</select><button class="b">Show</button>{f'<a class="b g" href="/admin/news?show={e(d["show"])}">Clear</a>' if d["q"] or d["source"] or d["section"] else ""}</form>
<div class="card">{table_html}{pager}</div>"""
    return _tip_page("All news", "news", body, date)
