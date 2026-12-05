import base64, hashlib, hmac, json
from datetime import datetime, timezone

from pipeline import desk as dk, mailer

NOW = datetime(2026, 12, 6, 6, 0, tzinfo=timezone.utc)
KEY = b"k" * 24
SECRET = "whsec_" + base64.b64encode(KEY).decode()


def sign(body: bytes, ts: int, mid="msg_1"):
    sig = base64.b64encode(hmac.new(KEY, f"{mid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return {"svix-id": mid, "svix-timestamp": str(ts), "svix-signature": "v1," + sig}


def desk(tmp_path):
    d = dk.open_desk(tmp_path / "d.db") if hasattr(dk, "open_desk") else dk.connect(tmp_path / "d.db")
    return d


def test_signature(tmp_path):
    body = b'{"type":"email.bounced"}'
    h = sign(body, 1000)
    assert mailer.verify_webhook(SECRET, h, body, now=1100)
    assert not mailer.verify_webhook(SECRET, h, body + b" ", now=1100)       # changed body
    assert not mailer.verify_webhook(SECRET, h, body, now=9000)              # too old
    assert not mailer.verify_webhook("", h, body, now=1100)                  # no secret set: believe nobody
    assert not mailer.verify_webhook(SECRET, {}, body, now=1100)


def test_bounce_and_complaint_stop_mail(tmp_path):
    d = desk(tmp_path)
    for e in ("a@x.com", "b@x.com", "c@x.com"):
        mailer.subscribe(d, e, NOW)
        mailer.confirm(d, d.execute("SELECT token FROM subscribers WHERE email=?", (e,)).fetchone()["token"], NOW)
    assert mailer.handle_event(d, {"type": "email.bounced", "data": {"to": ["a@x.com"], "bounce": {"type": "Permanent"}}}, NOW) == 1
    assert mailer.handle_event(d, {"type": "email.bounced", "data": {"to": ["b@x.com"], "bounce": {"type": "Transient"}}}, NOW) == 0
    assert mailer.handle_event(d, {"type": "email.complained", "data": {"to": ["c@x.com"]}}, NOW) == 1
    assert mailer.handle_event(d, {"type": "email.delivered", "data": {"to": ["b@x.com"]}}, NOW) == 0
    st = {r["email"]: r["status"] for r in d.execute("SELECT * FROM subscribers")}
    assert st == {"a@x.com": "bounced", "b@x.com": "confirmed", "c@x.com": "complained"}
    mailer.subscribe(d, "a@x.com", NOW)                                      # signing up again does not undo it
    assert d.execute("SELECT status FROM subscribers WHERE email='a@x.com'").fetchone()["status"] == "bounced"
