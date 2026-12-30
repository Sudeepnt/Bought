"""What each production stage really took. One line per event, so a killed process loses nothing.

Several processes add lines (daily preparation, the production worker), so each line is one short append.
report() turns them into active work, queue time and overlaps for Admin.
"""
from __future__ import annotations

import json
import os
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

NAME = "production-events.jsonl"
PROCESS = uuid.uuid4().hex[:10]
GROUPS = {                       # shown in this order
    "scraping": "Scraping", "source_checks": "Source page checks", "source_review": "Choosing stories (Codex)",
    "writing": "Writing articles (Codex)", "film_scripts": "Film scripts (Codex)",
    "narration": "Narration", "captions": "Caption timing", "rendering": "Rendering films", "encoding": "Encoding for playback",
    "listen": "Listen audio", "assembly": "Assembling the paper", "validation": "Validation",
}


def clock():
    return datetime.now(timezone.utc)


def iso(when):
    return when.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


INSIDE = {"validation": "encoding"}       # the release checks run the encoder: its time is not validation time


def parse(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class Log:
    """production-events.jsonl of one issue. Recording must never break the work it measures."""

    def __init__(self, base, now=clock):
        self.path, self.now = Path(base) / NAME, now
        self._lock, self._reached = threading.Lock(), set()

    def add(self, event, group, name="", **extra):
        row = dict(at=iso(self.now()), process=PROCESS, pid=os.getpid(), event=event, group=group, name=name or group, **extra)
        data = (json.dumps(row, ensure_ascii=False) + "\n").encode()
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o640)
                try:
                    os.write(fd, data)
                finally:
                    os.close(fd)
        except OSError as exc:
            print(f"timing: {exc}", flush=True)

    @contextmanager
    def stage(self, group, name="", **extra):
        run = uuid.uuid4().hex[:10]
        self.add("start", group, name, run=run, **extra)
        try:
            yield
        except BaseException as exc:
            self.add("failed", group, name, run=run, error=f"{type(exc).__name__}: {exc}"[:300])
            raise
        self.add("done", group, name, run=run)

    def milestone(self, name):
        """The first time only: a retry must not move a time that was already reached."""
        if name not in self._reached and not any(r["event"] == "milestone" and r["name"] == name for r in read(self.path.parent)):
            self.add("milestone", "milestone", name)
        self._reached.add(name)


def read(base):
    try:
        lines = (Path(base) / NAME).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    rows = []
    for line in lines:
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue                    # the last line of a machine that lost power
    return rows


def union(spans):
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def seconds(spans):
    return sum((b - a).total_seconds() for a, b in spans)


def without(spans, holes):
    """The parts of spans that no hole covers."""
    out = []
    for a, b in spans:
        for c, d in holes:
            if d <= a or c >= b:
                continue
            if c > a:
                out.append([a, c])
            a = max(a, d)
        if a < b:
            out.append([a, b])
    return out


def shared(one, two):
    total = 0.0
    for a, b in one:
        for c, d in two:
            total += max(0.0, (min(b, d) - max(a, c)).total_seconds())
    return total


def alive(row):
    return bool(row.get("pid")) and Path(f"/proc/{row['pid']}").exists()


def runs(events, now):
    """[(group, name, start, end, outcome)]. A start without an end is still going on while its process lives.
    Otherwise it was interrupted, and it counts up to the last thing that process recorded.
    Work done outside this server (Codex) is still going on until it is handed in."""
    ends = {r["run"]: r for r in events if r["event"] in ("done", "failed") and r.get("run")}
    last = {}
    for r in events:
        last[r["process"]] = parse(r["at"])
    out = []
    for r in events:
        if r["event"] != "start":
            continue
        end = ends.get(r["run"])
        if end:
            out.append((r["group"], r["name"], parse(r["at"]), parse(end["at"]), end["event"]))
        elif r.get("outside"):
            out.append((r["group"], r["name"], parse(r["at"]), max(last.values()), "running"))
        elif not alive(r):
            out.append((r["group"], r["name"], parse(r["at"]), max(parse(r["at"]), last[r["process"]]), "interrupted"))
        else:
            out.append((r["group"], r["name"], parse(r["at"]), now, "running"))
    return out


def report(events, now=None):
    """Active time (someone was working on it), queue time (it was ready but nobody was), and what ran together."""
    now = now or clock()
    work = runs(events, now)
    stages, spans = [], {}
    for group, label in GROUPS.items():
        mine = [w for w in work if w[0] == group]
        if not mine:
            continue
        active = union([w[2], w[3]] for w in mine)
        if group in INSIDE:
            active = without(active, union([w[2], w[3]] for w in work if w[0] == INSIDE[group])) or active
        spans[group] = active
        waiting = []
        names = {w[1] for w in mine} | {e["name"] for e in events if e["event"] == "queued" and e["group"] == group}
        for name in names:
            own = sorted((w for w in mine if w[1] == name), key=lambda w: w[2])
            asked = sorted(parse(e["at"]) for e in events if e["event"] == "queued" and e["group"] == group and e["name"] == name)
            points = [(t, "ask") for t in asked[:1]] + [(w[3], "again") for w in own if w[4] in ("failed", "interrupted")]
            for t, _ in points:
                after = [w[2] for w in own if w[2] >= t]
                if after and min(after) > t:
                    waiting.append([t, min(after)])
        queue = seconds(union(waiting)) - shared(union(waiting), active)
        stages.append(dict(group=group, label=label, start=iso(active[0][0]), end=iso(active[-1][1]),
                           active_s=round(seconds(active), 1), queue_s=round(max(0.0, queue), 1),
                           spans=[[iso(a), iso(b)] for a, b in active], runs=len(mine),
                           failures=sum(w[4] == "failed" for w in mine), interrupted=sum(w[4] == "interrupted" for w in mine),
                           running=any(w[4] == "running" for w in mine)))
    order = list(spans)
    overlaps = [dict(a=GROUPS[a], b=GROUPS[b], seconds=round(s, 1)) for i, a in enumerate(order) for b in order[i + 1:]
                if (s := shared(spans[a], spans[b])) >= 1]
    everything = union(x for s in spans.values() for x in s)
    first = min((parse(e["at"]) for e in events), default=None)
    end = max((b for _, b in everything), default=first)
    elapsed = (end - first).total_seconds() if first and end else 0.0
    return dict(stages=stages, overlaps=sorted(overlaps, key=lambda o: -o["seconds"]),
                milestones={e["name"]: e["at"] for e in reversed(events) if e["event"] == "milestone"},
                started_at=iso(first) if first else None, elapsed_s=round(elapsed, 1),
                working_s=round(seconds(everything), 1), idle_s=round(max(0.0, elapsed - seconds(everything)), 1))
