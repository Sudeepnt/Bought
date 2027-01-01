"""Mail delivery races and real SMTP reply handling, entirely on loopback."""
from contextlib import closing, contextmanager
from datetime import timedelta
import socketserver
import sqlite3
import threading

import pytest

from pipeline import desk as dk, mailer
from pipeline.tests.test_mail_morning import Box, LIVE, PAGE, desk, reader

NOW = LIVE + timedelta(hours=3)
SITE = "https://bought.test"


def deliver(d, box, morning, now=NOW):
    if morning:
        return mailer.send_morning(d, PAGE, SITE, now, LIVE, box=box)
    return mailer.send_issue(d, PAGE, SITE, now, box=box)


@pytest.mark.parametrize("morning", [True, False])
@pytest.mark.parametrize("retry", [True, False])
def test_opt_out_while_another_recipient_is_being_sent(tmp_path, morning, retry):
    d = desk(tmp_path)
    with closing(dk.connect(tmp_path / "d.db")) as web:
        for i in range(8):
            email = f"user{i}@example.invalid"
            reader(d, email, tz="UTC")
            if retry:
                d.execute("INSERT INTO email_log VALUES (?,?,'failed',NULL,?)",
                          (PAGE["issue"], email, dk.stamp(LIVE)))

        class UpdateWhileSending(Box):
            def send(self, msg):
                super().send(msg)
                if len(self.sent) != 1:
                    return
                rest = web.execute("SELECT email,token FROM subscribers WHERE email<>? ORDER BY email",
                                   (str(msg["To"]),)).fetchall()
                mailer.unsubscribe(web, rest[0]["token"], NOW)
                mailer.block(web, rest[1]["email"], NOW)
                mailer.suppress(web, rest[2]["email"], "bounced", NOW)
                mailer.suppress(web, rest[3]["email"], "complained", NOW)
                mailer.delete(web, rest[4]["email"])
                mailer.delete(web, rest[5]["email"])
                mailer.subscribe(web, rest[5]["email"], NOW)
                mailer.unsubscribe(web, rest[6]["token"], NOW)
                mailer.subscribe(web, rest[6]["email"], NOW)

        box = UpdateWhileSending()
        assert deliver(d, box, morning)["sent"] == 1
        assert len(box.sent) == 1
        assert d.execute("SELECT COUNT(*) FROM mail_out").fetchone()[0] == 1
        assert d.execute("SELECT COUNT(*) FROM email_log WHERE status='sending'").fetchone()[0] == 0


@contextmanager
def relay(failure, connections=None):
    """Lose the first reply at a chosen SMTP step. Only count complete bodies."""
    bodies, events = [], []

    class Receiver(socketserver.StreamRequestHandler):
        def handle(self):
            if connections is not None:
                connections.append(len(bodies))
            self.wfile.write(b"220 local simulation\r\n")
            in_body = False
            for line in self.rfile:
                if in_body:
                    if line != b".\r\n":
                        continue
                    in_body = False
                    bodies.append(1)
                    if len(bodies) == 1:
                        if failure == "lost":
                            return
                        if failure in ("refused", "invalid"):
                            self.wfile.write(b"451 try later\r\n" if failure == "refused" else b"no reply code\r\n")
                            continue
                elif line.strip().upper() == b"DATA":
                    events.append("data")
                    if len(events) == 1 and failure == "early":
                        return
                    in_body = True
                    self.wfile.write(b"354 go\r\n")
                    continue
                elif line.strip().upper() == b"QUIT":
                    self.wfile.write(b"221 bye\r\n")
                    return
                self.wfile.write(b"250 ok\r\n")

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Receiver) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.03,), daemon=True)
        thread.start()
        try:
            with closing(mailer.Mailbox({"host": "127.0.0.1", "port": server.server_address[1],
                     "from": "Bought <daily@example.invalid>", "user": "", "password": ""})) as box:
                yield box, bodies
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize("morning", [True, False])
@pytest.mark.parametrize("failure", ["lost", "invalid"])
def test_lost_final_receipt_is_held_and_next_recipient_can_send(tmp_path, morning, failure):
    d = desk(tmp_path)
    reader(d, "a@example.invalid", tz="UTC")
    reader(d, "b@example.invalid", tz="UTC")
    before = mailer.budget(d, NOW)
    with relay(failure) as (box, bodies):
        result = deliver(d, box, morning)
        assert len(bodies) == 2
        assert result["sent"] == result["pending"] == 1 and result["failed"] == 0
        assert mailer.delivery_summary(d, NOW)["latest"]["pending"] == 1
        assert mailer.budget(d, NOW) == before - 2
        assert deliver(d, box, morning, NOW + timedelta(hours=1))["sent"] == 0
        assert len(bodies) == 2


@pytest.mark.parametrize("failure", ["early", "refused"])
def test_safe_retries_still_work(tmp_path, failure):
    d = desk(tmp_path)
    reader(d, "a@example.invalid", tz="UTC")
    before = mailer.budget(d, NOW)
    with relay(failure) as (box, bodies):
        result = deliver(d, box, True)
        if failure == "refused":
            assert result["failed"] == 1 and mailer.budget(d, NOW) == before
            assert deliver(d, box, True, NOW + timedelta(minutes=1))["sent"] == 0
            result = deliver(d, box, True, NOW + timedelta(minutes=31))
        assert result["sent"] == 1
        assert mailer.budget(d, NOW) == before - 1
        assert len(bodies) == (2 if failure == "refused" else 1)


@pytest.mark.parametrize("morning", [True, False])
def test_local_ledger_problem_cannot_repeat_an_accepted_email(tmp_path, morning):
    d, box = desk(tmp_path), Box()
    reader(d, "a@example.invalid", tz="UTC")
    d.execute("""CREATE TRIGGER reject_ledger BEFORE INSERT ON mail_out
                 BEGIN SELECT RAISE(ABORT, 'test ledger fault'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="test ledger fault"):
        deliver(d, box, morning)
    d.execute("DROP TRIGGER reject_ledger")
    assert deliver(d, box, morning, NOW + timedelta(hours=1))["sent"] == 0
    assert len(box.sent) == 1


def test_a_lost_receipt_cannot_use_the_last_slot_twice(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_MAIL_DAILY_CAP", "11")
    monkeypatch.setenv("BOUGHT_MAIL_RESERVE", "10")
    d = desk(tmp_path)
    reader(d, "a@example.invalid", tz="UTC")
    reader(d, "b@example.invalid", tz="UTC")
    with relay("lost") as (box, bodies):
        assert deliver(d, box, True)["pending"] == 1
        assert mailer.budget(d, NOW) == 0
        assert deliver(d, box, True, NOW + timedelta(hours=1))["held_back"] == 1
        assert len(bodies) == 1


def test_250_messages_rotate_smtp_sessions_without_an_issue_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_MAIL_DAILY_CAP", "1000")
    monkeypatch.setenv("BOUGHT_MAIL_MONTHLY_CAP", "30000")
    d, connections = desk(tmp_path), []
    for i in range(250):
        reader(d, f"r{i}@example.invalid", tz="UTC")
    with relay(None, connections) as (box, bodies):
        assert deliver(d, box, True)["sent"] == 250
        assert deliver(d, box, True, NOW + timedelta(minutes=1))["sent"] == 0
        assert connections == [0, 100, 200]
        assert len(bodies) == 250
    assert d.execute("SELECT COUNT(DISTINCT email) FROM email_log WHERE status='sent'").fetchone()[0] == 250
