"""python -m pipeline.production ...

  tick                 one pass, for the systemd timer: the real edition when switched on, then a requested private run
  brief                what Codex has to write now, with the rules and the source texts (JSON)
  hand-in FILE         check and save Codex's text; "-" reads it from the input (handin.py)
                       both take --issue DATE, or --private for the private run
  doctor               what this server still needs
  rehearse [--now]     ask for a full private run (starts at the next edition's real start time; --now at once)
  status [--issue D]   what the production of an edition is doing, with its timings
  on | off             let this server make the real edition; on needs a passed private run
  studio ...           install, verify or find the approved film studio (studio.py)
"""
from __future__ import annotations

import argparse
import fcntl
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .. import daily_prepare, daily_release, desk as dk
from . import doctor, handin, rehearsal, studio, switch, timing, worker
from .films import load


def due_dates(now=None):
    """The edition being made, after an unfinished one of today, like daily_prepare."""
    now, settings = now or datetime.now(timezone.utc), dk.get_settings(dk.connect())
    dates = [daily_prepare.target_date(now, settings)]
    today = now.astimezone(ZoneInfo(dk.ZONES[settings["publish_zone"]])).date().isoformat()
    if dates[0] != today and daily_release.root_for(today).exists():
        dates.insert(0, today)
    return dates


def tick():
    dk.data_dir().mkdir(parents=True, exist_ok=True)
    with (dk.data_dir() / ".production.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("another pass is working")
            return 0
        if switch.on():
            for date in due_dates():
                print(json.dumps(worker.run(date)), flush=True)
            worker.tidy()
        print(json.dumps(dict(private_run=rehearsal.advance())), flush=True)
        rehearsal.clean()
    return 0


def status(date):
    base = daily_release.root_for(date or due_dates()[-1])
    print(json.dumps(dict(state=load(base / "production/state.json"), timeline=timing.report(timing.read(base))), indent=1, ensure_ascii=False))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["studio"]:
        return studio.main(argv[1:])
    parser = argparse.ArgumentParser(prog="python -m pipeline.production", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="do", required=True)
    for name in ("tick", "doctor", "on", "off"):
        sub.add_parser(name)
    sub.add_parser("rehearse").add_argument("--now", action="store_true")
    sub.add_parser("rehearsal-pass").add_argument("issue")
    for name in ("brief", "hand-in"):
        one = sub.add_parser(name)
        one.add_argument("--issue")
        one.add_argument("--private", action="store_true")
        if name == "hand-in":
            one.add_argument("file")
    sub.add_parser("status").add_argument("--issue")
    a = parser.parse_args(argv)
    if a.do == "tick":
        return tick()
    if a.do in ("brief", "hand-in"):
        given = None if a.do == "brief" else sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8")
        if a.private:
            return rehearsal.inside([a.do, "-"] if given is not None else [a.do], given)
        date = a.issue or due_dates()[-1]
        try:
            answer = handin.brief(date) if given is None else handin.hand_in(date, json.loads(given))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"The text is not valid JSON: {exc}")
        print(json.dumps(answer, indent=1, ensure_ascii=False))
        return 1 if answer.get("refused") else 0
    if a.do == "doctor":
        return doctor.report()
    if a.do == "on":
        print(f"This server makes the real editions from now on. Proof: {json.dumps(switch.turn_on())}")
    elif a.do == "off":
        switch.turn_off()
        print("This server no longer makes the real editions.")
    elif a.do == "rehearse":
        print(json.dumps(rehearsal.request(at_once=a.now), indent=1))
    elif a.do == "rehearsal-pass":
        print(json.dumps(rehearsal.one_pass(a.issue)), flush=True)
    elif a.do == "status":
        return status(a.issue)
    return 0


if __name__ == "__main__":
    sys.exit(main())
