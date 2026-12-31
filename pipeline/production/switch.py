"""Who makes the real edition: this server, or still the desktop. On only after a full private run passed here."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from .. import desk as dk
from .films import load, write


def path():
    return dk.data_dir() / "production-switch.json"


def on():
    return bool((load(path()) or {}).get("on"))


def makes_this_edition():
    """True for a real edition once switched on, and always inside a private run."""
    return on() or os.environ.get("BOUGHT_REHEARSAL") == "1"


def turn_on():
    proof = load(dk.data_dir() / "rehearsal-passed.json")
    if not proof:
        raise SystemExit("Not switched on: no full private run has passed on this server yet (python -m pipeline.production rehearse).")
    write(path(), dict(on=True, at=dk.stamp(datetime.now(timezone.utc)), proof=proof))
    return proof


def turn_off():
    write(path(), dict(on=False, at=dk.stamp(datetime.now(timezone.utc))))


if __name__ == "__main__":
    print(json.dumps(load(path()) or dict(on=False)))
