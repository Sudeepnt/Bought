import base64, hashlib, hmac, json, subprocess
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


def sns(note, **kw):
    return {"Type": "Notification", "TopicArn": "arn:aws:sns:eu-west-1:1:bought", "Message": json.dumps(note), **kw}


def test_ses_bounce_and_complaint(tmp_path):
    d = desk(tmp_path)
    for e in ("a@x.com", "b@x.com", "c@x.com"):
        mailer.subscribe(d, e, NOW)
        mailer.confirm(d, d.execute("SELECT token FROM subscribers WHERE email=?", (e,)).fetchone()["token"], NOW)
    hard = {"notificationType": "Bounce", "bounce": {"bounceType": "Permanent", "bouncedRecipients": [{"emailAddress": "a@x.com"}]}}
    soft = {"notificationType": "Bounce", "bounce": {"bounceType": "Transient", "bouncedRecipients": [{"emailAddress": "b@x.com"}]}}
    spam = {"eventType": "Complaint", "complaint": {"complainedRecipients": [{"emailAddress": "c@x.com"}]}}
    assert mailer.handle_ses(d, sns(hard), NOW) == 1
    assert mailer.handle_ses(d, sns(soft), NOW) == 0
    assert mailer.handle_ses(d, sns(spam), NOW) == 1
    assert mailer.handle_ses(d, sns(hard, TopicArn="arn:other"), NOW, topic="arn:aws:sns:eu-west-1:1:bought") == 0   # wrong topic
    assert mailer.handle_ses(d, {"Type": "Notification", "Message": "not json"}, NOW) == 0
    st = {r["email"]: r["status"] for r in d.execute("SELECT * FROM subscribers")}
    assert st == {"a@x.com": "bounced", "b@x.com": "confirmed", "c@x.com": "complained"}


def test_sns_confirm_only_amazon():
    good = {"Type": "SubscriptionConfirmation", "TopicArn": "arn:aws:sns:eu-west-1:123456789012:bought", "SubscribeURL": "https://sns.eu-west-1.amazonaws.com/?Action=ConfirmSubscription&Token=x"}
    assert mailer.sns_confirm_url(good)
    for bad in ("http://sns.eu-west-1.amazonaws.com/x", "https://sns.eu-west-1.amazonaws.com.evil.com/x", "https://evil.com/sns.eu-west-1.amazonaws.com/", "file:///etc/passwd"):
        assert not mailer.sns_confirm_url({**good, "SubscribeURL": bad}), bad
    assert not mailer.sns_confirm_url({"Type": "Notification", "SubscribeURL": good["SubscribeURL"]})
    assert not mailer.sns_confirm_url({**good, "TopicArn": "arn:aws:sns:us-east-1:123456789012:bought"})


def test_sns_signature_and_topic_are_required(tmp_path, monkeypatch):
    topic = "arn:aws:sns:eu-west-1:123456789012:bought"
    cert_url = "https://sns.eu-west-1.amazonaws.com/SimpleNotificationService-test.pem"
    key, cert = tmp_path / "key.pem", tmp_path / "cert.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=Amazon SNS Test", "-keyout", str(key), "-out", str(cert)],
                   check=True, capture_output=True)
    message = {"Type": "Notification", "TopicArn": topic, "Message": "hello", "MessageId": "id-1",
               "Timestamp": "2026-12-28T00:00:00Z", "SignatureVersion": "2", "SigningCertURL": cert_url}
    def sign_sns(item):
        fields = (("Message", "MessageId", "Timestamp", "TopicArn", "Type") if item["Type"] == "Notification"
                  else ("Message", "MessageId", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type"))
        signed = "".join(f"{name}\n{item[name]}\n" for name in fields).encode()
        signature = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key)], input=signed,
                                   capture_output=True, check=True).stdout
        return {**item, "Signature": base64.b64encode(signature).decode()}

    message = sign_sns(message)

    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, size): return cert.read_bytes()

    class Opener:
        def open(self, url, timeout):
            assert url == cert_url
            return Response()

    monkeypatch.setattr("urllib.request.build_opener", lambda *args: Opener())
    assert mailer.verify_sns(message, topic)
    confirm = sign_sns({**message, "Type": "SubscriptionConfirmation",
                        "SubscribeURL": "https://sns.eu-west-1.amazonaws.com/?Action=ConfirmSubscription&Token=x",
                        "Token": "x"})
    assert mailer.verify_sns(confirm, topic)
    assert mailer.sns_confirm_url(confirm) == confirm["SubscribeURL"]
    assert not mailer.verify_sns(message, "")
    assert not mailer.verify_sns(message, topic.replace("bought", "other"))
    assert not mailer.verify_sns({**message, "Signature": None}, topic)
    assert not mailer.verify_sns({**message, "Message": "changed"}, topic)
    assert not mailer.verify_sns({**message, "SigningCertURL": "https://evil.example/cert.pem"}, topic)
    assert not mailer.verify_sns({**message, "SigningCertURL": "https://sns.eu-west-1.amazonaws.com.evil.example/cert.pem"}, topic)
    assert not mailer.verify_sns({**message, "SigningCertURL": "https://sns.us-east-1.amazonaws.com/SimpleNotificationService-test.pem"}, topic)
