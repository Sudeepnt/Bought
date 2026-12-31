"""One release-relative schedule for the three public films and all destinations."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .. import desk as dk
from . import store

IST = ZoneInfo("Asia/Kolkata")
RECOVERY_GAP = timedelta(hours=1)


def next_release(desk, now: datetime) -> datetime:
    """The next regular public release, including the newspaper zone's daylight saving."""
    settings = dk.get_settings(desk)
    date = dk.working_date(desk, now)
    return dk.due_at(date, settings).astimezone(IST)


def clocks(release: datetime, slots: str) -> list[datetime]:
    base = release.astimezone(timezone.utc)
    return [(base + timedelta(minutes=n)).astimezone(IST) for n in store.video_slots(slots, stored=True)]


def offsets(release: datetime, form: dict) -> str:
    """Save only offsets, so a delayed newspaper can never cause an early upload."""
    local = release.astimezone(IST)
    if form.get("release_ist") != local.strftime("%H:%M"):
        raise ValueError("The release time changed. Refresh Social and check the new times.")
    minutes = []
    for i in range(1, 4):
        clock = form.get(f"video_{i}", "")
        if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", clock):
            raise ValueError("Choose all three video times in IST.")
        hour, minute = map(int, clock.split(":"))
        minutes.append(((hour - local.hour) * 60 + minute - local.minute) % 1440)
    value = ",".join(map(str, minutes))
    store.video_slots(value)
    return value


def spaced(desk, post, now: datetime) -> bool:
    """Keep late films apart on the same feed, even after a restart or reconnection."""
    scheduled = store.parse(post["scheduled_at"])
    for row in desk.execute("""
        SELECT scheduled_at, COALESCE(posted_at, json_extract(features, '$.dispatched_at')) AS sent
        FROM social_posts WHERE issue=? AND platform=? AND kind='roundup' AND id!=?
          AND status IN ('sending','submitted','restricted','posted')
    """, (post["issue"], post["platform"], post["id"])):
        if row["sent"]:
            # Respect deliberately tighter custom schedules. Legacy equal slots still need spacing.
            gap = abs(scheduled - store.parse(row["scheduled_at"])) or RECOVERY_GAP
            if now < store.parse(row["sent"]) + min(gap, RECOVERY_GAP):
                return False
    return True
