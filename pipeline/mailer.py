"""Email: immediate subscription, the daily issue, and unsubscribing.

The VPS newsletter uses Amazon SES over SMTP with the dedicated credentials from
the SES console. The mail service loads the SES overrides after the base settings.
Resend remains available separately. Configure the following before sending:
  BOUGHT_SMTP_HOST, BOUGHT_SMTP_FROM   (e.g. "Bought. <issue@yourdomain.com>")
  BOUGHT_SMTP_PORT (default 587), BOUGHT_SMTP_USER, BOUGHT_SMTP_PASS
Without a host, people can subscribe but no issue can be sent until mail is set up.
"""
from __future__ import annotations

import base64
from calendar import monthrange
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import smtplib
import ssl
import time
from pathlib import Path
from datetime import datetime, time as dtime, timedelta, timezone
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr
from zoneinfo import ZoneInfo

from . import geo
from .desk import ZONES, stamp

EMAIL = re.compile(r"^[^@\s<>\"',;]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
ZONE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_+\-]*(/[A-Za-z0-9_+\-]+){0,2}$")
MAX_ISSUE_AGE = timedelta(hours=36)         # an issue older than this is never sent as "this morning's" (the next one is due)
RETRY_AFTER = timedelta(minutes=30)

# Resend's free plan: 100 emails a day (UTC day) and 3,000 a month. A few are kept back for other messages on the same account.
DAY_CAP, MONTH_CAP, RESERVE = 100, 3000, 10


def budget(desk, now: datetime, kind: str = "issue") -> int:
    """How many more messages may go out. Issue sends leave a small reserve for other mail."""
    limits = _allowance(desk, now, kind)
    return limits["remaining"] if limits else 0


def _allowance(desk, now: datetime, kind: str) -> dict | None:
    """Use the same limits and time windows in the sender and on the private Emails page."""
    now = now.astimezone(timezone.utc)
    day, month = now.replace(hour=0, minute=0, second=0, microsecond=0), now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    # SES quotas apply to a rolling 24-hour period. Keep the Resend limits
    # unless an operator explicitly configures another provider's budget.
    try:
        daily = int(os.environ.get("BOUGHT_MAIL_DAILY_CAP", DAY_CAP))
        monthly = int(os.environ.get("BOUGHT_MAIL_MONTHLY_CAP", MONTH_CAP))
        reserve = int(os.environ.get("BOUGHT_MAIL_RESERVE", RESERVE))
        window = os.environ.get("BOUGHT_MAIL_DAILY_WINDOW", "utc_day")
        if min(daily, monthly, reserve) < 0 or window not in ("utc_day", "rolling_24h"):
            raise ValueError("invalid mail budget")
    except (TypeError, ValueError):
        return None
    if window == "rolling_24h":
        # A send at yesterday's exact scheduled instant has aged out. Counting
        # it again would push a full batch one timer tick later every day.
        daily_used = desk.execute("SELECT COUNT(*) FROM mail_out WHERE at>?",
                                  (stamp(now - timedelta(hours=24)),)).fetchone()[0]
    else:
        daily_used = desk.execute("SELECT COUNT(*) FROM mail_out WHERE at>=?", (stamp(day),)).fetchone()[0]
    monthly_used = desk.execute("SELECT COUNT(*) FROM mail_out WHERE at>=?", (stamp(month),)).fetchone()[0]
    keep = reserve if kind == "issue" else 0
    day_max, month_max = max(0, daily - keep), max(0, monthly - keep)
    day_left, month_left = max(0, day_max - daily_used), max(0, month_max - monthly_used)
    return dict(rolling=window == "rolling_24h", day_max=day_max, month_max=month_max,
                sustainable=min(day_max, month_max // monthrange(now.year, now.month)[1]),
                day_left=day_left, month_left=month_left, remaining=min(day_left, month_left))


def delivery_summary(desk, now: datetime) -> dict:
    """Local configuration and recorded sends only. No SMTP traffic or login details."""
    config = smtp_config()
    host = config["host"].lower().strip().rstrip(".")
    provider = "Resend" if host == "smtp.resend.com" else "SMTP"
    if re.fullmatch(r"email-smtp\.[a-z0-9-]+\.amazonaws\.com", host):
        provider = "Amazon SES"
    latest = desk.execute("""
        SELECT issue, SUM(status='sent') AS sent, SUM(status='failed') AS failed,
               SUM(status='sending') AS pending
        FROM email_log WHERE issue=(SELECT MAX(issue) FROM email_log) GROUP BY issue
    """).fetchone()
    return dict(provider=provider, sender=parseaddr(config["from"])[1],
                limits=_allowance(desk, now, "issue"), latest=dict(latest) if latest else None)


def note_sent(desk, now: datetime, kind: str) -> None:
    desk.execute("INSERT INTO mail_out VALUES (?,?)", (stamp(now), kind))


SECTION_ORDER = ("AI", "Technology", "Business", "Founders", "Launches", "Geopolitics")


def smtp_config() -> dict:
    return {"host": os.environ.get("BOUGHT_SMTP_HOST", ""), "port": int(os.environ.get("BOUGHT_SMTP_PORT") or 587), "user": os.environ.get("BOUGHT_SMTP_USER", ""),
            "password": os.environ.get("BOUGHT_SMTP_PASS", ""), "from": os.environ.get("BOUGHT_SMTP_FROM", "")}


def can_send() -> bool:
    c = smtp_config()
    return bool(c["host"] and c["from"])


class _MissingReceipt(Exception):
    """The relay may have accepted the message. A retry could send a duplicate."""


class _ReceiptGuard:
    """Keep smtplib's normal protocol and distinguish a lost final DATA reply."""
    _in_body = False

    def getreply(self):
        code, detail = super().getreply()
        self._in_body = code == 354  # The relay is ready to receive the message body.
        return code, detail

    def data(self, msg):
        try:
            code, detail = super().data(msg)
        except OSError as exc:
            if self._in_body:
                raise _MissingReceipt from exc
            raise
        if code != 250 and not 400 <= code < 600:
            raise _MissingReceipt
        return code, detail


class _SMTP(_ReceiptGuard, smtplib.SMTP):
    pass


class _SMTPSSL(_ReceiptGuard, smtplib.SMTP_SSL):
    pass


class Mailbox:
    """Reconnect once if the server drops the connection before the body."""

    # Rotate long-lived relay sessions without limiting the size of the batch.
    MESSAGES_PER_CONNECTION = 100

    def __init__(self, config=None):
        self.c = config or smtp_config()
        self._accepted = 0
        self.conn = None

    def _open(self):
        c = self.c
        if c["port"] == 465:
            s = _SMTPSSL(c["host"], c["port"], timeout=30, context=ssl.create_default_context())
        else:
            s = _SMTP(c["host"], c["port"], timeout=30)
            s.ehlo()
            if s.has_extn("starttls"):
                s.starttls(context=ssl.create_default_context())
                s.ehlo()
            elif c["user"]:
                s.quit()
                raise RuntimeError("the mail server does not offer TLS, so the password was not sent")
        if c["user"]:
            s.login(c["user"], c["password"])
        return s

    def send(self, msg: EmailMessage) -> None:
        if msg["From"] is None:
            msg["From"] = self.c["from"]
        if self._accepted >= self.MESSAGES_PER_CONNECTION:
            self.close()
        for attempt in (0, 1):
            try:
                if self.conn is None:
                    self.conn = self._open()
                    self._accepted = 0
                self.conn.send_message(msg)
                self._accepted += 1
                return
            except _MissingReceipt:
                conn, self.conn = self.conn, None
                try:
                    conn.close()
                except OSError:
                    pass
                raise
            except (smtplib.SMTPServerDisconnected, ConnectionError, TimeoutError):
                self.conn = None
                if attempt:
                    raise

    def close(self):
        if self.conn:
            try:
                self.conn.quit()
            except Exception:
                pass
            self.conn = None


# ---------- subscribers ----------

def clean_email(value: str) -> str:
    email = (value or "").strip().lower()
    if len(email) > 254 or not EMAIL.match(email):
        raise ValueError("Enter a full email address, like you@company.com.")
    return email


def clean_country(value) -> str | None:
    """A two-letter country code, or None when there is none (or it is not one): the country is a convenience, never a reason to refuse."""
    code = str(value or "").strip().upper()
    return code if code in geo.COUNTRIES else None


def clean_timezone(value) -> str | None:
    """The browser's time zone name (like "America/New_York"), or None when it is not a real one: a convenience, never a reason to refuse."""
    name = str(value or "").strip()
    name = {"Asia/Calcutta": "Asia/Kolkata"}.get(name, name)  # Chromium can send the old IANA name; some servers only carry the newer one.
    if len(name) > 64 or not ZONE_NAME.match(name):
        return None
    try:
        ZoneInfo(name)
    except Exception:
        return None
    return name


def subscribe(desk, email: str, now: datetime, country: str = "", timezone: str = "") -> dict:
    """Subscribe immediately. A repeat signup cannot change an active reader's location.
    Unsubscribed readers may opt back in; blocked and suppressed addresses stay stopped."""
    email = clean_email(email)
    country = clean_country(country)
    timezone = clean_timezone(timezone)
    row = desk.execute("SELECT * FROM subscribers WHERE email=?", (email,)).fetchone()
    if row is None:
        desk.execute("INSERT INTO subscribers (email, status, token, created_at, confirmed_at, country, timezone) VALUES (?,?,?,?,?,?,?)", (email, "confirmed", secrets.token_urlsafe(24), stamp(now), stamp(now), country, timezone))
    elif row["status"] == "pending":
        desk.execute("UPDATE subscribers SET status='confirmed', confirmed_at=COALESCE(confirmed_at, created_at), country=COALESCE(NULLIF(country,''), ?), timezone=COALESCE(NULLIF(timezone,''), ?) WHERE email=?", (country, timezone, email))
    elif row["status"] == "unsubscribed":
        desk.execute("UPDATE subscribers SET status='confirmed', confirmed_at=?, unsubscribed_at=NULL, country=COALESCE(?, country), timezone=COALESCE(?, timezone) WHERE email=?", (stamp(now), country, timezone, email))
    elif row["status"] == "confirmed":
        if row["country"] and timezone and geo.zone_country(timezone) not in ("", row["country"]):
            timezone = None
        desk.execute("UPDATE subscribers SET country=COALESCE(NULLIF(country,''), ?), timezone=COALESCE(NULLIF(timezone,''), ?) WHERE email=?", (country, timezone, email))
    return dict(desk.execute("SELECT * FROM subscribers WHERE email=?", (email,)).fetchone())


def confirm(desk, token: str, now: datetime, country: str = "", timezone: str = "") -> bool:
    timezone = clean_timezone(timezone)
    country = clean_country(country) or geo.zone_country(timezone or "")
    return desk.execute("UPDATE subscribers SET status='confirmed', confirmed_at=COALESCE(confirmed_at, ?), country=COALESCE(NULLIF(country,''), ?), timezone=COALESCE(NULLIF(timezone,''), ?) WHERE token=? AND status IN ('pending','confirmed')", (stamp(now), country or None, timezone, token)).rowcount > 0


def unsubscribe(desk, token: str, now: datetime) -> bool:
    """True when the link is one of ours (also when they already left, so a second click still says "done"). Only someone waiting or
    confirmed is moved: a blocked, bounced or complained address stays as it is, so a link can never undo a block."""
    row = desk.execute("SELECT status FROM subscribers WHERE token=?", (token,)).fetchone()
    if row is None:
        return False
    if row["status"] in ("pending", "confirmed"):
        desk.execute("UPDATE subscribers SET status='unsubscribed', unsubscribed_at=? WHERE token=?", (stamp(now), token))
    return True


# ---------- the owner's own controls (the Readers page) ----------

def block(desk, email: str, now: datetime) -> str:
    """Never mail this address and never take it again, whoever types it into the form. Works for an address that is not on the list too.
    Returns "blocked" (it was on the list) or "added" (it was not, and is now blocked in advance)."""
    email = clean_email(email)
    row = desk.execute("SELECT status FROM subscribers WHERE email=?", (email,)).fetchone()
    if row is None:
        desk.execute("INSERT INTO subscribers (email, status, token, created_at, unsubscribed_at) VALUES (?,?,?,?,?)", (email, "blocked", secrets.token_urlsafe(24), stamp(now), stamp(now)))
        return "added"
    desk.execute("UPDATE subscribers SET status='blocked', unsubscribed_at=COALESCE(unsubscribed_at, ?) WHERE email=?", (stamp(now), email))
    return "blocked"


def delete(desk, email: str) -> bool:
    """Take an address off the list for good, with its log of issues sent. Nothing stops them signing up again: that is what block is for."""
    email = clean_email(email)
    desk.execute("BEGIN IMMEDIATE")
    try:
        found = desk.execute("DELETE FROM subscribers WHERE email=?", (email,)).rowcount > 0
        desk.execute("DELETE FROM email_log WHERE email=?", (email,))
        desk.execute("COMMIT")
    except BaseException:
        desk.execute("ROLLBACK")
        raise
    return found


def unblock(desk, email: str) -> bool:
    """Lifts a block. They go back to unsubscribed and must sign up again themselves."""
    return desk.execute("UPDATE subscribers SET status='unsubscribed' WHERE email=? AND status='blocked'", (clean_email(email),)).rowcount > 0


# ---------- bounces and spam complaints (the mail service tells us afterwards; sending on to them ruins the name of the domain) ----------

def verify_webhook(secret: str, headers, body: bytes, now: float | None = None, tolerance: int = 300) -> bool:
    """Svix-style signature (Resend uses it): HMAC-SHA256 of "id.timestamp.body" with the base64 part of the secret."""
    if not secret:
        return False
    mid, ts, sigs = headers.get("svix-id", ""), headers.get("svix-timestamp", ""), headers.get("svix-signature", "")
    try:
        if abs((now if now is not None else time.time()) - int(ts)) > tolerance:
            return False
        key = base64.b64decode(secret.split("_", 1)[1] if secret.startswith("whsec_") else secret)
    except (ValueError, IndexError):
        return False
    want = base64.b64encode(hmac.new(key, f"{mid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return any(hmac.compare_digest(want, part.split(",", 1)[-1]) for part in sigs.split())


def suppress(desk, email: str, reason: str, now: datetime) -> bool:
    """Stop mailing an address for good (status bounced or complained). A person who left themselves may subscribe again; these may not."""
    return desk.execute("UPDATE subscribers SET status=?, unsubscribed_at=? WHERE email=? AND status IN ('pending','confirmed','unsubscribed')", (reason, stamp(now), clean_email(email))).rowcount > 0


def handle_event(desk, event: dict, now: datetime) -> int:
    """A delivery event from the mail service. Hard bounces and complaints are suppressed; delays and soft bounces are left alone."""
    kind, data = str(event.get("type", "")), event.get("data") or {}
    if kind == "email.complained":
        reason = "complained"
    elif kind == "email.bounced" and str((data.get("bounce") or {}).get("type", "Permanent")).lower() != "transient":
        reason = "bounced"
    else:
        return 0
    done = 0
    for to in data.get("to") or []:
        try:
            done += suppress(desk, to, reason, now)
        except ValueError:
            pass
    return done


SNS_HOST = re.compile(r"^sns\.([a-z0-9-]+)\.amazonaws\.com(\.cn)?$")


def _sns_url(url: str, topic: str) -> bool:
    """Only accept an SNS HTTPS URL in the region and partition of our topic."""
    from urllib.parse import urlsplit

    arn = topic.split(":", 5)
    if len(arn) != 6 or arn[0] != "arn" or arn[1] not in ("aws", "aws-cn") or arn[2] != "sns":
        return False
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        match = SNS_HOST.fullmatch(host)
        return (parsed.scheme == "https" and parsed.port is None and not parsed.username
                and not parsed.password and not parsed.fragment and bool(match)
                and match.group(1) == arn[3]
                and bool(match.group(2)) == (arn[1] == "aws-cn"))
    except ValueError:
        return False


def verify_sns(payload: dict, topic: str) -> bool:
    """Verify SNS's RSA signature before confirming a topic or suppressing readers.

    The pinned topic is mandatory. The certificate is fetched only from the
    matching regional SNS HTTPS endpoint, with redirects disabled.
    """
    import base64 as _base64
    import subprocess
    import tempfile
    import urllib.request

    kind = payload.get("Type")
    if not topic or payload.get("TopicArn") != topic or kind not in ("Notification", "SubscriptionConfirmation"):
        return False
    version = payload.get("SignatureVersion")
    if version not in ("1", "2"):
        return False
    fields = (["Message", "MessageId", "Subject", "Timestamp", "TopicArn", "Type"]
              if kind == "Notification" else
              ["Message", "MessageId", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type"])
    if any(not isinstance(payload.get(key), str) or not payload[key] for key in fields if key != "Subject"):
        return False
    if "Subject" in payload and not isinstance(payload["Subject"], str):
        return False
    signed = "".join(f"{key}\n{payload[key]}\n" for key in fields if key in payload).encode()
    cert_url = payload.get("SigningCertURL", "")
    if not isinstance(cert_url, str) or not _sns_url(cert_url, topic):
        return False
    from urllib.parse import urlsplit
    cert_parts = urlsplit(cert_url)
    if cert_parts.query or not re.fullmatch(r"/SimpleNotificationService-[A-Za-z0-9-]+\.pem", cert_parts.path):
        return False
    encoded_signature = payload.get("Signature")
    if not isinstance(encoded_signature, str):
        return False
    try:
        signature = _base64.b64decode(encoded_signature, validate=True)
        if not signature or len(signature) > 1024:
            return False

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None

        with urllib.request.build_opener(NoRedirect).open(cert_url, timeout=5) as response:
            cert = response.read(65537)
        if len(cert) > 65536:
            return False
        pubkey = subprocess.run(["openssl", "x509", "-pubkey", "-noout"], input=cert,
                                capture_output=True, timeout=5, check=True).stdout
        with tempfile.TemporaryDirectory(prefix="bought-sns-") as tmp:
            from pathlib import Path
            keyfile, sigfile = Path(tmp) / "key.pem", Path(tmp) / "sig.bin"
            keyfile.write_bytes(pubkey)
            sigfile.write_bytes(signature)
            result = subprocess.run(["openssl", "dgst", "-sha256" if version == "2" else "-sha1",
                                     "-verify", str(keyfile), "-signature", str(sigfile)],
                                    input=signed, capture_output=True, timeout=5)
        return result.returncode == 0
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def sns_confirm_url(payload: dict) -> str:
    """The address Amazon wants fetched once to switch a notification topic on. Only Amazon's own host is accepted."""
    url = str(payload.get("SubscribeURL", ""))
    return url if payload.get("Type") == "SubscriptionConfirmation" and _sns_url(url, str(payload.get("TopicArn", ""))) else ""


def handle_ses(desk, payload: dict, now: datetime, topic: str = "") -> int:
    """An Amazon SES notice that arrived through SNS. Permanent bounces and complaints are suppressed; everything else is ignored."""
    if payload.get("Type") != "Notification" or (topic and payload.get("TopicArn") != topic):
        return 0
    try:
        note = json.loads(payload.get("Message") or "{}")
    except ValueError:
        return 0
    if not isinstance(note, dict):
        return 0
    kind = note.get("notificationType") or note.get("eventType")
    if kind == "Complaint":
        reason, people = "complained", [r.get("emailAddress") for r in (note.get("complaint") or {}).get("complainedRecipients", [])]
    elif kind == "Bounce" and (note.get("bounce") or {}).get("bounceType") == "Permanent":
        reason, people = "bounced", [r.get("emailAddress") for r in note["bounce"].get("bouncedRecipients", [])]
    else:
        return 0
    done = 0
    for to in people:
        try:
            done += suppress(desk, to or "", reason, now)
        except ValueError:
            pass
    return done


def _footer_text(address: str) -> str:
    return address or ""


# ---------- the issue ----------

def issue_links(page: dict, site: str):
    """(story, link) grouped: the lead and top stories, then each section."""
    url = lambda s: f"{site}/?from=mail#s-{page['issue']}-{s['uid']}"      # from=mail: the site counts the visit as one from the newsletter (no name, no address)
    tops = [s for s in page["stories"] if s["sz"] in ("lead", "top")]
    groups = [(name, [s for s in page["stories"] if s["cat"] == name and s["sz"] not in ("lead", "top")]) for name in SECTION_ORDER]
    return [(s, url(s)) for s in tops], [(name, [(s, url(s)) for s in items]) for name, items in groups if items]


def issue_day(date: str) -> str:
    d = datetime.strptime(date, "%Y-%m-%d")
    return f"{d.strftime('%A')}, {d.day} {d.strftime('%B %Y')}"


def issue_message(page: dict, to: str, site: str, unsubscribe_url: str, address: str = "") -> EmailMessage:
    """The newspaper as an email: every headline links to its story. Feed text is escaped, and pictures are not embedded so the mail stays light."""
    e = html.escape
    tops, groups = issue_links(page, site)
    day = issue_day(page["issue"])
    issue_url = f"{site}/?from=mail#issue-{page['issue']}"
    lead = tops[0][0] if tops else page["stories"][0]
    msg = EmailMessage()
    msg["To"], msg["Message-ID"] = to, make_msgid()
    msg["List-Unsubscribe"] = f"<{unsubscribe_url}>"
    msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    # Historical editions predate the 24-hour roundup format.
    shots = bool(page.get("videos")) and not page.get("review_only")
    intro = "Here's what happened in the last 24 hours in tech and geopolitics." if shots else ""
    if shots:
        msg["Subject"] = f"Bought. The last 24 hours in tech and geopolitics · {day}"
    else:
        msg["Subject"] = f"Bought. {datetime.strptime(page['issue'], '%Y-%m-%d').strftime('%d %b')}: {lead['t']}"[:150]
    lines = [f"Bought. {day}", "", intro or "TODAY"]
    lines += [f"- {s['t']}\n  {link}" for s, link in tops]
    for name, items in groups:
        lines += ["", name.upper()] + [f"- {s['t']}\n  {link}" for s, link in items]
    lines += ["", f"Read the whole issue: {issue_url}", "", f"Unsubscribe: {unsubscribe_url}"] + ([address] if address else [])
    msg.set_content("\n".join(lines) + "\n")
    row = lambda s, link, size: f'<p style="margin:0 0 4px;font:{size}px/1.3 Georgia,serif"><a href="{e(link)}" style="color:#1d1b18;text-decoration:none">{e(s["t"])}</a></p><p style="margin:0 0 16px;font:12px Arial,sans-serif;color:#8a8378">{e(s["src"][0])}</p>'
    body = "".join(row(s, link, 24 if n == 0 else 18) + (f'<p style="margin:-10px 0 18px;font:15px/1.5 Georgia,serif;color:#55504a">{e(s["dek"])}</p>' if n == 0 and s["dek"] else "") for n, (s, link) in enumerate(tops))
    for name, items in groups:
        body += f'<h2 style="margin:26px 0 12px;padding-top:12px;border-top:2px solid #1d1b18;font:bold 12px Arial,sans-serif;letter-spacing:.12em;text-transform:uppercase;color:#1d1b18">{e(name)}</h2>' + "".join(row(s, link, 16) for s, link in items)
    msg.add_alternative(f'''<!doctype html><html><body style="margin:0;background:#f3eee4"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center"><table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;background:#fbf8f1"><tr><td style="padding:28px 24px">
<p style="margin:0;font:bold 36px Georgia,serif;color:#1d1b18">Bought<span style="color:#b4432b">.</span></p><p style="margin:4px 0 22px;font:12px Arial,sans-serif;color:#8a8378">{e(day)}</p>
{f'<p>{e(intro)}</p>' if intro else ''}
{body}
<p style="margin:24px 0"><a href="{e(issue_url)}" style="display:inline-block;padding:10px 18px;background:#1d1b18;color:#fbf8f1;text-decoration:none;font:bold 13px Arial,sans-serif;border-radius:4px">Read the whole issue</a></p>
<p style="margin:0;font:12px/1.6 Arial,sans-serif;color:#8a8378"><a href="{e(unsubscribe_url)}" style="color:#8a8378">Unsubscribe</a>{("<br>" + e(address)) if address else ""}</p>
</td></tr></table></td></tr></table></body></html>''', subtype="html")
    return msg


def send_issue(desk, page: dict, site: str, now: datetime, box=None, address: str = "", pause: float = 0.0, retry_after: timedelta = timedelta(0)) -> dict:
    """Send to every subscribed reader not yet sent this issue. Each send is logged, so rerunning after a crash never sends twice."""
    date = page["issue"]
    rows = desk.execute("SELECT s.* FROM subscribers s WHERE s.status='confirmed' AND s.email NOT IN (SELECT email FROM email_log WHERE issue=? AND status IN ('sent','sending'))", (date,)).fetchall()
    return _dispatch(desk, rows, page, site, now, box, address, pause, retry_after)


def _dispatch(desk, rows, page, site, now, box, address, pause, retry_after, *, morning=False):
    date = page["issue"]
    result = {"sent": 0, "failed": 0}
    if morning:
        result.update(issue=date, due=len(rows))
    if not rows:
        return result
    room = budget(desk, now)
    if morning:
        result["held_back"] = max(0, len(rows) - room)
    mine = box or Mailbox()
    try:
        for r in rows:
            if not room:
                break
            email = r["email"]
            if not claim(desk, date, email, now, retry_after, reader=r):
                continue
            room -= 1
            try:
                mine.send(issue_message(page, email, site, f"{site}/unsubscribe?t={r['token']}", address))
            except _MissingReceipt:
                # Keep the claim and reserve one send. Never replay an uncertain submission.
                note_sent(desk, now, "unconfirmed")
                status, error = "sending", "SMTP receipt missing. Check the provider before retrying."
                result["pending"] = result.get("pending", 0) + 1
            except Exception as ex:
                status, error = "failed", f"{type(ex).__name__}: {ex}"[:300]
                result["failed"] += 1
            else:
                # A database failure after acceptance must not turn into a retry.
                note_sent(desk, now, "issue")
                status, error = "sent", None
                result["sent"] += 1
            desk.execute("""UPDATE email_log SET status=?, error=?
                            WHERE issue=? AND email=? AND status='sending' AND at=?""",
                         (status, error, date, email, stamp(now)))
            if pause:
                time.sleep(pause)
    finally:
        if not box:
            mine.close()
    return result


# ---------- the morning send: each reader gets the issue in their own morning ----------

def reader_zone(row, publish_zone: str = "UTC") -> ZoneInfo:
    """The time zone a subscriber's morning is counted in. The browser's zone when we have it (a country can span several), unless
    it belongs to a different country than the one the reader chose; else the country's own zone (the middle one when it has
    several); else the publish zone."""
    country, tz = (row["country"] or "").upper(), row["timezone"] or ""
    if tz and not (country and geo.zone_country(tz) not in ("", country)):
        try:
            return ZoneInfo(tz)
        except Exception:
            pass
    return country_zone(country) or ZoneInfo(ZONES.get(publish_zone, "UTC"))


def country_zone(country: str) -> ZoneInfo | None:
    zones = []
    names = geo.zones_of(country)
    for name in sorted([n for n in names if "/" in n] or names):         # the Region/City names, not the old aliases ("Japan")
        try:
            z = ZoneInfo(name)
        except Exception:
            continue
        zones.append((datetime(2026, 1, 15, 12, tzinfo=timezone.utc).astimezone(z).utcoffset(), name, z))
    if not zones:
        return None
    zones.sort(key=lambda t: (t[0], t[1]))
    return zones[len(zones) // 2][2]


def morning_instant(zone: ZoneInfo, morning: str, start: datetime) -> datetime:
    """The first moment at or after `start` when the clock in `zone` shows `morning` ("07:00")."""
    h, m = (int(x) for x in morning.split(":"))
    day = start.astimezone(zone).date()
    for plus in range(3):
        at = datetime.combine(day + timedelta(days=plus), dtime(h, m), tzinfo=zone).astimezone(timezone.utc)
        if at >= start:
            return at
    return at                                                    # unreachable: one of the next three mornings is always later


def parse_stamp(value: str | None) -> datetime | None:
    try:
        return datetime.strptime(value or "", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def due_subscribers(desk, date: str, live_at: datetime, now: datetime, morning: str = "07:00", publish_zone: str = "UTC") -> list:
    """Subscribed readers whose morning has come for this issue and who have not had it. A reader's morning is the first time their clock
    shows `morning` after both the issue going live and their own signup, so a new reader waits for their next morning."""
    if now < live_at or now - live_at > MAX_ISSUE_AGE:
        return []
    rows = desk.execute("SELECT s.* FROM subscribers s WHERE s.status='confirmed' AND s.email NOT IN (SELECT email FROM email_log WHERE issue=? AND status IN ('sent','sending'))", (date,)).fetchall()
    due = []
    for r in rows:
        confirmed = parse_stamp(r["confirmed_at"]) or live_at
        zone = reader_zone(r, publish_zone)
        if publish_zone == 'NZ-CHAT':
            # Do not send yesterday's issue as today's news. A late issue goes
            # out when ready if the reader's morning has already passed.
            if now.astimezone(zone).date().isoformat() != date:
                continue
            h, m = (int(x) for x in morning.split(':'))
            target = datetime.combine(datetime.fromisoformat(date).date(), dtime(h, m), tzinfo=zone).astimezone(timezone.utc)
            ready = max(live_at, target)
            if confirmed <= ready <= now:
                due.append(r)
            continue
        start = max(live_at, confirmed)
        if morning_instant(zone, morning, start) <= now:
            due.append(r)
    return due


def claim(desk, date: str, email: str, now: datetime, retry_after: timedelta = RETRY_AFTER, *, reader=None) -> bool:
    """Only claim a still-active subscription. Check the snapshot and reserve the
    send in the same statement, including when retrying an earlier rejection."""
    token = reader["token"] if reader is not None else None
    confirmed = reader["confirmed_at"] if reader is not None else None
    return desk.execute("""
        INSERT INTO email_log (issue, email, status, error, at)
        SELECT ?, email, 'sending', NULL, ? FROM subscribers
        WHERE email=? AND status='confirmed' AND (? IS NULL OR (token=? AND confirmed_at IS ?))
        ON CONFLICT(issue, email) DO UPDATE SET status='sending', error=NULL, at=excluded.at
        WHERE email_log.status='failed' AND email_log.at<=?
    """, (date, stamp(now), email, token, token, confirmed, stamp(now - retry_after))).rowcount > 0


def send_morning(desk, page: dict, site: str, now: datetime, live_at: datetime, morning: str = "07:00", publish_zone: str = "UTC",
                 box=None, address: str = "", pause: float = 0.0) -> dict:
    date = page["issue"]
    rows = due_subscribers(desk, date, live_at, now, morning, publish_zone)
    return _dispatch(desk, rows, page, site, now, box, address, pause, RETRY_AFTER, morning=True)


def run_morning(desk, public: Path, now: datetime | None = None, box=None, pause: float = 0.0) -> dict:
    """Deliver the live issue matching each reader's local morning."""
    from . import desk as dk
    now = now or now_utc()
    settings = dk.get_settings(desk)
    if settings["mail_mode"] not in ("morning", "at_publish"):
        return {"skipped": "mail mode is not morning"}
    if not (box or can_send()) or not settings["site_url"]:
        return {"skipped": "mail or the site address is not set"}
    index = public / "issues" / "index.json"
    if not index.exists():
        return {"skipped": "no live issue"}
    catalogue = json.loads(index.read_text())
    date = catalogue.get("latest")
    current = _run_live_issue(desk, public, date, settings, now, box, pause)
    if "skipped" in current or settings["mail_mode"] != "morning" or settings["publish_zone"] != "NZ-CHAT":
        return current

    # The next Chatham paper can be public before 09:00 in Niue and American
    # Samoa, or before a Hawaii retry. Only the immediately preceding, still
    # listed paper can overlap. due_subscribers insists it is today locally.
    previous = (datetime.strptime(date, "%Y-%m-%d").date() - timedelta(days=1)).isoformat()
    dates = catalogue.get("dates")
    if not isinstance(dates, list) or previous not in dates or date not in dates:
        return current
    earlier = _run_live_issue(desk, public, previous, settings, now, box, pause, overlap=True)
    if not earlier.get("due"):
        return current
    if not current.get("due"):
        return earlier
    totals = {key: current.get(key, 0) + earlier.get(key, 0)
              for key in ("sent", "failed", "due", "held_back", "pending")}
    return dict(totals, issues=[current, earlier])


def _run_live_issue(desk, public, date, settings, now, box, pause, *, overlap=False):
    row = desk.execute("SELECT live_at FROM issues WHERE date=? AND state='live' AND held=0",
                       (date,)).fetchone() if date else None
    live_at = parse_stamp(row["live_at"]) if row else None
    page_file = public / "issues" / str(date) / "issue.json"
    if not live_at or not page_file.exists():
        return {"skipped": "the issue is not live on the desk"}
    authorized_only = settings.get("publish_zone") == "NZ-CHAT" or settings["mail_mode"] == "at_publish"
    if authorized_only and not live_at <= now <= live_at + MAX_ISSUE_AGE:
        return {"skipped": "no current automatic subscriber edition"}
    try:
        page = json.loads(page_file.read_text())
    except (OSError, ValueError):
        if not overlap:
            raise
        return {"skipped": "overlapping issue unreadable"}
    if not isinstance(page, dict) or page.get("issue") != date:
        return {"skipped": "the public issue date does not match"}
    if page.get("review_only"):
        return {"skipped": "review preview is published without subscriber email"}
    if authorized_only:
        if page.get("subscriber_email_authorized") is not True:
            return {"skipped": "no current automatic subscriber edition"}
        from .edition_contract import require_count, require_explanations
        try:
            require_count(page["stories"])
            require_explanations(page["stories"])
        except (KeyError, ValueError, TypeError, IndexError, AttributeError):
            if not overlap:
                raise
            return {"skipped": "overlapping issue failed validation"}
    if settings["mail_mode"] == "at_publish":
        res = send_issue(desk, page, settings["site_url"], now, box=box, address=settings["mail_address"],
                         pause=pause, retry_after=RETRY_AFTER)
    else:
        res = send_morning(desk, page, settings["site_url"], now, live_at, settings["mail_morning"],
                           settings["publish_zone"], box=box, address=settings["mail_address"], pause=pause)
    if res["sent"]:
        desk.execute("UPDATE issues SET emailed_at=? WHERE date=?", (stamp(now), date))
    return res


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
