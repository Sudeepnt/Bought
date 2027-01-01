"""The desk's Social page: what is going out, what went out, how it did, and what the numbers say works. All text from outside is escaped."""
from __future__ import annotations

import json

from .admin_pages import e, ist, notes, safe_link, shell
from .social import brand, learn, schedule, status as sstat, store

CSS = """<style>
.sp td{font-size:13px}.sp .tx{max-width:380px;white-space:pre-line}.pill{display:inline-block;padding:0 7px;border-radius:99px;font-size:11.5px;background:#e6e0d2}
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


def _n(v) -> str:
    return "–" if v is None else f"{v:,}"


def _readiness(rows, conns, cfg, latest=None):
    report = sstat.delivery_summary([r["p"] for r in rows], conns, cfg, latest)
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
            '<p class="hint">Only distinct videos with receipts count as confirmed. Scheduled totals exclude manual drafts and channels without publishing access.</p></div>')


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
    return f"""<div class="card" id="video-times"><h2>Daily video times · IST</h2>{notice}
<p>Next regular release · {release:%d %b at %H:%M} IST. Each connected channel gets one video per slot.</p>
<form method="post" action="/admin/social/settings">
<input type="hidden" name="release_ist" value="{release:%H:%M}">
<div class="video-clocks">{fields}</div>
<p class="hint">Choose three times in order from release. The schedule follows the paper if publication moves.
Saving changes future releases only. Posts already queued keep their times.</p>
<button class="b g">Save video times</button></form></div>"""


def page(rows, conns, cfg, analysis, totals, message="", error="", community=None, latest=None, release=None) -> str:
    on = cfg["auto_post"] == "1"
    switch = (f'<form method="post" action="/admin/social/settings" class="row"><input type="hidden" name="auto_post" value="{"0" if on else "1"}">'
              f'<button class="b {"r" if on else ""}">{"Stop posting" if on else "Start posting"}</button> '
              f'<span class="hint">{"Posting is ON for enabled networks with working publishing access." if on else "Posting is OFF: posts are planned and shown here, nothing is sent."}</span></form>')
    STATE = {"connected": "connected", "expiring": "ends soon", "reconnect": "connect again", "app_missing": "needs app keys", "keys_missing": "needs keys", "not_connected": "not connected", "manual": "by hand", "blocked": "blocked", "configured": "Buffer configured"}

    def conn(c):
        p, st = c["platform"], c["state"]
        who = f'<small>{e(c["name"])}</small>' if c["name"] else ""
        detail = f'<small>{e(c["detail"])}</small>' if c["detail"] else ""
        needs = f'<small>Add to the server settings file: {" ".join("<code>" + e(n) + "</code>" for n in c["needs"])}</small>' if c["needs"] else ""
        cb = f'<small>Callback address to register: <code>{e(c["callback"])}</code></small>' if c["callback"] else ""
        btns = ""
        if c["login"] and c["can_connect"]:
            btns += f'<a class="b g" href="/admin/social/connect/{e(c["login"])}">{"Connect again" if st in ("connected", "expiring", "reconnect") else "Connect"}</a> '
        if c.get("awaiting_buffer"):
            btns += '<a class="b g" href="https://publish.buffer.com/settings/channels" target="_blank" rel="noopener noreferrer">Buffer channels</a> '
        if c["can_check"] and (st in ("connected", "expiring", "configured") or c.get("awaiting_buffer") or c.get("meta_hold")):
            btns += f'<form class="inline" method="post" action="/admin/social/check"><input type="hidden" name="platform" value="{p}"><button>Test</button></form> '
        if c["name"] and (st in ('connected','expiring','reconnect') or c.get("meta_hold")):
            btns += f'<form class="inline" method="post" action="/admin/social/disconnect"><input type="hidden" name="platform" value="{p}"><button>Disconnect</button></form>'
        extra = ""
        if p == "youtube" and c.get("can_connect") and not c.get("via_buffer"):
            extra += ('<small>Bought Media Publisher uploads videos to the Bought channel, checks publication and reads video statistics. '
                      '<a href="/privacy.html#youtube">YouTube data and access</a></small>')
        if p=='discord':
            extra += '<form method="post" action="/admin/social/credentials"><input type="hidden" name="platform" value="discord"><label>Incoming webhook URL <input type="password" name="webhook" autocomplete="new-password" data-1p-ignore data-lpignore="true" required></label><button class="b g">Connect and test webhook</button></form>'
        if p=='bluesky':
            extra += '<form method="post" action="/admin/social/credentials"><input type="hidden" name="platform" value="bluesky"><label>Handle <input type="text" name="handle" autocomplete="off" required></label><label>App password <input type="password" name="app_password" autocomplete="new-password" data-1p-ignore data-lpignore="true" required></label><button class="b g">Connect and test Bluesky</button></form>'
        if p == 'instagram':
            from .social import instagram_service
            if instagram_service.operator_id():
                extra += ('<details><summary>Use Bought’s Instagram system user</summary>'
                          '<form method="post" action="/admin/social/credentials" autocomplete="off">'
                          '<input type="hidden" name="platform" value="instagram">'
                          '<label>Meta system user token for @boughtmediahq'
                          '<input type="password" name="system_token" autocomplete="new-password" data-1p-ignore data-lpignore="true" required></label>'
                          '<small>The server checks the app, profile and permissions before saving. '
                          'Scheduled videos can resume after a successful check.</small>'
                          '<button class="b g">Verify and connect Instagram</button></form></details>')
        if c["choices"] and st in ("connected", "expiring"):
            what = {"pinterest": "Board", "facebook": "Page", "instagram": "Account"}.get(p, "Choice")
            opts = "".join(f'<option value="{e(x["id"])}"{" selected" if x["id"] == c["choice"] else ""}>{e(x["name"])}</option>' for x in c["choices"])
            extra += f'<form method="post" action="/admin/social/account" class="row"><input type="hidden" name="platform" value="{p}"><label style="margin:0">{what}</label><select name="choice">{opts}</select><button class="b g">Save</button></form>'
        if p in sstat.PRIVACY and st in ("connected", "expiring"):
            cur = c["fields"].get("privacy") or sstat.PRIVACY[p][0 if p == "tiktok" else 0]
            opts = "".join(f'<option{" selected" if o == cur else ""}>{o}</option>' for o in sstat.PRIVACY[p])
            extra += f'<form method="post" action="/admin/social/account" class="row"><input type="hidden" name="platform" value="{p}"><label style="margin:0">Who can see it</label><select name="privacy">{opts}</select><button class="b g">Save</button></form>'
        return f'<div class="conn"><b>{e(c["label"])}</b> <span class="pill {st}">{STATE[st]}</span>{who}{detail}{needs}{cb}<div class="row">{btns}</div>{extra}</div>'
    nets = "".join(conn(c) for c in conns)
    ready = _readiness(rows, conns, cfg, latest)
    community_name=community['name'] if community else 'Not connected'
    community_panel=f'''<div class="card" id="community-setup"><h2>Discord community · {e(community_name)}</h2>
<p>Owned server: welcome, rules, news or daily-videos, ai-and-technology, business-and-founders, geopolitics and feedback. New welcome/video channels are read-only for members; existing channels keep their permissions. New discussion channels have 30-second slow mode.</p>
<p class="hint">A news webhook only posts announcements. To set up these channels, create a Discord bot, invite it to your server with Manage Channels, Manage Webhooks, View Channels, Read Message History and Send Messages, then enter its token and server ID here. Human moderators are still required; no automated replies, moderation or member management is claimed.</p>
<form method="post" action="/admin/social/community"><label>Server ID <input name="guild_id" inputmode="numeric" required></label><label>Bot token <input type="password" name="bot_token" autocomplete="new-password" data-1p-ignore data-lpignore="true" required></label><button class="b g">Set up Bought channels and daily-video webhook</button></form></div>'''

    def row(r):
        p, m, (clicks, bots) = r["p"], r["m"], r["clicks"]
        first = e(p["text"].replace("{link}", "").strip())
        url = p["url"]
        if not url and p["platform"] == "discord" and p["status"] == "posted" and str(p["external_id"]).isdigit():
            url = f'https://discord.com/channels/{brand.DISCORD_SERVER}/{brand.DISCORD_NEWS}/{p["external_id"]}'
        link = f'<a href="{safe_link(url)}" target="_blank" rel="noopener noreferrer">open</a>' if url else ""
        acts = ""
        if p["platform"] == "snapchat" and p["status"] == "planned":
            media = json.loads(p["media"])
            acts += (f'<small><a href="{safe_link(media.get("reel") or media.get("video") or "")}" target="_blank" rel="noopener noreferrer">film</a></small><br>'
                     f'<form class="inline" method="post" action="/admin/social/mark"><input type="hidden" name="id" value="{p["id"]}"><button>Mark as posted</button></form>')
        elif p["status"] in ("planned", "failed"):
            if not (p["kind"] == "roundup" and p["platform"] == "reddit"):
                acts += f'<form class="inline" method="post" action="/admin/social/post"><input type="hidden" name="id" value="{p["id"]}"><button>Post now</button></form> '
            acts += f'<form class="inline" method="post" action="/admin/social/skip"><input type="hidden" name="id" value="{p["id"]}"><button>Skip</button></form>'
        status = f'<span class="pill {p["status"]}">{p["status"]}</span>' + (f'<br><small>{e(p["error"])}</small>' if p["error"] else "")
        return (f'<tr><td>{ist(p["posted_at"] or p["scheduled_at"])}</td><td>{NAMES.get(p["platform"], e(p["platform"]))}<br><small>{e(p["kind"])} · {e(json.loads(p["features"]).get("style", ""))}</small></td>'
                f'<td class="tx">{first}</td><td>{status}<br>{link}</td><td class="n" data-l="Views">{_n(m["views"]) if m else "–"}</td><td class="n" data-l="Likes">{_n(m["likes"]) if m else "–"}</td>'
                f'<td class="n" data-l="Shares">{_n(m["shares"]) if m else "–"}</td><td class="n" data-l="Replies">{_n(m["replies"]) if m else "–"}</td><td class="n" data-l="Clicks">{clicks}<br><small>+{bots} bots</small></td><td class="end">{acts}</td></tr>')
    table = "".join(row(r) for r in rows) or '<tr><td colspan="10" class="empty">Nothing planned yet. Posts are planned when an issue goes live, or click "Plan today\'s posts".</td></tr>'

    def li(items):
        return "".join(f'<li>{e(FEATURE_NAMES.get(i["feature"], i["feature"]))} = <b>{e(i["value"])}</b>: {i["lift"]:.2f}x <small>({i["n"]} posts)</small></li>' for i in items) or "<li>nothing clear yet</li>"
    top = "".join(f'<li>[{NAMES.get(t["platform"], e(t["platform"]))}] {e(t["text"])} <small>{t["rel"]}x typical · {_n(t["metrics"]["likes"])} likes, {_n(t["metrics"]["shares"])} shares, {t["metrics"]["clicks"]} clicks</small></li>' for t in analysis["top"]) or "<li>no numbers yet</li>"
    controls = ('<form class="inline" method="post" action="/admin/social/plan"><button class="b g">Plan today\'s posts</button></form> '
                '<form class="inline" method="post" action="/admin/social/metrics"><button class="b g">Read numbers now</button></form> '
                '<form class="inline" method="post" action="/admin/social/learn"><button class="b g">Re-learn</button></form>')
    form = "".join(f'<label class="chk"><input type="checkbox" name="enabled_{p}" value="1"{" checked" if cfg[f"enabled_{p}"] == "1" else ""}> {NAMES[p]}, up to <input type="number" name="max_{p}" value="{e(cfg[f"max_{p}"])}" min="0" max="10" style="width:60px"> a day</label>' for p in store.PLATFORMS)
    body = f"""{notes(message, error)}<h1>Social</h1><p class="sub">The three published daily video briefings go to connected networks, with links back to the dated edition. Missing sign-ins and manual publishing remain visible below. Post metrics and genuine visits are recorded separately from link-preview robots.</p>
{ready}<div class="card">{switch}<p class="row" style="margin-top:10px">{controls}</p></div>
{_schedule(cfg, release)}
<div class="card"><h2>Connections</h2><div class="conns">{nets}</div><p class="hint">With posting ON, due videos can publish as soon as a connection is verified. Test only reads the account. Secrets are never displayed.</p></div>
{community_panel}
<div class="card"><h2>Posts</h2><div class="wrap"><table class="sp stack"><tr><th>When (IST)</th><th>Network</th><th>Text</th><th>Status</th><th class="n">Views</th><th class="n">Likes</th><th class="n">Shares</th><th class="n">Replies</th><th class="n">Clicks</th><th></th></tr>{table}</table></div>
<p class="hint">Views come from X, YouTube, Instagram, Threads, Facebook, Pinterest and TikTok. Discord, LinkedIn and Snapchat give none back, so those posts are judged by clicks on our link where the caption has one.</p></div>
<div class="two"><div class="card"><h2>What works <small>{analysis["posts_scored"]} posts with numbers</small></h2><p class="hint">Better than a typical post on the same network:</p><ul>{li(analysis["best"])}</ul><p class="hint">Worse:</p><ul>{li(analysis["worst"])}</ul>
<p class="hint">Top posts:</p><ol>{top}</ol></div>
<div class="card"><h2>For the editor's AI <small>paste into the daily chat</small></h2><textarea class="dg" readonly onclick="this.select()">{e(learn.words(analysis))}</textarea></div></div>
<div class="card"><h2>Channel settings</h2><form method="post" action="/admin/social/settings"><input type="hidden" name="channels" value="1">{form}
<p class="hint">Share of posts that try something new instead of the best-known choice (0 to 1):</p><input type="text" name="explore" value="{e(cfg["explore"])}" style="max-width:100px"><p style="margin-top:12px"><button class="b">Save</button></p></form></div>"""
    return shell("Social", "social", body).replace("</head>", CSS + "</head>")
