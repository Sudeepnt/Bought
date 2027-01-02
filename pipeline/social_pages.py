"""The desk's Social page: what is going out, what went out, how it did, and what the numbers say works. All text from outside is escaped."""
from __future__ import annotations

import json

from .admin_pages import e, utc, notes, shell
from .social import instagram_delivery, learn, schedule, status as sstat, store

CSS = """<style>
.sp td{font-size:13px}.sp .tx{max-width:520px}.sp td small{display:block;color:var(--muted)}.pill{display:inline-block;padding:0 7px;border-radius:99px;font-size:11.5px;background:#e6e0d2}
.pill.posted{background:#d7e8dc;color:#215a39}.pill.failed{background:#f6dcd6;color:#7c2b1b}.pill.planned{background:#efe3c4;color:#6a4d05}.pill.skipped{background:#e6e0d2;color:#6b665b}
form.inline{display:inline}form.inline button{border:1px solid #bdb5a4;background:none;border-radius:6px;padding:3px 8px;font:500 12.5px inherit;font-family:inherit;cursor:pointer}
.nets{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:8px}.net{background:var(--paper);border:1px solid var(--rule);border-radius:8px;padding:9px 11px}.net b{display:block}
.conns{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:10px}.conn{background:var(--paper);border:1px solid var(--rule);border-radius:8px;padding:10px 12px}.conn b{font-size:15px}
.conn small{display:block;color:var(--muted);margin-top:3px;overflow-wrap:anywhere}.conn .row{margin-top:8px}.conn select,.conn input[type=text]{max-width:100%;width:100%;margin-top:6px}code{font-size:11.5px;background:#eee7d9;padding:0 4px;border-radius:4px;overflow-wrap:anywhere}
.pill.connected{background:#d7e8dc;color:#215a39}.pill.expiring,.pill.reconnect,.pill.app_missing,.pill.keys_missing{background:#f6dcd6;color:#7c2b1b}.pill.not_connected,.pill.submitted{background:#efe3c4;color:#6a4d05}.pill.manual{background:#dfe6ef;color:#2c4160}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px}textarea.dg{width:100%;min-height:130px;font:12.5px/1.45 ui-monospace,Menlo,monospace;border:1px solid #bdb5a4;border-radius:7px;padding:8px;background:#fff}
.daily-networks{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:12px 26px}
.daily-networks h3{font-size:16px;margin:10px 0 4px}.daily-networks ul{list-style:none;padding:0;margin:0}
.daily-networks li{display:grid;grid-template-columns:90px 40px 1fr;align-items:baseline;gap:8px;border-top:1px solid var(--rule);padding:8px 0;font-size:13px}
.daily-networks .pill{text-align:center}.daily-networks small{overflow-wrap:anywhere;color:var(--muted);font-size:13px}
.pill.blocked,.pill.restricted{background:#f6dcd6;color:#7c2b1b}.pill.configured,.pill.sending{background:#efe3c4;color:#6a4d05}
.video-clocks{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,164px),1fr));gap:12px;margin:12px 0}
.video-clocks label{margin:0}.video-clocks input{display:block;width:100%;font-size:16px;margin:6px 0}
</style>"""
NAMES = sstat.LABELS
FEATURE_NAMES = {"style": "text style", "category": "section", "hour": "hour (UTC)", "weekday": "weekday (0 = Monday)", "has_video": "has a video", "has_number": "number in the headline",
                 "len_bucket": "headline length", "position": "story position", "kind": "kind", "platform": "network"}


# A click in the box for the editor's AI selects all of it. It was an onclick on the box itself, which the Admin's security
# rule never ran (inline handlers are refused), so the click did nothing. The script's fingerprint is in server.DESK_CSP.
SELECT_JS = "document.addEventListener('click',e=>{const t=e.target.closest('textarea.dg[readonly]');if(t)t.select()});"

def instagram_authorize(url):
    return shell("Instagram setup", "social", f"""<h1>Confirm Instagram access</h1>
<p class="sub">Only continue as @boughtmediahq. Approve the profile and publishing permissions.</p>
<div class="card"><a class="b" rel="noopener noreferrer" href="{e(url)}">Continue to Instagram</a></div>""")


def instagram_setup(staged, message=""):
    fields = ("""<p>Private key received. Only @boughtmediahq can be connected.</p>
<button class="b" name="action" value="connect">Connect Instagram for publishing</button>""" if staged else """
<label>Zernio API key
<input type="password" autocomplete="new-password" name="relay_key" required maxlength="512" spellcheck="false"></label>
<button class="b">Save to private VPS slot</button>""")
    error = f'<p role="alert">{e(message)}</p>' if message else ""
    return shell("Instagram setup", "social", f"""<h1>Instagram publishing</h1>
<p class="sub">Use the dedicated Bought profile and enable only Accounts and Publishing.
This step leaves the current publisher and queue unchanged.</p>
<div class="card">{error}<form method="post" action="/admin/social/instagram-setup" autocomplete="off">
{fields}</form></div><p><a href="/admin/social">Back to Social</a></p>""")


def instagram_check(result=""):
    """Separate from Social and connections. This check never installs a grant."""
    answer = f'<p role="status">{e(result)} The saved connection is unchanged.</p>' if result else ""
    return shell("Instagram access", "social", f"""<h1>Check Instagram access</h1>
<p class="sub">Verify a grant from Bought Media Publisher for @boughtmediahq.
This checks permissions with Meta. It does not save credentials or publish a post.</p>
<div class="card">{answer}
<form method="post" action="/admin/social/instagram-check" autocomplete="off">
<label>Instagram access token
<input name="system_token" type="password" required maxlength="8192" autocomplete="new-password" spellcheck="false"></label>
<button class="b" type="submit">Check access</button></form></div>
<p><a href="/admin/social">Back to Social</a></p>""")


def _n(v) -> str:
    return "–" if v is None else f"{v:,}"


def _readiness(rows, conns, cfg, latest=None):
    report = sstat.delivery_summary([r["p"] for r in rows], conns, cfg, latest)
    instagram = next((c for c in conns if c["platform"] == "instagram" and c.get("via_zernio")), None)
    connection = f'<p class="hint">Instagram · {e(instagram["detail"])}</p>' if instagram else ""
    def group(title, items):
        lines = "".join(
            f'<li><b>{e(NAMES[p])}</b><span class="pill {"posted" if count == 3 else "planned"}">{count}/3</span>'
            f'<small>{e(detail)}</small></li>' for p, count, detail in items)
        return f'<section><h3>{title} ({len(items)})</h3><ul>{lines}</ul></section>'
    count = report["total"]
    channels = report["channels"]
    return (f'<div class="card" id="social-readiness"><h2>Daily videos · {e(report["issue"] or "No edition yet")}</h2>'
            f'<p>{count} confirmed video {"post" if count == 1 else "posts"} on '
            f'{channels} {"channel" if channels == 1 else "channels"} · {report["scheduled"]} scheduled · '
            f'{report["awaiting"]} awaiting receipts · {report["held"]} on hold</p><div class="daily-networks">'
            f'{group("Delivered all three", report["delivered"])}{group("Still to deliver", report["remaining"])}</div>'
            f'{connection}'
            '<p class="hint">Only distinct videos with receipts count as confirmed. Instagram counts API deliveries only. Manual posts are shown separately. Scheduled totals exclude manual drafts and channels without publishing access.</p></div>')


def _schedule(cfg, release):
    if release is None:
        return ""
    notice = ""
    try:
        times = schedule.clocks(release, cfg["slots"])
    except ValueError:
        times = schedule.clocks(release, store.DEFAULTS["slots"])
        notice = '<p role="alert">Saved times are invalid. Check and save the suggested times below.</p>'
    fields = "".join(
        f'<label>Video {i} · {at:%d %b}<input type="time" name="video_{i}" value="{at:%H:%M}" required></label>'
        for i, at in enumerate(times, 1))
    return f"""<div class="card" id="video-times"><h2>Daily video times · UTC</h2>{notice}
<p>Next regular release · {release:%d %b at %H:%M} UTC. Each connected channel gets one video per slot.</p>
<form method="post" action="/admin/social/settings">
<input type="hidden" name="release_at" value="{release:%H:%M}">
<div class="video-clocks">{fields}</div>
<p class="hint">Choose three times in order from release. The schedule follows the paper if publication moves.
Saving changes future releases only. Posts already queued keep their times.</p>
<button class="b g">Save video times</button></form></div>"""


def page(rows, conns, cfg, analysis, totals, message="", error="", community=None, latest=None, release=None) -> str:
    on = cfg["auto_post"] == "1"
    switch = (f'<form method="post" action="/admin/social/settings" class="row"><input type="hidden" name="auto_post" value="{"0" if on else "1"}">'
              f'<button class="b {"r" if on else ""}">{"Stop posting" if on else "Start posting"}</button> '
              f'<span class="hint">{"Posting is ON for enabled networks with working publishing access." if on else "Posting is OFF: posts are planned and shown here, nothing is sent."}</span></form>')
    ready = _readiness(rows, conns, cfg, latest)

    def row(r):
        """When, where and what. Posting runs by itself on its timetable, so there is nothing to press here."""
        p = r["p"]
        media = json.loads(p["media"] or "{}")
        what = e(media.get("title") or p["text"].replace("{link}", "").strip().split("\n")[0])
        status = f'<span class="pill {p["status"]}">{p["status"]}</span>' + (f'<small>{e(p["error"])}</small>' if p["error"] else "")
        if (p["platform"] == "instagram" and p["status"] == "posted" and p["posted_at"]
                and instagram_delivery.PERMALINK.fullmatch(p["url"] or "") and "/reel/" in p["url"]
                and instagram_delivery.RECEIPT.fullmatch(p["external_id"] or "")):
            flags = json.loads(p["features"])
            manual = flags.get("manual_instagram_upload")
            if manual or flags.get("ig_transport") != "zernio" or flags.get("ig_verified") is True:
                origin = "Manual" if manual else "VPS API"
                status += (f'<small>{origin} · <a href="{e(p["url"])}" target="_blank" '
                           'rel="noopener noreferrer">View Reel</a></small>')
        return (f'<tr><td>{utc(p["posted_at"] or p["scheduled_at"])}</td><td>{NAMES.get(p["platform"], e(p["platform"]))}</td>'
                f'<td class="tx">{what}</td><td class="end">{status}</td></tr>')
    table = "".join(row(r) for r in rows) or '<tr><td colspan="4" class="empty">Nothing planned yet. Posts are planned when an issue goes live.</td></tr>'

    def li(items):
        return "".join(f'<li>{e(FEATURE_NAMES.get(i["feature"], i["feature"]))} = <b>{e(i["value"])}</b>: {i["lift"]:.2f}x <small>({i["n"]} posts)</small></li>' for i in items) or "<li>nothing clear yet</li>"
    top = "".join(f'<li>[{NAMES.get(t["platform"], e(t["platform"]))}] {e(t["text"])} <small>{t["rel"]}x typical · {_n(t["metrics"]["likes"])} likes, {_n(t["metrics"]["shares"])} shares, {t["metrics"]["clicks"]} clicks</small></li>' for t in analysis["top"]) or "<li>no numbers yet</li>"
    controls = ('<form class="inline" method="post" action="/admin/social/plan"><button class="b g">Plan today\'s posts</button></form> '
                '<form class="inline" method="post" action="/admin/social/metrics"><button class="b g">Read numbers now</button></form> '
                '<form class="inline" method="post" action="/admin/social/learn"><button class="b g">Re-learn</button></form>')
    form = "".join(f'<label class="chk"><input type="checkbox" name="enabled_{p}" value="1"{" checked" if cfg[f"enabled_{p}"] == "1" else ""}> {NAMES[p]}, up to <input type="number" name="max_{p}" value="{e(cfg[f"max_{p}"])}" min="0" max="10" style="width:60px"> a day</label>' for p in store.PLATFORMS)
    body = f"""{notes(message, error)}<h1>Social</h1><p class="sub">The three published daily video briefings go to connected networks, with links back to the dated edition. Daily videos shows what is still missing. Post metrics and genuine visits are recorded separately from link-preview robots.</p>
{ready}<div class="card">{switch}<p class="row" style="margin-top:10px">{controls}</p></div>
{_schedule(cfg, release)}
<div class="card" id="posts"><h2>Posts <small>planned and sent by the timetable, nothing to press</small></h2><div class="wrap"><table class="sp stack"><tr><th>When (UTC)</th><th>Network</th><th>What</th><th>Status</th></tr>{table}</table></div></div>
<div class="two"><div class="card"><h2>What works <small>{analysis["posts_scored"]} posts with numbers</small></h2><p class="hint">Better than a typical post on the same network:</p><ul>{li(analysis["best"])}</ul><p class="hint">Worse:</p><ul>{li(analysis["worst"])}</ul>
<p class="hint">Top posts:</p><ol>{top}</ol></div>
<div class="card"><h2>For the editor's AI <small>paste into the daily chat</small></h2><textarea class="dg" readonly>{e(learn.words(analysis))}</textarea></div></div><script>{SELECT_JS}</script>
<div class="card"><h2>Channel settings</h2><form method="post" action="/admin/social/settings"><input type="hidden" name="channels" value="1">{form}
<p class="hint">Share of posts that try something new instead of the best-known choice (0 to 1):</p><input type="text" name="explore" value="{e(cfg["explore"])}" style="max-width:100px"><p style="margin-top:12px"><button class="b">Save</button></p></form></div>"""
    return shell("Social", "social", body).replace("</head>", CSS + "</head>")
