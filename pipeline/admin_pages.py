"""The admin page's HTML. Everything from a feed is escaped: headlines are untrusted text."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from html import escape as e
from urllib.parse import quote as _quote
from zoneinfo import ZoneInfo

from . import desk as dk

STEPS = (("review", "Review"), ("finalized", "Finalized"), ("building", "Making videos"), ("ready", "Waiting for time"), ("live", "Live"))
SECTIONS = ("AI", "Technology", "Business", "Founders", "Launches", "Geopolitics")
SIZES = {"AI": 10, "Technology": 10, "Business": 10, "Founders": 10, "Launches": 5, "Geopolitics": 5}


def quote(v) -> str:
    return _quote(str(v), safe="")


def safe_link(url: str) -> str:
    return e(url) if str(url).startswith(("https://", "http://")) else "#"


def ist(value) -> str:
    """A stored UTC time, as the desk reads it."""
    if not value:
        return "–"
    try:
        d = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return e(str(value))
    return d.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %H:%M IST")


def day(date: str) -> str:
    d = datetime.strptime(date, "%Y-%m-%d")
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b')}"


CSS = """
:root{--ink:#1d1b18;--muted:#6f6a61;--rule:#ddd6c8;--paper:#fbf8f1;--desk:#f0ebe0;--red:#b4432b;--green:#2f7a4f;--amber:#a3730c}
*{box-sizing:border-box}body{margin:0;background:var(--desk);color:var(--ink);font:15px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif}
a{color:inherit}header.top{display:flex;gap:6px 18px;align-items:center;flex-wrap:wrap;padding:10px 20px;background:var(--ink);color:#fbf8f1}
header.top b{font:700 20px Georgia,serif}header.top b i{color:#e0766b;font-style:normal}header.top nav{display:flex;gap:4px;flex-wrap:wrap}
header.top a{padding:5px 10px;border-radius:6px;text-decoration:none;font-size:14px}header.top a.on,header.top a:hover{background:#3a362f}
header.top form{margin-left:auto}header.top button{background:none;border:1px solid #5c574d;color:#fbf8f1;padding:4px 10px;border-radius:6px;cursor:pointer;font:inherit;font-size:13px}
main{max-width:1120px;margin:0 auto;padding:18px 20px 60px}h1{font:600 26px Georgia,serif;margin:6px 0 2px}h2{font:600 18px Georgia,serif;margin:0 0 10px}
.sub{color:var(--muted);margin:0 0 14px}.card{background:var(--paper);border:1px solid var(--rule);border-radius:10px;padding:16px;margin-bottom:14px}
details.sources-panel>summary{display:flex;align-items:center;justify-content:space-between;gap:12px;cursor:pointer;list-style:none}details.sources-panel>summary::-webkit-details-marker{display:none}details.sources-panel>summary h2{margin:0}details.sources-panel[open]>summary{margin-bottom:10px}.sources-toggle{border:1px solid #bdb5a4;border-radius:7px;padding:5px 10px;font:500 13px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;white-space:nowrap}.sources-panel .minimize{display:none}.sources-panel[open] .expand{display:none}.sources-panel[open] .minimize{display:inline}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px}.stat{background:var(--paper);border:1px solid var(--rule);border-radius:10px;padding:12px}
.stat b{display:block;font:600 28px/1.1 Georgia,serif}.stat span{font-size:12.5px;color:var(--muted)}
.steps{display:flex;flex-wrap:wrap;gap:6px;list-style:none;margin:0 0 12px;padding:0}.steps li{padding:5px 11px;border-radius:99px;background:#e6e0d2;color:var(--muted);font-size:13px}
.steps li.done{background:#d7e8dc;color:#215a39}.steps li.now{background:var(--ink);color:#fff}
table{width:100%;border-collapse:collapse;font-size:14px}th{text-align:left;font-weight:600;font-size:12px;color:var(--muted);border-bottom:1px solid var(--rule);padding:6px 8px}td{padding:7px 8px;border-bottom:1px solid #eee7d9;vertical-align:top}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}.wrap{overflow-x:auto}
button.b,a.b{display:inline-block;background:var(--ink);color:#fff;border:0;border-radius:7px;padding:9px 15px;font:600 14px inherit;font-family:inherit;cursor:pointer;text-decoration:none}
button.g,a.g{background:none;color:var(--ink);border:1px solid #bdb5a4;font-weight:500}button.r{background:var(--red)}button:disabled{opacity:.5;cursor:default}.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.note{padding:10px 13px;border-radius:8px;margin-bottom:14px}.ok{background:#dcebe0;color:#1f5535}.bad{background:#f6dcd6;color:#7c2b1b}.warn{background:#f5e9c9;color:#6a4d05}
.tabs{display:flex;gap:4px;flex-wrap:wrap;margin-bottom:10px}.tabs button{background:#e6e0d2;border:0;border-radius:7px;padding:8px 13px;font:inherit;font-weight:600;cursor:pointer}.tabs button.on{background:var(--ink);color:#fff}.tabs i{font-style:normal;opacity:.7;margin-left:4px;font-weight:400}
.story{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px 14px;padding:11px 2px;border-bottom:1px solid #eee7d9}.story h3{font:500 16px/1.3 Georgia,serif;margin:0}.story h3 a{text-decoration:none}.story h3 a:hover{text-decoration:underline}
.story p{margin:3px 0 0;color:var(--muted);font-size:13.5px}.meta{font-size:12px;color:var(--muted);margin-top:4px}.tag{display:inline-block;padding:0 6px;border-radius:4px;background:#e6e0d2;color:#4a453c;font-size:11.5px;margin-right:5px}.tag.me{background:#d7e8dc;color:#215a39}.tag.dev{background:#f6dcd6;color:#7c2b1b}
.acts{display:flex;gap:5px;flex-wrap:wrap;justify-content:flex-end;align-items:flex-start}.acts button{border:1px solid #bdb5a4;background:none;border-radius:6px;padding:5px 9px;font:500 12.5px inherit;font-family:inherit;cursor:pointer;white-space:nowrap}.acts .today{background:var(--green);border-color:var(--green);color:#fff}.acts .tom{border-color:var(--amber);color:var(--amber)}.acts .ign{color:var(--red);border-color:#d8a89e}
.bar{position:sticky;top:0;z-index:5;background:var(--desk);padding:8px 0;display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;justify-content:space-between}.secs{display:flex;flex-wrap:wrap;gap:6px;font-size:12.5px}.secs span{background:var(--paper);border:1px solid var(--rule);border-radius:6px;padding:3px 7px}.secs b{font-weight:600}.secs .over{color:var(--red)}.secs .under{color:var(--amber)}
label{display:block;font-size:13px;font-weight:600;margin:10px 0 4px}input,select{font:inherit;padding:8px 10px;border:1px solid #bdb5a4;border-radius:7px;background:#fff;max-width:100%}input[type=text],input[type=email],input[type=url],input[type=password]{width:100%;max-width:420px}.hint{font-size:12.5px;color:var(--muted);margin:3px 0 0}
pre{white-space:pre-wrap;word-break:break-word;font:12px/1.5 ui-monospace,Menlo,monospace;background:#1d1b18;color:#e8e2d4;padding:14px;border-radius:8px;max-height:70vh;overflow:auto}
.empty{color:var(--muted);padding:18px 2px}
@media (max-width:640px){.story{grid-template-columns:minmax(0,1fr)}.acts{justify-content:flex-start}main{padding:12px 12px 50px}}
"""


def shell(title: str, active: str, body: str, date="", refresh=False) -> str:
    nav = "".join(f'<a href="/admin{p}{"?date=" + date if date and p not in ("/settings", "/dashboard", "/readers", "/news", "/sources", "/signals", "/tips", "/social") else ""}" class="{"on" if active == k else ""}">{t}</a>' for k, p, t in (("dash", "/dashboard", "Dashboard"), ("home", "", "Today's issue"), ("review", "/review", "Review"), ("final", "/final", "Publish"), ("news", "/news", "All news"), ("sources", "/sources", "Sources"), ("signals", "/signals", "Signals"), ("tips", "/tips", "Tips"), ("social", "/social", "Social"), ("explainers", "/explainers", "Explainers"), ("readers", "/readers", "Readers"), ("email", "/email", "Email"), ("ads", "/ads", "Ads"), ("settings", "/settings", "Settings")))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>{e(title)} · Bought. admin</title>{'<meta http-equiv="refresh" content="10">' if refresh else ''}<style>{CSS}</style></head><body>
<header class="top"><b>Bought<i>.</i> admin</b><nav>{nav}</nav><form method="post" action="/admin/logout"><button>Sign out</button></form></header><main>{body}</main></body></html>"""


def notes(message="", error="") -> str:
    return (f'<div class="note ok">{e(message)}</div>' if message else "") + (f'<div class="note bad">{e(error)}</div>' if error else "")


def steps(stage: str) -> str:
    current = "building" if stage == "failed" else stage
    order = [k for k, _ in STEPS]
    at = order.index(current) if current in order else 0
    return '<ol class="steps">' + "".join(f'<li class="{"now" if i == at else "done" if i < at else ""}">{t}</li>' for i, (_, t) in enumerate(STEPS)) + "</ol>"


def date_links(date: str, page: str) -> str:
    return f'<span class="row"><a class="b g" href="/admin{page}?date={dk.add_days(date, -1)}">‹ {day(dk.add_days(date, -1))}</a><a class="b g" href="/admin{page}?date={dk.add_days(date, 1)}">{day(dk.add_days(date, 1))} ›</a></span>'


LOGIN_CSS = """
.login{min-height:100vh;min-height:100dvh;display:grid;place-items:center;padding:16px}.login .card{width:100%;max-width:360px;margin:0;padding:24px}
.login h1{margin:0 0 18px;text-align:center}.login label{margin-top:0}.login input{font-size:16px}.login button.b{width:100%;margin-top:16px}
.pw{position:relative}.pw input{padding-right:88px}.pw .tools{position:absolute;inset:0 4px 0 auto;display:flex;align-items:center}.pw .tools[hidden],.pw button[hidden],.pw svg[hidden]{display:none}
.pw button{display:grid;place-items:center;width:40px;height:36px;padding:0;border:0;border-radius:6px;background:none;color:var(--muted);cursor:pointer}.pw button:hover{color:var(--ink);background:var(--desk)}.pw button:focus-visible{outline:2px solid var(--ink);outline-offset:-2px}
.pw svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}.login .hint:empty{display:none}
"""

LOGIN_JS = r"""
(function(){const p=document.getElementById("p"),eye=document.getElementById("pw-eye"),paste=document.getElementById("pw-paste"),hint=document.getElementById("pw-hint");
function show(on){p.type=on?"text":"password";eye.setAttribute("aria-label",on?"Hide password":"Show password");eye.title=on?"Hide password":"Show password";eye.children[0].toggleAttribute("hidden",on);eye.children[1].toggleAttribute("hidden",!on)}
eye.addEventListener("click",()=>show(p.type==="password"));
paste.hidden=!(navigator.clipboard&&navigator.clipboard.readText);
paste.addEventListener("click",async()=>{try{const t=(await navigator.clipboard.readText()).trim();if(t){p.value=t;hint.textContent=""}else hint.textContent="There is no text to paste."}catch(e){hint.textContent="Your browser blocked pasting. Allow clipboard access, or paste into the field."}p.focus()});
p.form.addEventListener("submit",()=>show(false));
document.getElementById("pw-tools").hidden=false})();
"""


def login(error="", code=False) -> str:
    code_field = '<label for="c" style="margin-top:12px">Code from your authenticator app</label><input id="c" name="code" inputmode="numeric" pattern="[0-9 ]{6,7}" autocomplete="one-time-code" required>' if code else ""
    tools = ('<span class="tools" id="pw-tools" hidden>'
             '<button type="button" id="pw-paste" aria-label="Paste password" title="Paste password"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="4.5" width="14" height="16.5" rx="2"/><path d="M9 6.5h6v-2A1.5 1.5 0 0 0 13.5 3h-3A1.5 1.5 0 0 0 9 4.5zM12 10.5v6M9.5 14l2.5 2.5 2.5-2.5"/></svg></button>'
             '<button type="button" id="pw-eye" aria-label="Show password" title="Show password"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>'
             '<svg viewBox="0 0 24 24" aria-hidden="true" hidden><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12zM4 4l16 16"/><circle cx="12" cy="12" r="3"/></svg></button></span>')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>Sign in · Bought. desk</title><style>{CSS}{LOGIN_CSS}</style></head><body><div class="login"><form method="post" action="/admin/login" class="card"><h1>Bought. desk</h1>{notes("", error)}<label for="p">Password</label><div class="pw"><input id="p" type="password" name="password" autofocus autocomplete="current-password" autocapitalize="off" spellcheck="false" required>{tools}</div><p class="hint" id="pw-hint" role="status"></p>{code_field}<button class="b">Sign in</button></form></div><script>{LOGIN_JS}</script></body></html>"""


def production_schedule(date, settings, preparation):
    """Use an issue's recorded targets, or the current clock before intake starts."""
    due = dk.due_at(date, settings).astimezone(timezone.utc)
    if preparation.get('release_at'):
        due = datetime.strptime(preparation['release_at'], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    start = due - timedelta(hours=12)
    ready = preparation.get('ready_by') or dk.stamp(due - timedelta(hours=3))
    mail = (f"at {e(settings['mail_morning'])} in each subscriber’s time zone"
            if settings['mail_mode'] == 'morning' else 'at publication')
    return (f'<p>VPS collection from {ist(dk.stamp(start))} · Ready by {ist(ready)}'
            f' · Release at {ist(dk.stamp(due))}</p><p>Newsletter delivery {mail}.</p>')


def dashboard(data, jobs, issues, mail_ready, date, stage, settings, row, job, now, message, error) -> str:
    stat = lambda n, label: f'<div class="stat"><b>{n:,}</b><span>{label}</span></div>' if isinstance(n, int) else f'<div class="stat"><b>{e(str(n))}</b><span>{label}</span></div>'
    src = "".join(f'<tr><td>{e(s["name"])}{f"""<br><small style="color:var(--red)">{e(str(s["error"])[:120])}</small>""" if s["error"] else ""}</td><td class="n">{s["today"]:,}</td><td class="n">{s["total"]:,}</td><td class="n">{"–" if s["last_seen"] is None else s["last_seen"]}</td><td class="n">{"–" if s["last_new"] is None else s["last_new"]}</td><td>{ist(s["last_ok"])}</td></tr>' for s in data["sources"])
    job_rows = "".join(f'<tr><td>{e(j["kind"])}{" · " + e(j["issue"]) if j["issue"] else ""}</td><td>{e(j["status"])}</td><td>{ist(j["started_at"])}</td><td>{ist(j["ended_at"])}</td><td><a href="/admin/log?job={j["id"]}">Log</a></td></tr>' for j in jobs) or '<tr><td colspan="6" class="empty">Nothing has run from here yet.</td></tr>'
    issue_rows = "".join(f'<tr><td><a href="/admin/final?date={e(i["date"])}">{day(i["date"])}</a></td><td>{e(i["state"])}</td><td class="n">{len(json.loads(i["list"])) if i["list"] else 0}</td><td>{ist(i["live_at"])}</td><td>{ist(i["emailed_at"])}</td></tr>' for i in issues) or '<tr><td colspan="5" class="empty">No issue has gone through the desk yet.</td></tr>'
    subs = data["subscribers"]
    preparation = data.get('preparation') or {}
    actual_stage = 'live' if stage == 'live' else preparation.get('status', 'Not started')
    production_detail = ('This issue is published. See Email for each address\'s delivery status.' if stage == 'live'
                         else preparation.get('detail', 'No preparation pass recorded for this issue.'))
    production = f'''<div class="card" id="daily-production"><h2>Daily production</h2>
<p><b>{e(actual_stage)}</b> · Minimum 50 source-backed articles before daily video or newspaper creation.</p>
{production_schedule(date, settings, preparation)}
<p>{e(production_detail)}</p>
{f'<p>{e(preparation["recovery_note"])}</p>' if preparation.get('recovery_note') else ''}
<p class="hint">Last checked: {ist(preparation.get('checked_at'))}. Ready: {ist(row['ready_at'] if row else None)}. Published: {ist(row['live_at'] if row else None)}.</p>
{'<p class="note warn">The readiness deadline was missed.</p>' if preparation.get('deadline_missed') else ''}
{'<p class="note warn">The release deadline was missed.</p>' if preparation.get('release_missed') else ''}
<p class="hint">The VPS handles source checks, release and delivery. Editorial review and video production still require Codex on the Mac.</p></div>'''
    warn = ""
    if not mail_ready:
        warn += '<div class="note warn">Mail is not set up, so no email can go out yet. See <a href="/admin/email">Email</a>.</div>'
    if not settings["site_url"]:
        warn += '<div class="note warn">The site address is not set, so email links and share links have nowhere to point. See <a href="/admin/settings">Settings</a>.</div>'
    busy = f'<div class="note warn">Running now: {e(job["kind"])}{" for " + e(job["issue"]) if job["issue"] else ""}, since {ist(job["started_at"])}. <a href="/admin/log?job={job["id"]}">Log</a></div>' if job else ""
    action = {"review": ("/review", "Review the news"), "finalized": ("/final", "See the final list"), "building": ("/final", "See progress"), "ready": ("/final", "See what's waiting"), "failed": ("/final", "See what failed"), "live": ("/final", "See this issue")}[stage]
    body = f"""{notes(message, error)}{warn}{busy}
<div class="row" style="justify-content:space-between"><div><h1>Issue of {day(date)}</h1><p class="sub">Goes live at {e(dk.publish_label(settings))}. Last fetch: {ist(data["last_run_at"])}.</p></div>{date_links(date, "")}</div>
{steps(stage)}
{production}
<div class="row" style="margin-bottom:16px"><a class="b" href="/admin{action[0]}?date={date}">{action[1]}</a><form method="post" action="/admin/fetch"><input type="hidden" name="date" value="{date}"><button class="b g"{" disabled" if job else ""}>Fetch news now</button></form></div>
<h2>Where the news went</h2><div class="grid" style="margin-bottom:14px">
{stat(data["scraped_today"], "scraped today")}{stat(data["scraped_total"], "scraped, all stored")}{stat(data["duplicates"], "duplicates removed")}{stat(data["off_brief"], "off brief or promotions")}{stat(data["too_old"], "too old")}{stat(data["on_brief"], "important: on brief now")}{stat(data["chosen"], "chosen for this issue")}{stat(data["left"], "left over")}{stat(data["tomorrow"], "held for later")}{stat(data["ignored"], "ignored in this issue")}{stat(data["finalized"], "finalized")}{stat(data["used"], "already used in issues")}
</div>
<h2>Readers</h2><div class="grid" style="margin-bottom:14px">{stat(subs.get("confirmed", 0), "subscribed")}{stat(subs.get("unsubscribed", 0), "unsubscribed")}</div>
<div class="card"><h2>Issues</h2><div class="wrap"><table><tr><th>Date</th><th>Stage</th><th class="n">Stories</th><th>Live</th><th>Emailed</th></tr>{issue_rows}</table></div></div>
<details class="card sources-panel"><summary><h2>Sources</h2><span class="sources-toggle"><span class="expand">Expand</span><span class="minimize">Minimize</span></span></summary><div class="wrap"><table><tr><th>Source</th><th class="n">Today</th><th class="n">Stored</th><th class="n">Last fetch saw</th><th class="n">New</th><th>Last OK</th></tr>{src}</table></div></details>
<div class="card"><h2>Jobs</h2><div class="wrap"><table><tr><th>Job</th><th>Status</th><th>Started</th><th>Ended</th><th></th></tr>{job_rows}</table></div></div>"""
    return shell("Overview", "home", body, date, refresh=bool(job))


REVIEW_JS = r"""
const date=document.body.dataset.date;
const ACTS={chosen:[["ignore","Ignore","ign"],["tomorrow","Use tomorrow","tom"]],left:[["today","Use today","today"],["tomorrow","Use tomorrow","tom"],["ignore","Ignore","ign"]],tomorrow:[["today","Use today","today"],["ignore","Ignore","ign"]],ignored:[["today","Use today","today"],["tomorrow","Use tomorrow","tom"]]};
const MOVE={today:"chosen",tomorrow:"tomorrow",ignore:"ignored"};
const list=n=>document.getElementById("list-"+n);
function paint(row,where){row.dataset.list=where;row.querySelector(".acts").innerHTML=ACTS[where].map(([a,t,c])=>`<button type="button" class="${c}" data-act="${a}">${t}</button>`).join("")}
function counts(){
 for(const n of Object.keys(ACTS)){const c=list(n).querySelectorAll(".story").length;document.getElementById("n-"+n).textContent=c;list(n).querySelector(".empty").hidden=c>0}
 const total=list("chosen").querySelectorAll(".story").length,target=+document.body.dataset.target;
 const t=document.getElementById("total");t.textContent=`${total} of ${target} chosen`;t.className=total>target?"over":total<target?"under":"";
 document.querySelectorAll("[data-sec-count]").forEach(el=>{const name=el.dataset.secCount,size=+el.dataset.size,n=list("chosen").querySelectorAll(`.story[data-sec="${name}"]`).length;el.querySelector("b").textContent=n;el.className=n>size?"over":n<size?"under":""});
 document.getElementById("finalize").disabled=!total;
}
document.querySelectorAll(".story").forEach(r=>paint(r,r.closest("[data-name]").dataset.name));
document.addEventListener("click",async ev=>{
 const tab=ev.target.closest("[data-tab]");
 if(tab){document.querySelectorAll("[data-tab]").forEach(b=>b.classList.toggle("on",b===tab));document.querySelectorAll("[data-name]").forEach(l=>l.hidden=l.dataset.name!==tab.dataset.tab);return}
 const b=ev.target.closest("[data-act]");if(!b)return;
 const row=b.closest(".story"),action=b.dataset.act;b.disabled=true;
 const r=await fetch("/admin/api/decide",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:row.dataset.id,action,date})}).catch(()=>null);
 const res=r&&await r.json().catch(()=>null);
 if(!r||!r.ok||!res||!res.ok){b.disabled=false;alert((res&&res.error)||"That didn't save. Check the connection and try again.");return}
 paint(row,MOVE[action]);list(MOVE[action]).prepend(row);counts();
});
document.getElementById("sec").addEventListener("change",e=>{const v=e.target.value;document.querySelectorAll(".story").forEach(r=>r.hidden=!!v&&r.dataset.sec!==v)});
counts();
"""


def _row(s: dict) -> str:
    conf = s.get("confidence")
    badge = '<span class="tag dev">Developing</span>' if conf == "developing" else '<span class="tag me">Confirmed</span>' if conf == "confirmed" else ""
    tags = (f'{badge}<span class="tag">{e(s["section"])}</span><span class="tag">{e(s["source"])}</span>' + ('<span class="tag me">Your pick</span>' if s.get("mine") else "") + (f'<span class="tag me">For {day(s["held_for"])}</span>' if s.get("held_for") else ""))
    return f'<article class="story" data-id="{e(s["id"])}" data-sec="{e(s["section"])}"><div><h3><a href="{safe_link(s["link"])}" target="_blank" rel="noopener noreferrer">{e(s["title"])}</a></h3>{f"""<p>{e(s["summary"])}</p>""" if s["summary"] else ""}<div class="meta">{tags} {ist(s["published_at"])}</div></div><div class="acts"></div></article>'


def ai_card(date) -> str:
    return (f'<details class="card"><summary><b>Let AI pick the issue</b> (about 100 stories in, about 50 out, and which ones get a video)</summary>'
            f'<p class="sub">1. Download the candidates and give the zip to Claude in a chat. 2. Paste Claude\'s answer here. Applying it finalizes the list and sets the Video toggles. Nothing is sent anywhere by the desk.</p>'
            f'<p><a class="b g" href="/admin/picker/zip?date={e(date)}">Download candidates (zip)</a></p>'
            f'<form method="post" action="/admin/picker/apply"><input type="hidden" name="date" value="{e(date)}">'
            f'<textarea name="picks" rows="6" style="width:100%" placeholder=\'{{"date": "{e(date)}", "final": [...], "video": [...]}}\'></textarea>'
            f'<p><button class="b" onclick="return confirm(\'Finalize the list with the AI picks?\')">Apply AI picks</button></p></form></details>')


def review(board, date, stage, settings, row, job, now, message, error) -> str:
    labels = (("chosen", "Chosen"), ("left", "Left over"), ("tomorrow", "Held for later"), ("ignored", "Ignored"))
    tabs = "".join(f'<button type="button" data-tab="{k}" class="{"on" if k == "chosen" else ""}">{t}<i id="n-{k}">{len(board[k])}</i></button>' for k, t in labels)
    blank = {"chosen": "Nothing chosen yet. Fetch the news, or pick from Left over.", "left": "Nothing left over.", "tomorrow": "Nothing held.", "ignored": "Nothing ignored in this issue."}
    lists = "".join(f'<section id="list-{k}" data-name="{k}"{"" if k == "chosen" else " hidden"} class="card">{"".join(_row(s) for s in board[k])}<p class="empty">{blank[k]}</p></section>' for k, _ in labels)
    secs = "".join(f'<span data-sec-count="{n}" data-size="{SIZES[n]}">{n} <b>0</b>/{SIZES[n]}</span>' for n in SECTIONS)
    options = '<option value="">All sections</option>' + "".join(f"<option>{n}</option>" for n in SECTIONS)
    body = f"""{notes(message, error)}<div class="row" style="justify-content:space-between"><div><h1>Review: {day(date)}</h1><p class="sub">The rules chose these. Change anything; your choices stay even when more news comes in. Left-over stories you don't touch can still come up tomorrow.</p></div>{date_links(date, "/review")}</div>
<div class="bar"><div class="secs"><span id="total"></span>{secs}</div><form method="post" action="/admin/finalize" class="row"><input type="hidden" name="date" value="{date}"><select id="sec" aria-label="Section">{options}</select><button class="b" id="finalize">Finalize this list</button></form></div>
<div class="tabs">{tabs}</div>{lists}<script>{REVIEW_JS}</script>"""
    body = body.replace('<div class="tabs">', ai_card(date) + '<div class="tabs">', 1)
    return shell("Review", "review", body, date).replace("<body>", f'<body data-date="{date}" data-target="{e(settings["target_stories"])}">')


def final(stories, due, date, stage, settings, row, job, now, message, error, editorial=None) -> str:
    def form(path, label, cls="b", extra="", confirm=""):
        click = f' onclick="return confirm({e(json.dumps(confirm), quote=True)})"' if confirm else ""
        return f'<form method="post" action="/admin{path}"><input type="hidden" name="date" value="{date}">{extra}<button class="{cls}"{click}>{label}</button></form>'
    when = due.strftime("%a %d %b, %H:%M ") + settings["publish_zone"]
    late = now >= due
    held = bool(row and row["held"])
    info, buttons, refresh = "", "", False
    if stage == "review":
        info = '<div class="note warn">This list isn\'t finalized yet.</div>'
        buttons = f'<a class="b" href="/admin/review?date={date}">Go to review</a>'
    elif stage == "finalized":
        info = f'<div class="note warn">This is the final list. Publish makes the videos and audio from exactly these stories, then it goes live at <b>{e(when)}</b>{" (that time has passed, so as soon as it is ready)" if late else ""}.</div>'
        disabled = bool(job)
        ed_info, ed_buttons, _, gate = editorial or ("", "", "", True)
        info += ed_info
        buttons = (form("/publish", f"Publish these {len(stories)} stories", extra="") if gate else '<button class="b" disabled title="Import the paper file or publish without it">Publish</button>') + form("/reopen", "Back to review", "b g") + ed_buttons
        if disabled:
            info += f'<div class="note warn">Another job is running ({e(job["kind"])}). Publish when it finishes.</div>'
    elif stage == "building":
        refresh = True
        link = f' <a href="/admin/log?job={job["id"]}">Watch the log</a>.' if job else ""
        info = f'<div class="note warn">In the publish stage: making videos and audio. This takes a while, and the list can no longer change.{link}</div>'
    elif stage == "failed":
        info = f'<div class="note bad">{e(row["error"] or "Something failed.")}</div>' + (editorial[0] if editorial else "")
        buttons = form("/retry", "Try again") + form("/reopen", "Back to review", "b g") + (editorial[1] if editorial else "")
    elif stage == "ready" and row and row["go_now"]:
        refresh = True
        info = '<div class="note ok">Going live now. The page updates by itself.</div>'
    elif stage == "ready":
        info = f'<div class="note ok">Ready. {"<b>On hold:</b> it will not go out until you release it." if held else f"Goes live at <b>{e(when)}</b>, then the email goes out."}</div>'
        buttons = form("/publish-now", "Publish now", confirm="Put this issue on the site and email subscribers now?") + (form("/hold", "Release hold", "b g", '<input type="hidden" name="held" value="0">') if held else form("/hold", "Hold", "b g", '<input type="hidden" name="held" value="1">')) + form("/reopen", "Back to review", "b g", confirm="Reopen the list? Finished videos are kept only if the same story stays at the same rank.")
    elif stage == "live":
        sent = f" Emailed {ist(row['emailed_at'])}." if row and row["emailed_at"] else ""
        info = f'<div class="note ok">This issue is live.{sent}</div>'
    stats = ""
    if row and row["stats"]:
        stats = '<p class="sub">Last build: ' + e(", ".join(f"{k} {v}" for k, v in json.loads(row["stats"]).items())) + (f'. Languages: {e(row["languages"])}.' if row["languages"] else ".") + "</p>"
    items = "".join(f'<tr><td class="n">{n}</td><td>{f"""<a href="{safe_link(s["link"])}" target="_blank" rel="noopener noreferrer">{e(s["title"])}</a>"""}</td><td>{e(s["section"])}</td><td>{e(s["source"])}</td></tr>' for n, s in enumerate(stories, 1)) or '<tr><td colspan="4" class="empty">No list for this date.</td></tr>'
    table = editorial[2] if editorial and editorial[2] else f'<div class="card wrap"><table><tr><th class="n">#</th><th>Story</th><th>Section</th><th>Source</th></tr>{items}</table></div>'
    body = f"""{notes(message, error)}<div class="row" style="justify-content:space-between"><div><h1>Publish: {day(date)}</h1><p class="sub">{len(stories)} stories</p></div>{date_links(date, "/final")}</div>{steps(stage)}{info}{stats}<div class="row" style="margin-bottom:14px">{buttons}</div>
{table}"""
    return shell("Publish", "final", body, date, refresh=refresh)


LIST_JS = r"""(function(){const f=document.getElementById("list-in"),o=document.getElementById("list-out");f.addEventListener("change",function(){const x=f.files[0];if(!x)return;o.hidden=false;o.textContent="Reading "+x.name+"…";
fetch("/admin/email/import",{method:"POST",headers:{"Content-Type":"text/csv"},body:x}).then(function(r){return r.json().catch(function(){return{error:"The server answered "+r.status+"."}})}).then(function(a){o.textContent=a.message||a.error||"That did not work.";f.value="";if(a.ok)setTimeout(function(){location.reload()},2500)}).catch(function(){o.textContent="Could not reach the server."})})})()"""


READERS_JS = r"""(function(){var dn=null;try{dn=new Intl.DisplayNames(["en"],{type:"region"})}catch(e){}
document.querySelectorAll("[data-cc]").forEach(function(el){var c=el.getAttribute("data-cc");if(!c)return;var n=c;try{n=(dn&&dn.of(c))||c}catch(e){}
var f=String.fromCodePoint.apply(null,c.split("").map(function(x){return 127397+x.charCodeAt(0)}));el.textContent=f+" "+n});
document.querySelectorAll("form[data-confirm]").forEach(function(f){f.addEventListener("submit",function(ev){if(!confirm(f.getAttribute("data-confirm")))ev.preventDefault()})})})()"""


def _flag(code: str, empty: str = "Not known") -> str:
    return f'<span data-cc="{e(code)}">{e(code)}</span>' if code else f'<span class="hint">{e(empty)}</span>'


def readers_page(over: dict, lst: dict, mail_ready: bool, date: str, message: str, error: str, **_) -> str:
    """Everyone who signed up: counts by status and by country, a searchable list, and block / unblock."""
    from .readers import LABEL, STATUS_ORDER
    cur = {"status": lst["status"], "country": lst["country"], "q": lst["q"]}
    link = lambda **kw: "/admin/readers?" + "&".join(f"{k}={_quote(str(v))}" for k, v in {**cur, **kw}.items() if v not in ("", None))
    stats = "".join(f'<a class="stat{" on" if lst["status"] == k else ""}" href="{link(status="" if lst["status"] == k else k, page=1)}"><span>{e(LABEL[k])}</span><b>{over["status"][k]:,}</b></a>' for k in STATUS_ORDER)
    note = ""
    if not mail_ready:
        note = '<div class="note warn"><b>Mail is not set up on this server.</b> New readers are subscribed immediately, but daily emails cannot go out until SMTP is configured.</div>'
    by_country = "".join(
        f'<tr><td><a href="{link(country=c["c"] or "none", page=1)}">{_flag(c["c"], "No country given")}</a></td><td class="n">{c["confirmed"]:,}</td><td class="n">{c["total"]:,}</td></tr>' for c in over["countries"]
    ) or '<tr><td colspan="3" class="empty">Nobody has signed up yet.</td></tr>'
    hidden = "".join(f'<input type="hidden" name="{k}" value="{e(str(v))}">' for k, v in {**cur, "page": lst["page"]}.items() if v not in ("", None))

    def acts(r) -> str:
        def form(action, label, cls, ask=""):
            return (f'<form method="post" action="/admin/readers/{action}" class="inl"{f" data-confirm={chr(34)}{e(ask)}{chr(34)}" if ask else ""}>'
                    f'<input type="hidden" name="email" value="{e(r["email"])}">{hidden}<button class="b {cls}">{label}</button></form>')
        out = []
        if r["status"] in ("confirmed", "unsubscribed"):
            out.append(form("block", "Block", "danger", f"Block {r['email']}? They will never be emailed and cannot sign up again."))
        if r["status"] == "blocked":
            out.append(form("unblock", "Unblock", "g", f"Unblock {r['email']}? They go back to unsubscribed and must sign up again themselves."))
        return "".join(out)

    rows = "".join(
        f'<tr><td>{e(r["email"])}</td><td>{_flag(r["country"] or "")}</td><td>{e(r["timezone"] or "")}</td><td><span class="tag st-{e(r["status"])}">{e(LABEL.get(r["status"], r["status"]))}</span></td>'
        f'<td>{ist(r["created_at"])}</td><td>{ist(r["confirmed_at"])}</td><td class="n">{r["sent"] or 0}</td><td class="acts">{acts(r)}</td></tr>' for r in lst["rows"]
    ) or '<tr><td colspan="8" class="empty">No one matches.</td></tr>'
    options = '<option value="">Any country</option><option value="none"' + (" selected" if lst["country"] == "none" else "") + ">No country given</option>" + "".join(
        f'<option value="{e(c["c"])}"{" selected" if lst["country"] == c["c"] else ""} data-cc="{e(c["c"])}">{e(c["c"])}</option>' for c in over["countries"] if c["c"])
    pager = ""
    if lst["pages"] > 1:
        pager = (f'<p class="hint" style="margin-top:10px">Page {lst["page"]} of {lst["pages"]} · {lst["total"]:,} readers ' +
                 (f'<a href="{link(page=lst["page"] - 1)}">Previous</a> ' if lst["page"] > 1 else "") + (f'<a href="{link(page=lst["page"] + 1)}">Next</a>' if lst["page"] < lst["pages"] else "") + "</p>")
    filt = (f'<form method="get" action="/admin/readers" class="row"><input type="text" name="q" value="{e(lst["q"])}" placeholder="Search an email address" style="max-width:260px">'
            f'<select name="status"><option value="">Any status</option>' + "".join(f'<option value="{k}"{" selected" if lst["status"] == k else ""}>{e(LABEL[k])}</option>' for k in STATUS_ORDER) +
            f'</select><select name="country" id="rd-country">{options}</select><button class="b g">Show</button><a class="hint" href="/admin/readers">Clear</a></form>')
    body = f"""{notes(message, error)}<h1>Readers</h1><p class="sub">Everyone who signed up for the daily email: {over["total"]:,} in all. <b>Subscribed</b> readers are emailed in their own morning. Anyone who clicks Unsubscribe in an email stops at once, and a blocked address is never emailed and can never sign up again.</p>{note}
<div class="stats">{stats}</div>
<div class="card"><h2>Readers</h2>{filt}<div class="wrap"><table><tr><th>Email</th><th>Country</th><th>Time zone</th><th>Status</th><th>Signed up</th><th>Active since</th><th class="n">Issues sent</th><th></th></tr>{rows}</table></div>{pager}</div>
<div class="card"><h2>Block an address</h2><p class="hint" style="font-size:13.5px;margin-bottom:8px">For an address that caused a problem, or one you never want on the list. It does not need to be on the list already.</p>
<form method="post" action="/admin/readers/block" class="row" data-confirm="Block this address? It will never be emailed and cannot sign up again."><input type="email" name="email" required placeholder="name@example.com" style="max-width:300px"><button class="b danger">Block</button></form></div>
<div class="card"><h2>By country</h2><div class="wrap"><table><tr><th>Country</th><th class="n">Subscribed</th><th class="n">Signed up</th></tr>{by_country}</table></div><p class="hint">{over["no_zone"]:,} reader{"s" if over["no_zone"] != 1 else ""} without a saved time zone are emailed in their country's time zone, or the publish time zone when no country is known.</p></div>
<div class="card"><h2>Take the list with you</h2><div class="row"><a class="b" href="/admin/email/subscribers.csv">Download subscribers.csv</a><a class="b g" href="/admin/email/send-log.csv">Download send-log.csv</a><a class="hint" href="/admin/email#list-file">Import a file</a></div></div>
<script>{READERS_JS}</script>"""
    css = "<style>.stats{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}.stat{display:block;background:var(--paper);border:1px solid var(--rule);border-radius:8px;padding:8px 12px;text-decoration:none;color:inherit;min-width:120px}.stat span{display:block;font-size:12px;color:var(--muted)}.stat b{font:600 20px Georgia,serif}.stat.on{border-color:#1d1b18;box-shadow:0 0 0 1px #1d1b18}form.inl{display:inline}.b.danger{background:#9b3a26;color:#fff}.tag.st-confirmed{background:#d7e8dc;color:#215a39}.tag.st-blocked,.tag.st-complained,.tag.st-bounced{background:#f6dcd6;color:#7c2b1b}.tag.st-pending{background:#f5e8c8;color:#7a5a12}td.acts{white-space:nowrap}</style>"
    return shell("Readers", "readers", css + body, date)


def email(subs, sends, failures, mail_ready, has_issue, date, stage, settings, row, job, now, message, error, delivery=None) -> str:
    status = '<div class="note ok">Mail is set up.</div>' if mail_ready else """<div class="note warn"><b>Mail is not set up, so nothing can be sent.</b> On the server set BOUGHT_SMTP_HOST and BOUGHT_SMTP_FROM, plus BOUGHT_SMTP_USER, BOUGHT_SMTP_PASS and BOUGHT_SMTP_PORT if your service needs them, then restart. People can still subscribe immediately.</div>"""
    site = "" if settings["site_url"] else '<div class="note warn">Set the site address in <a href="/admin/settings">Settings</a> too: email links need it.</div>'
    send_rows = "".join(f'<tr><td><a href="/admin/email?date={quote(s["issue"])}">{e(s["issue"])}</a></td><td class="n">{s["sent"] or 0}</td><td class="n">{s["failed"] or 0}</td></tr>' for s in sends) or '<tr><td colspan="3" class="empty">No issue emailed yet.</td></tr>'
    fail_rows = "".join(f'<tr><td>{e(f["issue"])}</td><td>{e(f["email"])}</td><td>{e(f["error"] or "")}</td></tr>' for f in failures)
    from .readers import LABEL
    sub_rows = "".join(f'<tr><td>{e(s["email"])}</td><td>{e(s["country"] or "")}</td><td>{e(s["timezone"] or "")}</td><td>{e(LABEL.get(s["status"], s["status"]))}</td><td>{ist(s["created_at"])}</td><td>{ist(s["confirmed_at"])}</td></tr>' for s in subs) or '<tr><td colspan="6" class="empty">No subscribers yet.</td></tr>'
    recipient_panel = ''
    if delivery is not None:
        states = {'sent': 'Sent', 'sending': 'Sending', 'failed': 'Failed', 'waiting': 'Waiting', 'excluded': 'Not subscribed'}
        recipient_rows = []
        for s in delivery['rows']:
            state = s['delivery_status'] or ('waiting' if s['status'] == 'confirmed' else 'excluded')
            recipient_rows.append(f'<tr><td>{e(s["email"])}</td><td>{e(LABEL.get(s["status"], s["status"]))}</td><td>{e(states.get(state, state))}</td><td>{ist(s["delivery_at"])}</td><td>{e(s["delivery_error"] or "")}</td></tr>')
        summary = ' · '.join(f'{label}: {delivery["counts"].get(state, 0):,}' for state, label in states.items())
        link = lambda n: f'/admin/email?date={quote(date)}&amp;q={quote(delivery["q"])}&amp;page={n}'
        pager = (f'<a href="{link(delivery["page"]-1)}">Previous</a> ' if delivery['page'] > 1 else '')
        pager += f'Page {delivery["page"]} of {delivery["pages"]} · {delivery["total"]:,} matching addresses'
        if delivery['page'] < delivery['pages']:
            pager += f' <a href="{link(delivery["page"]+1)}">Next</a>'
        recipient_panel = f'''<div class="card" id="issue-recipients"><h2>Newsletter delivery · {e(date)}</h2><p>{summary}</p>
<p class="hint">Sent means accepted by the mail service, not a confirmed inbox delivery. Every subscribed address is eligible; unsubscribed, blocked, bounced and spam-reporting addresses are excluded. Failed sends retry automatically without resending successful mail.</p>
<form method="get" action="/admin/email" class="row"><label>Issue <input type="date" name="date" value="{e(date)}" required></label><label>Find email <input type="search" name="q" value="{e(delivery['q'])}"></label><button class="b g">Show recipients</button></form>
<div class="wrap"><table><tr><th>Address</th><th>Subscription</th><th>This issue</th><th>Last attempt</th><th>Error</th></tr>{''.join(recipient_rows) or '<tr><td colspan="5">No matching addresses.</td></tr>'}</table></div><p>{pager}</p></div>'''
    schedule = ('Every subscribed address gets the newsletter when the newspaper is published.' if settings['mail_mode'] == 'at_publish'
                else "Each subscriber gets the issue in their own morning (their time zone, else their country's).")
    tools = f"""<div class="card"><h2>The email</h2><div class="row"><a class="b g" href="/admin/email/preview" target="_blank" rel="noopener">Preview the latest issue's email</a></div>
<form method="post" action="/admin/email/test" style="margin-top:12px"><input type="hidden" name="date" value="{date}"><label for="to">Send a test to</label><div class="row"><input id="to" type="email" name="to" required placeholder="you@company.com"><button class="b g"{"" if mail_ready else " disabled"}>Send test</button></div></form>
<form method="post" action="/admin/email/retry" style="margin-top:12px"><input type="hidden" name="date" value="{date}"><button class="b g"{"" if mail_ready and stage == "live" else " disabled"}>Send {day(date)} to anyone not sent yet</button><p class="hint">Never sends the same issue to the same person twice.</p></form></div>""" if has_issue else ""
    backup = f"""<div class="card" id="list-file"><h2>Mailing list file <small>download it, keep it, import it back</small></h2>
<p class="hint" style="font-size:13.5px;margin-bottom:12px">Every subscriber with everything we know about them (address, status, country, time zone, signup date, unsubscribe token), and the log of who got which issue. Keep a copy off this server: if it is lost, import these two files into a new one and the list comes back, without anyone getting an old issue again. Importing only adds people: someone already here, or who unsubscribed, bounced or complained, is never changed back. The whole server (every database, issues, videos) is under <a href="/admin/dashboard#copy">Keep a copy</a> on the dashboard.</p>
<div class="row"><a class="b" href="/admin/email/subscribers.csv">Download subscribers.csv</a><a class="b g" href="/admin/email/send-log.csv">Download send-log.csv</a></div>
<h3 class="h3" style="margin-top:18px">Import a file</h3>
<div class="row"><input type="file" id="list-in" accept=".csv,text/csv"></div><p class="hint" id="list-out" style="margin-top:8px" hidden></p>
<script>{LIST_JS}</script></div>"""
    body = f"""{notes(message, error)}<h1>Email</h1><p class="sub">{schedule}</p>{status}{site}{recipient_panel}{tools}{backup}
<div class="card"><h2>Sent</h2><div class="wrap"><table><tr><th>Issue</th><th class="n">Sent</th><th class="n">Failed</th></tr>{send_rows}</table></div>{f'<h2 style="margin-top:16px">Failures</h2><div class="wrap"><table><tr><th>Issue</th><th>Address</th><th>Why</th></tr>{fail_rows}</table></div>' if fail_rows else ""}</div>
<div class="card"><h2>Subscribers <small><a href="/admin/readers">open the Readers page for everyone, by country, with block</a></small></h2><div class="wrap"><table><tr><th>Address</th><th>Country</th><th>Time zone</th><th>Status</th><th>Signed up</th><th>Active since</th></tr>{sub_rows}</table></div></div>"""
    return shell("Email", "email", body, date)


def money(minor) -> str:
    return f"${int(minor or 0) / 100:,.0f}"


def points(minor) -> str:
    n = int(minor or 0) // 100
    return f"{n:,} point" + ("" if n == 1 else "s")


def ads_page(running, status, data, date, stage, settings, row, job, now, message, error) -> str:
    if not running:
        body = '<h1>Ads</h1><div class="note warn">The backend is not running. Run <code>npm install</code> in <code>backend/</code>, then restart the server.</div>'
        return shell("Ads", "ads", notes(message, error) + body, date)
    if not status.get("live"):
        missing = "".join(f"<li><code>{e(str(k))}</code></li>" for k in status.get("missing", []))
        body = f"""<h1>Ads</h1><div class="note warn">Not connected yet, so the Advertise page is still running its simulation: nothing real can be bid, recorded or paid for.</div>
<div class="card"><h2>Still needed in backend/.env</h2><ul>{missing}</ul><p class="hint">Payments are separate. Stripe: {"ready" if status.get("providers", {}).get("stripe") else "not set"}. Razorpay: {"ready" if status.get("providers", {}).get("razorpay") else "not set"}.</p></div>"""
        return shell("Ads", "ads", notes(message, error) + body, date)
    sold = "".join(f'<tr><td>{day(str(s["issue"])[:10])}</td><td>{e(s["spot"])}</td><td>{points(s["price_minor"])}</td><td>{e(s["status"])}</td><td>{e(s["invoice"])}</td></tr>' for s in data.get("sold") or [])
    sold = f'<div class="card"><h2>Sold</h2><table><tr><th>Issue</th><th>Spot</th><th>Price</th><th>Status</th><th>Invoice</th></tr>{sold}</table></div>' if sold else ""
    money_out = "".join(f"""<tr><td>{points(w["amount_minor"])} = {money(w["amount_minor"])}</td><td>{e(str(w["requested_at"])[:16])}</td><td><form method="post" action="/admin/ads/withdrawal"><input type="hidden" name="id" value="{e(str(w["id"]))}"><button class="b g">Mark as paid</button></form></td></tr>""" for w in data.get("withdrawals") or [])
    money_out = f'<div class="card"><h2>Withdrawals to pay by hand</h2><table><tr><th>Amount</th><th>Asked</th><th></th></tr>{money_out}</table></div>' if money_out else ""
    body = f"""{notes(message, error)}<h1>Ads</h1><p class="sub">Bidding for an issue closes at 05:45 UTC (05:50 at the latest after late bids). The 10 minutes before it goes live at 06:00 UTC are yours. Winning ads go out with the issue when their video or picture is ready; a winner whose ad isn't ready gets its points back.</p>{money_out}{sold or '<div class="card empty">Nothing has sold yet.</div>'}"""
    return shell("Ads", "ads", body, date)


def settings_page(date, stage, settings, row, job, now, message, error) -> str:
    zone = "".join(f'<option{" selected" if z == settings["publish_zone"] else ""}>{z}</option>' for z in dk.ZONES)
    body = f"""{notes(message, error)}<h1>Settings</h1><form method="post" action="/admin/settings" class="card"><input type="hidden" name="date" value="{date}">
<label for="t">Publish time</label><div class="row"><input id="t" type="time" name="publish_time" value="{e(settings["publish_time"])}" required><select name="publish_zone" aria-label="Time zone">{zone}</select></div><p class="hint">Each issue goes live at this time in the selected time zone. Newsletter delivery follows the email schedule.</p>
<label for="n">Stories per issue</label><input id="n" type="number" min="1" name="target_stories" value="{e(settings["target_stories"])}"><p class="hint">The count you aim for on the Review page. The rules' section sizes are in pipeline/brief.yaml.</p>
<label for="rh">Reader hours after publishing</label><input id="rh" type="number" min="0" max="20" name="reader_hours" value="{e(settings["reader_hours"])}"><p class="hint">For this many hours after the paper goes out, the server keeps its power for readers: automatic fetching and translating wait, and start once it is quiet. Your own clicks (Fetch news now, Publish) still run at once, at low priority.</p>
<label for="f">Fetch news every (minutes)</label><input id="f" type="number" min="0" name="auto_fetch_minutes" value="{e(settings["auto_fetch_minutes"])}"><p class="hint">0 is off: it only fetches when you click Fetch news now. At least 15 otherwise.</p>
<label for="s">Site address</label><input id="s" type="url" name="site_url" value="{e(settings["site_url"])}" placeholder="https://yourdomain.com"><p class="hint">Used in email links and share links.</p>
<label for="a">Postal address for the email footer</label><input id="a" type="text" name="mail_address" value="{e(settings["mail_address"])}"><p class="hint">Bulk-mail rules in many countries ask for one.</p>
<p style="margin:16px 0 0"><button class="b">Save</button></p></form>"""
    return shell("Settings", "settings", body, date)


def log_page(job, text, date, stage, settings, row, now, message, error) -> str:
    title = f'{e(job["kind"])} · {ist(job["started_at"])} · {e(job["status"])}' if job else "No such job"
    return shell("Log", "home", f'<h1>{title}</h1><pre>{e(text) or "Nothing written yet."}</pre>', date, refresh=bool(job and job["status"] == "running"))


# ---------- pages for readers ----------

def _plain(title: str, inner: str) -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>{e(title)}</title><style>{CSS}</style></head><body><div class="login"><h1>Bought<span style="color:var(--red)">.</span></h1><div class="card">{inner}</div></div></body></html>"""


def mail_page(action: str, token: str) -> str:
    """Old confirmation links are informational; unsubscribe still requires a click so scanners cannot trigger it."""
    if action == "confirm":
        return _plain("Subscription", '<p>Subscriptions are active as soon as you sign up. No confirmation is needed.</p><p><a href="/">Read today\'s issue</a></p>')
    return _plain("Unsubscribe", f'<p>Stop the daily issue going to this address?</p><form method="post" action="/unsubscribe?t={quote(token)}"><button class="b">Unsubscribe</button></form>')


def mail_done(action: str, ok: bool) -> str:
    if not ok:
        return _plain("Link not valid", "<p>This link isn't valid any more.</p>")
    return _plain("Done", '<p>You\'re subscribed. The next issue will reach you.</p><p><a href="/">Read today\'s issue</a></p>' if action == "confirm" else '<p>You\'re unsubscribed. No more issues will be sent.</p><p><a href="/">Back to the paper</a></p>')
