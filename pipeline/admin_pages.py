"""The admin page's HTML. Everything from a feed is escaped: headlines are untrusted text."""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape as e
from urllib.parse import quote as _quote

from . import desk as dk

def quote(v) -> str:
    return _quote(str(v), safe="")


def safe_link(url: str) -> str:
    return e(url) if str(url).startswith(("https://", "http://")) else "#"


def utc(value) -> str:
    """A stored time, as the desk shows it: always UTC (the owner, 1 January 2027)."""
    if not value:
        return "–"
    try:
        d = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return e(str(value))
    return d.strftime("%d %b %H:%M UTC")


def day(date: str) -> str:
    d = datetime.strptime(date, "%Y-%m-%d")
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b')}"


CSS = """
:root{--ink:#16181d;--muted:#667085;--rule:#e4e7ec;--paper:#fff;--desk:#fff;--soft:#f5f6f8;--red:#b4432b;--green:#2f7a4f;--amber:#a3730c}
*{box-sizing:border-box}body{margin:0;background:var(--desk);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif}
a{color:inherit}header.top{position:sticky;top:0;z-index:40;background:#fff;border-bottom:1px solid var(--rule)}header.top .in{max-width:1120px;margin:0 auto;padding:0 20px;display:flex;gap:4px 22px;align-items:center}
[data-part][aria-busy=true]{opacity:.5;transition:opacity .2s .15s}header.top .utc{background:var(--ink);color:#fff;text-align:center;font-size:13px;line-height:1.2;padding:5px 12px;font-variant-numeric:tabular-nums;letter-spacing:.02em}header.top .utc b{font-size:17px;font-weight:700;font-family:inherit}
header.top b{font:700 21px Georgia,serif}header.top b i{color:#d8513f;font-style:normal}header.top nav{display:flex;gap:4px}
header.top a{padding:16px 12px 14px;border-bottom:2px solid transparent;text-decoration:none;font-size:15px;font-weight:600;color:var(--muted)}header.top a.on{color:var(--ink);border-color:var(--ink)}header.top a:hover{color:var(--ink)}
header.top form{margin-left:auto}header.top button{background:none;border:0;color:var(--muted);padding:8px 0;cursor:pointer;font:inherit;font-size:14px;white-space:nowrap}header.top button:hover{color:var(--ink)}
.subnav{display:flex;gap:6px;overflow-x:auto;margin:0 0 18px;padding-bottom:2px}.subnav a{padding:7px 14px;border-radius:99px;background:var(--soft);text-decoration:none;font-size:14px;font-weight:600;color:#475467;white-space:nowrap}.subnav a.on{background:var(--ink);color:#fff}
main{max-width:1120px;margin:0 auto;padding:18px 20px 60px}h1{font-size:26px;font-weight:700;letter-spacing:-.015em;margin:8px 0 2px}h2{font-size:17px;font-weight:650;margin:0 0 10px}
.sub{color:var(--muted);margin:0 0 14px}.card{background:var(--paper);border:1px solid var(--rule);border-radius:12px;padding:18px;margin-bottom:16px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px}.stat{background:var(--paper);border:1px solid var(--rule);border-radius:10px;padding:12px}
.stat b{display:block;font-size:26px;font-weight:650;line-height:1.15}.stat span{font-size:12.5px;color:var(--muted)}
table{width:100%;border-collapse:collapse;font-size:14px}th{text-align:left;font-weight:600;font-size:12px;color:var(--muted);border-bottom:1px solid var(--rule);padding:6px 8px}td{padding:7px 8px;border-bottom:1px solid #eff1f4;vertical-align:top}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}.wrap{overflow-x:auto}
button.b,a.b{display:inline-block;background:var(--ink);color:#fff;border:0;border-radius:7px;padding:9px 15px;font:600 14px inherit;font-family:inherit;cursor:pointer;text-decoration:none}
button.g,a.g{background:none;color:var(--ink);border:1px solid #d0d5dd;font-weight:500}button.r{background:var(--red)}button:disabled{opacity:.5;cursor:default}.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.note{padding:10px 13px;border-radius:8px;margin-bottom:14px}.ok{background:#e7f6ec;color:#1f5535}.bad{background:#fdecea;color:#8f2517}.warn{background:#fff4d9;color:#6a4d05}
.tag{display:inline-block;padding:0 6px;border-radius:4px;background:#f1f2f5;color:#475467;font-size:11.5px;margin-right:5px}.tag.me{background:#e7f6ec;color:#1f5535}.tag.dev{background:#fdecea;color:#8f2517}
.acts{display:flex;gap:5px;flex-wrap:wrap;justify-content:flex-end;align-items:flex-start}.acts button{border:1px solid #d0d5dd;background:none;border-radius:6px;padding:5px 9px;font:500 12.5px inherit;font-family:inherit;cursor:pointer;white-space:nowrap}
label{display:block;font-size:13px;font-weight:600;margin:10px 0 4px}input,select{font:inherit;padding:8px 10px;border:1px solid #d0d5dd;border-radius:7px;background:#fff;max-width:100%}input[type=text],input[type=email],input[type=url],input[type=password]{width:100%;max-width:420px}.hint{font-size:12.5px;color:var(--muted);margin:3px 0 0}
pre{white-space:pre-wrap;word-break:break-word;font:12px/1.5 ui-monospace,Menlo,monospace;background:#1d1b18;color:#e8e2d4;padding:14px;border-radius:8px;max-height:70vh;overflow:auto}
.empty{color:var(--muted);padding:18px 2px}
details.card>summary,details.more>summary{cursor:pointer;font-weight:650;font-size:16px}details.card[open]>summary{margin-bottom:12px}
@media (max-width:640px){.acts{justify-content:flex-start}main{padding:12px 14px 50px}header.top .in{padding:0 14px;gap:4px 10px}header.top b span{display:none}header.top a{padding:14px 9px 12px}}
"""


# Phones only. It comes last in the page, so it wins over every page's own styles, and nothing here reaches a computer screen.
# A table marked "stack" becomes a list: each row a block, each number with its column's name (data-l) beside it.
PHONE = """@media (max-width:640px){
html{-webkit-text-size-adjust:100%}main{padding:14px 12px 56px}.card{padding:15px 14px;margin-bottom:12px}h1{font-size:24px}
header.top .in{padding:0 8px;gap:0 2px}header.top .in>b{display:none}header.top nav{gap:0;min-width:0;overflow-x:auto}header.top a{padding:15px 8px 13px;font-size:15px;white-space:nowrap}header.top button{padding:14px 4px;font-size:13.5px}
.subnav{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));overflow:visible;margin-bottom:14px}.subnav a{padding:11px 4px;border-radius:10px;text-align:center}
input,select,textarea,textarea.dg{font-size:16px;min-width:0}input,select{min-height:46px}input[type=checkbox]{flex:none;width:22px;height:22px;min-height:0;margin:0}
main .card input:not([type=checkbox]):not([type=radio]),main .filters input,main .filters select,main .card select{width:100%!important;max-width:none!important}
button.b,a.b{display:inline-flex;align-items:center;justify-content:center;min-height:46px;padding:10px 16px;font-size:15px;text-align:center}main>form>button.b,.card>form:not(.row)>button.b,.conn>form:not(.row)>button.b{width:100%;margin-top:12px}.card>form>p>button.b:only-child{width:100%}.card>.row>a.b{flex:1 1 100%}
main form.inline button,.acts button{min-height:44px;padding:8px 13px;font-size:14px}.hint,.hint[style]{font-size:13px}.hint a,a.hint{display:inline-block;padding:10px 0}details.card>summary{padding:8px 0}
label.chk{display:flex;align-items:center;gap:9px;margin:6px 0;font-size:14px}main .card label.chk input[type=number]{flex:none;width:62px!important;margin-left:auto}
.card:not(.wrap)>table{display:block;overflow-x:auto}.card.wrap table{table-layout:fixed}.card.wrap td{overflow-wrap:anywhere}td.hl{min-width:0}td small,td.hl small,.tag,.pill{font-size:12px}
.range a{padding:11px 10px}.kpi em,.kpi span{font-size:12px}.chips{margin-top:12px}.chips a{padding:11px 13px}.filters button.b,.card>form.row>button.b{flex:1}.empty{padding:8px 0}.cw.half{overflow:visible}.cw.half .chart{min-width:0}.cw.half .chart .ax{font-size:20px}
.scale{font-size:12.5px}
.stats{display:grid;grid-template-columns:1fr 1fr}.stat{min-width:0}.toast{bottom:calc(18px + env(safe-area-inset-bottom))}
.wrap:has(>.stack){overflow:visible}.stack,.stack tbody,.stack td{display:block}.stack tr:first-child{display:none!important}.stack tr{display:flex;flex-wrap:wrap;gap:5px 14px;align-items:baseline;padding:13px 0;border-bottom:1px solid var(--rule)}.stack tr:last-child{border-bottom:0}
.stack td,.stack td.n{padding:0;border:0;text-align:left;font-size:13.5px}.stack td[data-l]::before{content:attr(data-l) " ";color:var(--muted);font-size:12.5px}.stack td.hl,.stack td.tx,.stack td.empty{flex:0 0 100%;max-width:none}.stack td.end{flex:0 0 100%}.stack td.end:empty{display:none}
.stack.people tr{display:block;position:relative;min-height:96px;padding-right:128px}.stack.people td{display:inline}.stack.people td:first-child{display:block;margin-right:-38px;font-size:15px;font-weight:600;overflow-wrap:anywhere}
.stack.people td+td+td:not(.st):not(.acts)::before{content:" · " attr(data-l) " "}.stack.people td:nth-child(3),.stack.people td:nth-child(6){display:none}.stack.people td.st{position:absolute;top:13px;right:0}.stack.people td.acts{position:absolute;right:0;bottom:12px;display:flex;flex-wrap:nowrap;gap:4px}.stack.people td.empty{display:block;font-weight:400}
.stack.people .tag{margin:0}.acts .del{display:grid;place-items:center;width:44px;padding:0}
.stack.grid9 tr{display:grid;align-items:stretch;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px}.stack.grid9 td,.stack.grid9 td:first-child{position:static;padding:9px 4px 8px;border-radius:8px;text-align:center;font-size:16px;font-weight:600;background:#f5f6f8;white-space:normal}
.stack.grid9 td:first-child{grid-column:1/-1;padding:0 0 2px;text-align:left;background:none}.stack.grid9 td:first-child small{display:inline;margin-left:8px;font-size:12.5px}.stack.grid9 td[data-l]::before{content:none}.stack.grid9 td[data-l]::after{content:attr(data-l);display:block;font-size:12px;font-weight:400;line-height:1.25;color:#344054}
}@media (max-width:350px){header.top a{padding:15px 5px 13px;font-size:14px}header.top button{font-size:13px}.range a{padding:11px 7px;font-size:13px}}"""


TABS = (("dash", "/dashboard", "Home"), ("structure", "/structure", "Structure"), ("sops", "/sops", "SOPs"), ("social", "/social", "Social"), ("settings", "/settings", "Settings"))
SETTINGS_TABS = (("settings", "/settings", "Times"), ("readers", "/readers", "Emails"), ("sources", "/sources", "Sources"), ("news", "/news", "All news"), ("reports", "/reports", "Reports"), ("algorithm", "/algorithm", "Algorithm"), ("ads", "/ads", "Ads"), ("backup", "/backup", "Backup"))


def _links(items, active: str) -> str:
    return "".join(f'<a href="/admin{p}" class="{"on" if k == active else ""}">{t}</a>' for k, p, t in items)


# The clock at the very top: UTC to the second (the owner, 1 January 2027). The server says what time it is, the page only counts on
# from there, so a phone with a wrong clock still shows the right time.
CLOCK_JS = """(()=>{const el=document.getElementById('utc'),off=Number(el.dataset.at)-Date.now(),D=['Sun','Mon','Tue','Wed','Thu','Fri','Sat'],M=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'],p=n=>String(n).padStart(2,'0');
const tick=()=>{const d=new Date(Date.now()+off);el.textContent=D[d.getUTCDay()]+' '+d.getUTCDate()+' '+M[d.getUTCMonth()]+' '+d.getUTCFullYear()+' · '+p(d.getUTCHours())+':'+p(d.getUTCMinutes())+':'+p(d.getUTCSeconds())};tick();setInterval(tick,250)})();"""


def clock_bar(now: datetime | None = None) -> str:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return (f'<div class="utc">UTC time · <b id="utc" data-at="{int(now.timestamp() * 1000)}">{now.strftime("%a")} {now.day} {now.strftime("%b %Y · %H:%M:%S")}</b></div>'
            f'<script>{CLOCK_JS}</script>')


# A list changes in its place (the owner, 1 January 2027): inside an element marked data-part, a link or a GET form that stays on the
# same page fetches it and swaps only that element. The address changes too, so Back and a reload still work. Anything that
# goes wrong falls back to loading the page. After a swap the page hears a "part" event. A "Show more" link (.pager.more) keeps the reader where they are.
SWAP_JS = """(()=>{let busy=null;const here=u=>u.origin===location.origin&&u.pathname===location.pathname;
async function go(url,push,top){const box=document.querySelector('[data-part]');if(!box)return location.assign(url);if(busy)busy.abort();const mine=busy=new AbortController();box.setAttribute('aria-busy','true');
try{const r=await fetch(url,{signal:mine.signal,credentials:'same-origin'});if(!r.ok||!here(new URL(r.url)))return location.assign(url);
const doc=new DOMParser().parseFromString(await r.text(),'text/html'),fresh=doc.querySelector('[data-part]');if(!fresh)return location.assign(url);
box.replaceWith(fresh);document.title=doc.title;if(push)history.pushState({},'',url);if(top&&fresh.getBoundingClientRect().top<0)fresh.scrollIntoView();document.dispatchEvent(new Event('part'))}
catch(e){if(e.name!=='AbortError')location.assign(url)}}
document.addEventListener('click',e=>{const a=e.target.closest&&e.target.closest('[data-part] a[href]');if(!a||a.target||a.hasAttribute('download')||e.defaultPrevented||e.button||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
const u=new URL(a.href);if(!here(u))return;e.preventDefault();go(u.pathname+u.search,true,!!a.closest('.pager:not(.more)'))});
document.addEventListener('submit',e=>{const f=e.target.closest&&e.target.closest('[data-part] form');if(!f||e.defaultPrevented||(f.getAttribute('method')||'get').toLowerCase()!=='get')return;
const u=new URL(f.action);if(!here(u))return;e.preventDefault();go(u.pathname+'?'+new URLSearchParams(new FormData(f)),true,false)});
addEventListener('popstate',()=>{if(document.querySelector('[data-part]'))go(location.pathname+location.search,false,false)})})();"""


def shell(title: str, active: str, body: str, date="", refresh=False) -> str:
    """Four tabs. Everything that is looked at now and then lives under Settings, which has its own row of links."""
    inside = active in {k for k, *_ in SETTINGS_TABS}
    sub = f'<nav class="subnav" aria-label="Settings">{_links(SETTINGS_TABS, active)}</nav>' if inside else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>{e(title)} · Bought. admin</title>{'<meta http-equiv="refresh" content="10">' if refresh else ''}<style>{CSS}</style></head><body>
<header class="top">{clock_bar()}<div class="in"><b>Bought<i>.</i><span> admin</span></b><nav aria-label="Main">{_links(TABS, "settings" if inside else active)}</nav><form method="post" action="/admin/logout"><button>Sign out</button></form></div></header><main>{sub}{body}</main><style>{PHONE}</style><script>{SWAP_JS}</script></body></html>"""


def notes(message="", error="") -> str:
    return (f'<div class="note ok">{e(message)}</div>' if message else "") + (f'<div class="note bad">{e(error)}</div>' if error else "")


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


LIST_JS = r"""(function(){const f=document.getElementById("list-in"),o=document.getElementById("list-out");f.addEventListener("change",function(){const x=f.files[0];if(!x)return;o.hidden=false;o.textContent="Reading "+x.name+"…";
fetch("/admin/readers/import",{method:"POST",headers:{"Content-Type":"text/csv"},body:x}).then(function(r){return r.json().catch(function(){return{error:"The server answered "+r.status+"."}})}).then(function(a){o.textContent=a.message||a.error||"That did not work.";f.value="";if(a.ok)setTimeout(function(){location.reload()},2500)}).catch(function(){o.textContent="Could not reach the server."})})})()"""


READERS_JS = r"""(function(){var dn=null;try{dn=new Intl.DisplayNames(["en"],{type:"region"})}catch(e){}
function dress(){document.querySelectorAll("[data-cc]:not([data-done])").forEach(function(el){var c=el.getAttribute("data-cc");el.setAttribute("data-done","");if(!c)return;var n=c;try{n=(dn&&dn.of(c))||c}catch(e){}
var f=String.fromCodePoint.apply(null,c.split("").map(function(x){return 127397+x.charCodeAt(0)}));el.textContent=f+" "+n+(el.dataset.n?" ("+el.dataset.n+")":"")});count()}
function count(){var pick=document.getElementById("rd-country"),said=document.getElementById("rd-count"),o=pick.selectedOptions[0];said.textContent=(pick.value?o.textContent.replace(/ \([\d,]+\)$/,""):"All countries")+": "+o.dataset.n+" signed up, "+o.dataset.on+" subscribed"}
document.addEventListener("change",function(ev){if(ev.target.id==="rd-country")count()});document.addEventListener("part",dress);dress();
var dlg=document.getElementById("rd-delete");
document.addEventListener("click",function(ev){var b=ev.target.closest("[data-del]");if(!b)return;dlg.querySelector("form").reset();dlg.querySelector("[name=email]").value=b.dataset.del;dlg.querySelector("b").textContent=b.dataset.del;dlg.showModal();dlg.querySelector("[name=password]").focus()});
dlg.querySelector("[data-close]").addEventListener("click",function(){dlg.close()});
document.addEventListener("submit",function(ev){var f=ev.target.closest("form[data-confirm]");if(f&&!confirm(f.getAttribute("data-confirm")))ev.preventDefault()})})()"""


BIN = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9.5 7V4.5h5V7M6 7l1 13h10l1-13M10 11v5.5M14 11v5.5"/></svg>'


def _flag(code: str, empty: str = "Not known") -> str:
    return f'<span data-cc="{e(code)}">{e(code)}</span>' if code else f'<span class="hint">{e(empty)}</span>'


def _newsletter_status(info: dict, subscribers: int, mode: str) -> str:
    limits, latest = info["limits"], info["latest"]
    body = ['<section class="card" id="newsletter-delivery"><h2>Newsletter delivery</h2>',
            '<div class="row" style="align-items:flex-start;gap:12px"><div style="flex:1 1 300px;overflow-wrap:anywhere">',
            f'Configured for <b>{e(info["provider"])}</b> · {e(info["sender"])}']
    if mode not in ("morning", "at_publish"):
        body.append('<div class="note warn">Automatic newsletter delivery is off.</div>')
    if latest:
        line = f'{e(latest["issue"])} · {latest["sent"]:,} sent'
        if latest["failed"]:
            line += f' · {latest["failed"]:,} failed'
        if latest["pending"]:
            line += f' · {latest["pending"]:,} awaiting a mail server receipt'
        body.append(f'<p class="hint">Latest send · {line}</p>')
    body.append('</div><div style="flex:1 1 370px">')
    if limits:
        window = "Rolling 24 hours" if limits["rolling"] else "UTC day"
        body.append(f'<b>{limits["remaining"]:,} newsletter sends available now</b>'
                    f'<p class="hint">{window} · {limits["day_left"]:,} of {limits["day_max"]:,} left'
                    f' &nbsp; UTC month · {limits["month_left"]:,} of {limits["month_max"]:,} left</p>')
        if subscribers > min(limits["day_max"], limits["month_max"]):
            body.append('<div class="note warn">The list exceeds the sending allowance for one full issue.</div>')
        elif subscribers > limits["sustainable"]:
            body.append(f'<div class="note warn">At the current list size, daily sends for a full month would exceed the monthly limit. '
                        f'This month’s allowance covers {limits["sustainable"]:,} readers every day.</div>')
    else:
        body.append('<div class="note warn">Check the server’s sending limits. Delivery is paused.</div>')
    body.append('<p class="hint">Bought sets these limits. Signups use no email allowance.</p></div></div></section>')
    return "".join(body)


def readers_page(over: dict, lst: dict, mail_ready: bool, delete_ready: bool, date: str, message: str, error: str,
                 delivery=None, **extra) -> str:
    """Everyone who signed up: the list as a file, counts by status, a searchable list, and delete / block / unblock."""
    from .readers import LABEL, STATUS_ORDER
    cur = {"status": lst["status"], "country": lst["country"], "q": lst["q"]}
    link = lambda **kw: "/admin/readers?" + "&".join(f"{k}={_quote(str(v))}" for k, v in {**cur, **kw}.items() if v not in ("", None))
    stats = "".join(f'<a class="stat{" on" if lst["status"] == k else ""}" href="{link(status="" if lst["status"] == k else k, page=1)}"><span>{e(LABEL[k])}</span><b>{over["status"][k]:,}</b></a>' for k in STATUS_ORDER)
    note = ""
    if not mail_ready:
        note = '<div class="note warn"><b>Mail is not set up on this server.</b> New readers are subscribed immediately, but daily emails cannot go out until SMTP is configured.</div>'
    elif delivery:
        note = _newsletter_status(delivery, over["status"]["confirmed"], extra["settings"]["mail_mode"])
    files = """<div class="card" id="list-file"><h2>Mailing list file</h2><div class="row"><a class="b" href="/admin/readers/subscribers.csv">Download subscribers.csv</a><a class="b g" href="/admin/readers/send-log.csv">Download send-log.csv</a></div>
<label for="list-in">Import a file</label><input type="file" id="list-in" accept=".csv,text/csv"><p class="hint" id="list-out" role="status" style="margin-top:8px" hidden></p>
<p class="hint" style="margin-top:8px">Importing only adds people. Anyone already here, or who unsubscribed or was blocked, stays as they are.</p></div>"""
    hidden = "".join(f'<input type="hidden" name="{k}" value="{e(str(v))}">' for k, v in {**cur, "page": lst["page"]}.items() if v not in ("", None))

    def acts(r) -> str:
        def form(action, label, cls, ask=""):
            return (f'<form method="post" action="/admin/readers/{action}" class="inl"{f" data-confirm={chr(34)}{e(ask)}{chr(34)}" if ask else ""}>'
                    f'<input type="hidden" name="email" value="{e(r["email"])}">{hidden}<button class="b {cls}">{label}</button></form>')
        out = [f'<button type="button" class="del" data-del="{e(r["email"])}" aria-label="Delete {e(r["email"])}" title="Delete">{BIN}</button>']
        if r["status"] in ("confirmed", "unsubscribed"):
            out.append(form("block", "Block", "danger", f"Block {r['email']}? They will never be emailed and cannot sign up again."))
        if r["status"] == "blocked":
            out.append(form("unblock", "Unblock", "g", f"Unblock {r['email']}? They go back to unsubscribed and must sign up again themselves."))
        return "".join(out)

    rows = "".join(
        f'<tr><td>{e(r["email"])}</td><td>{_flag(r["country"] or "")}</td><td>{e(r["timezone"] or "")}</td><td class="st"><span class="tag st-{e(r["status"])}">{e(LABEL.get(r["status"], r["status"]))}</span></td>'
        f'<td data-l="Signed up">{utc(r["created_at"])}</td><td data-l="Active since">{utc(r["confirmed_at"])}</td><td class="n" data-l="Issues sent">{r["sent"] or 0}</td><td class="acts">{acts(r)}</td></tr>' for r in lst["rows"]
    ) or '<tr><td colspan="8" class="empty">No one matches.</td></tr>'
    nums = lambda total, on: f' data-n="{total:,}" data-on="{on:,}"'
    unknown = next((c for c in over["countries"] if not c["c"]), {"total": 0, "confirmed": 0})
    options = (f'<option value=""{nums(over["total"], over["status"]["confirmed"])}>Any country ({over["total"]:,})</option>'
               f'<option value="none"{" selected" if lst["country"] == "none" else ""}{nums(unknown["total"], unknown["confirmed"])}>No country given ({unknown["total"]:,})</option>' + "".join(
        f'<option value="{e(c["c"])}"{" selected" if lst["country"] == c["c"] else ""} data-cc="{e(c["c"])}"{nums(c["total"], c["confirmed"])}>{e(c["c"])} ({c["total"]:,})</option>' for c in over["countries"] if c["c"]))
    pager = ""
    if lst["pages"] > 1:
        pager = (f'<p class="hint" style="margin-top:10px">Page {lst["page"]} of {lst["pages"]} · {lst["total"]:,} readers ' +
                 (f'<a href="{link(page=lst["page"] - 1)}">Previous</a> ' if lst["page"] > 1 else "") + (f'<a href="{link(page=lst["page"] + 1)}">Next</a>' if lst["page"] < lst["pages"] else "") + "</p>")
    filt = (f'<form method="get" action="/admin/readers" class="row"><input type="text" name="q" value="{e(lst["q"])}" placeholder="Search an email address" style="max-width:260px">'
            f'<select name="status"><option value="">Any status</option>' + "".join(f'<option value="{k}"{" selected" if lst["status"] == k else ""}>{e(LABEL[k])}</option>' for k in STATUS_ORDER) +
            f'</select><select name="country" id="rd-country">{options}</select><button class="b g">Show</button><a class="hint" href="/admin/readers">Clear</a></form><p class="hint" id="rd-count" role="status" style="margin:8px 0 10px;font-size:14px"></p>')
    ask = ('<label for="del-p">Delete password</label><input id="del-p" type="password" name="password" autocomplete="off" required>' if delete_ready else
           '<p class="hint" style="font-size:13.5px">First time: choose the delete password. It will be asked for every time.</p><label for="del-p">New delete password</label>'
           '<input id="del-p" type="password" name="password" autocomplete="new-password" minlength="8" required><label for="del-a">Type it again</label><input id="del-a" type="password" name="again" autocomplete="new-password" minlength="8" required>')
    delete = (f'<dialog id="rd-delete" aria-labelledby="del-h"><h2 id="del-h">Delete this email?</h2><p><b></b> goes off the list for good, with its record of issues sent. They could sign up again; to stop that, use Block instead.</p>'
              f'<form method="post" action="/admin/readers/delete"><input type="hidden" name="email" value="">{hidden}{ask}<div class="row" style="margin-top:16px"><button class="b danger">Delete</button><button type="button" class="b g" data-close>Cancel</button></div></form></dialog>')
    body = f"""{notes(message, error)}<h1>Emails</h1><p class="sub">Everyone who signed up for the daily email: {over["total"]:,} in all. <b>Subscribed</b> readers are emailed in their own morning. Anyone who clicks Unsubscribe in an email stops at once, and a blocked address is never emailed and can never sign up again.</p>{note}
{files}
<div data-part><div class="stats">{stats}</div>
<div class="card"><h2>Readers</h2>{filt}<div class="wrap"><table class="stack people"><tr><th>Email</th><th>Country</th><th>Time zone</th><th>Status</th><th>Signed up</th><th>Active since</th><th class="n">Issues sent</th><th></th></tr>{rows}</table></div>{pager}</div></div>
{delete}
<script>{LIST_JS}</script><script>{READERS_JS}</script>"""
    css = "<style>.acts .b.danger{background:none;color:#8f2517;border:1px solid var(--rule)}.acts .del{border:0;padding:4px 6px;color:#9b3a26;line-height:0}.acts .del:hover{background:#fdecea}.del svg{width:19px;height:19px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}dialog{border:1px solid var(--rule);border-radius:10px;background:var(--paper);color:var(--ink);width:min(400px,calc(100vw - 32px));padding:20px}dialog::backdrop{background:rgba(29,27,24,.45)}dialog b{word-break:break-all}dialog input{width:100%}.stats{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}.stat{display:block;background:var(--paper);border:1px solid var(--rule);border-radius:8px;padding:8px 12px;text-decoration:none;color:inherit;min-width:120px}.stat span{display:block;font-size:12px;color:var(--muted)}.stat b{font-size:20px}.stat.on{border-color:var(--ink);box-shadow:0 0 0 1px var(--ink)}form.inl{display:inline}.b.danger{background:#9b3a26;color:#fff}.tag.st-confirmed{background:#e7f6ec;color:#1f5535}.tag.st-blocked,.tag.st-complained,.tag.st-bounced{background:#fdecea;color:#8f2517}.tag.st-pending{background:#f5e8c8;color:#7a5a12}td.acts{white-space:nowrap}</style>"
    return shell("Emails", "readers", css + body, date)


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


def clock(at: datetime) -> str:
    """One moment, in UTC."""
    return f'{at.astimezone(timezone.utc).strftime("%a %H:%M")} UTC'


def times(date: str, settings: dict) -> list[tuple[str, datetime]]:
    """The moments of one issue, in order."""
    due = dk.due_at(date, settings)
    return [("Starts collecting news", dk.start_at(date, settings)), ("Paper must be ready", due - dk.READY_BEFORE), ("Goes online", due)]


def settings_page(date, stage, settings, row, job, now, message, error) -> str:
    due = dk.due_at(date, settings)
    lead = int(settings["prepare_hours"])
    hours = "".join(f'<option value="{h}"{" selected" if h == lead else ""}>{h} hours before</option>' for h in dk.PREPARE_HOURS)
    line = "".join(f'<div><span>{e(name)}</span><b>{clock(at)}</b></div>' for name, at in times(date, settings))
    moves = (' It follows the clock of the Chatham Islands (New Zealand), so it moves by an hour when their clocks change.' if settings["publish_zone"] == "NZ-CHAT" else "")
    body = f"""<style>.line{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:0 0 6px}}.line div{{background:var(--soft);border-radius:10px;padding:12px 14px}}.line span{{display:block;font-size:13px;color:var(--muted)}}.line b{{font-size:20px}}.line small{{font-weight:400;font-size:13px;color:var(--muted);margin-left:4px}}.set{{max-width:620px}}.set .hint{{margin-bottom:18px;font-size:13.5px}}</style>
{notes(message, error)}<h1>Times</h1><p class="sub">When the paper is made and when readers get it.</p>
<div class="card"><h2>Next paper: {day(date)}</h2><div class="line">{line}</div></div>
<form method="post" action="/admin/settings"><input type="hidden" name="date" value="{date}"><div class="card"><div class="set">
<label for="t">The paper goes online at (UTC)</label><input id="t" type="time" name="publish_utc" value="{due.astimezone(timezone.utc).strftime("%H:%M")}" required><p class="hint">Every day at this time.{moves}</p>
<label for="ph">Start collecting news</label><select id="ph" name="prepare_hours">{hours}</select><p class="hint">Starting later gives fresher news. Starting earlier gives more time to write and make the films. The paper has to be ready {int(dk.READY_BEFORE.total_seconds() // 3600)} hours before it goes online.</p>
<label for="mm">The email arrives at</label><input id="mm" type="time" name="mail_morning" value="{e(settings["mail_morning"])}" required><p class="hint" style="margin-bottom:0">In each reader's own time zone.</p>
<label for="em">Who picks the stories</label><select id="em" name="engine_mode"><option value="on"{" selected" if settings["engine_mode"] == "on" else ""}>The algorithm</option><option value="shadow"{" selected" if settings["engine_mode"] != "on" else ""}>The usual ranking (the algorithm only watches)</option></select><p class="hint">The algorithm takes the best 50 from all collected news, keeps every category in the paper and prepares up to 15 spares. It learns from what readers do. The date, source and duplicate checks are the same either way. A change counts from the next paper that is picked.</p>
<div class="note warn" style="margin:18px 0 0">The writing and the films are made on your Mac. If you change these times, tell Codex too, because its schedule does not change by itself.</div>
</div></div>
<details class="card"><summary>Other settings</summary><div class="set">
<label for="rh">Quiet hours after the paper goes online</label><input id="rh" type="number" min="0" max="20" name="reader_hours" value="{e(settings["reader_hours"])}"><p class="hint">For this many hours the server keeps its power for readers, and other work waits.</p>
<label for="f">Also collect news every (minutes)</label><input id="f" type="number" min="0" name="auto_fetch_minutes" value="{e(settings["auto_fetch_minutes"])}"><p class="hint">0 is off: only the daily collection before each paper runs. At least 15 otherwise.</p>
<label for="s">Site address</label><input id="s" type="url" name="site_url" value="{e(settings["site_url"])}" placeholder="https://yourdomain.com"><p class="hint">Used in email links and share links.</p>
<label for="a">Postal address for the email footer</label><input id="a" type="text" name="mail_address" value="{e(settings["mail_address"])}"><p class="hint">Bulk-mail rules in many countries ask for one.</p></div></details>
<button class="b">Save</button></form>"""
    return shell("Times", "settings", body, date)


def log_page(job, text, date, stage, settings, row, now, message, error) -> str:
    title = f'{e(job["kind"])} · {utc(job["started_at"])} · {e(job["status"])}' if job else "No such job"
    return shell("Log", "dash", f'<h1>{title}</h1><pre>{e(text) or "Nothing written yet."}</pre>', date, refresh=bool(job and job["status"] == "running"))


# ---------- pages for readers ----------

def _plain(title: str, inner: str) -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>{e(title)}</title><style>{CSS}:root{{--ink:#1d1b18;--muted:#6f6a61;--rule:#ddd6c8;--paper:#fbf8f1;--desk:#f0ebe0}}h1{{font-family:Georgia,serif}}</style></head><body><div class="login"><h1>Bought<span style="color:var(--red)">.</span></h1><div class="card">{inner}</div></div></body></html>"""


def mail_page(action: str, token: str) -> str:
    """Old confirmation links are informational; unsubscribe still requires a click so scanners cannot trigger it."""
    if action == "confirm":
        return _plain("Subscription", '<p>Subscriptions are active as soon as you sign up. No confirmation is needed.</p><p><a href="/">Read today\'s issue</a></p>')
    return _plain("Unsubscribe", f'<p>Stop the daily issue going to this address?</p><form method="post" action="/unsubscribe?t={quote(token)}"><button class="b">Unsubscribe</button></form>')


def mail_done(action: str, ok: bool) -> str:
    if not ok:
        return _plain("Link not valid", "<p>This link isn't valid any more.</p>")
    return _plain("Done", '<p>You\'re subscribed. The next issue will reach you.</p><p><a href="/">Read today\'s issue</a></p>' if action == "confirm" else '<p>You\'re unsubscribed. No more issues will be sent.</p><p><a href="/">Back to the paper</a></p>')
