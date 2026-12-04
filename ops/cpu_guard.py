#!/usr/bin/env python3
"""CPU guard for the Hostinger KVM VPS (standard library only).

Hostinger gives a VPS a CPU "battery": it earns 1.2 core-seconds per second (60% of 2 vCPUs), holds at most
8,640, and when empty the VPS is held to 30% CPU until the battery is back to 20%. This service keeps an
estimate of that battery from /proc/stat and keeps heavy jobs from emptying it.

  cpu_guard.py run                    the daemon (one systemd service)
  cpu_guard.py status                 estimate, steal, level, running heavy jobs
  cpu_guard.py can-start <job>        exit 0 only at level OK, outside the no-heavy window, and with no job running
  cpu_guard.py run-job <job> -- cmd   wait for a turn (one heavy job at a time), then run cmd in a limited systemd unit

Settings live in one small file (default /etc/bought/cpu_guard.json), see DEFAULTS. State: /var/lib/bought/cpu_state.json.
"""
import fcntl
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

CONFIG_PATH = os.environ.get("CPU_GUARD_CONFIG", "/etc/bought/cpu_guard.json")
DEFAULTS = {
    "capacity": 8640.0,            # battery size, core-seconds
    "earn_rate": 1.2,              # core-seconds earned per second
    "tick_seconds": 10,
    "ok_above": 0.60,              # fraction of capacity
    "caution_above": 0.40,         # below this: STOP
    "resume_above": 0.55,          # after STOP, resume jobs once the estimate is back above this
    "steal_stop_pct": 20.0,        # steal above this for steal_stop_seconds in a row: STOP
    "steal_stop_seconds": 120,
    "steal_normal_pct": 5.0,       # resume only when steal over the last minute is under this
    "no_heavy_window_utc": ["05:30", "07:00"],   # the daily reader burst; "" to switch off
    "state_file": "/var/lib/bought/cpu_state.json",
    "hourly_log": "/var/log/bought/cpu_guard_hourly.jsonl",
    "log_keep_days": 30,
    "lock_file": "/run/bought-heavy.lock",
    "jobs_file": "/var/lib/bought/heavy_jobs.json",
    "job_prefix": "bought-heavy-",
    "job_user": "bought",          # user the heavy job runs as (root if that user does not exist)
    "job_workdir": "/srv/bought",
    "job_env_file": "/etc/bought/bought.env",
    "job_environment": ["BOUGHT_HOME=/srv/bought/models", "PLAYWRIGHT_BROWSERS_PATH=/srv/bought/models/ms-playwright",
                        "PYTHONUNBUFFERED=1", "HOME=/srv/bought"],
    "job_cpu_quota": "100%",       # one core
    "job_nice": 10,
}
CLK = os.sysconf("SC_CLK_TCK")


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH) as f:
            cfg.update(json.load(f))
    except FileNotFoundError:
        pass
    return cfg


def read_stat():
    """(busy core-seconds so far, steal jiffies, total jiffies) from the first line of /proc/stat."""
    with open("/proc/stat") as f:
        v = [int(x) for x in f.readline().split()[1:]]
    v += [0] * (8 - len(v))
    user, nice, system, idle, iowait, irq, softirq, steal = v[:8]   # guest columns are already inside user/nice
    busy = user + nice + system + irq + softirq
    return busy / CLK, steal, busy + idle + iowait + steal


def uptime():
    with open("/proc/uptime") as f:
        return float(f.read().split()[0])


def now_utc():
    return datetime.now(timezone.utc)


def in_window(cfg, t=None):
    w = cfg.get("no_heavy_window_utc")
    if not w:
        return False
    t = t or now_utc()
    cur = t.hour * 60 + t.minute
    a, b = (int(x[:2]) * 60 + int(x[3:]) for x in w)
    return a <= cur < b if a <= b else (cur >= a or cur < b)


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return default


def level_of(cfg, est, latched):
    frac = est / cfg["capacity"]
    if latched or frac < cfg["caution_above"]:
        return "STOP"
    return "OK" if frac > cfg["ok_above"] else "CAUTION"


def heavy_units(cfg):
    """Names of running heavy-job units (systemd)."""
    p = subprocess.run(["systemctl", "list-units", "--no-legend", "--plain", "--state=running,activating",
                        cfg["job_prefix"] + "*.service"], capture_output=True, text=True)
    return [line.split()[0] for line in p.stdout.splitlines() if line.strip()]


def signal_units(cfg, sig):
    for u in heavy_units(cfg):
        subprocess.run(["systemctl", "kill", "--kill-whom=all", f"--signal={sig}", u], capture_output=True)


def alert(msg):
    print(f"cpu_guard ALERT: {msg}", flush=True)       # the journal; the desk's inbox is not wired in yet


def daemon():
    cfg = load_config()
    state = load_json(cfg["state_file"], None)
    busy, steal, total = read_stat()
    if state is None:
        # first run: rebuild from the boot counters (a new VPS starts full, so this is exact until the cap was hit)
        est = min(cfg["capacity"], cfg["capacity"] + cfg["earn_rate"] * uptime() - busy)
        state = {"est": est, "latched": False, "paused": False, "created": now_utc().isoformat()}
    last = {"t": time.time(), "busy": busy, "steal": steal, "total": total}
    if state.get("boot_busy_seen", 0) > busy:      # rebooted since the last save: counters restarted at zero
        last["busy"], last["steal"], last["total"] = 0.0, 0, 0
    steal_hist = []                                 # (time, steal pct) for the last few minutes
    hour = {"t0": time.time(), "busy": 0.0, "steal_sum": 0.0, "n": 0, "min_est": state["est"], "jobs": set()}
    level_prev = None
    save_tick = 0
    while True:
        time.sleep(cfg["tick_seconds"])
        cfg = load_config()
        busy, steal, total = read_stat()
        t = time.time()
        dt = t - last["t"]
        d_busy = max(0.0, busy - last["busy"])
        d_tot = max(1, total - last["total"])
        steal_pct = 100.0 * max(0, steal - last["steal"]) / d_tot
        last = {"t": t, "busy": busy, "steal": steal, "total": total}
        state["est"] = min(cfg["capacity"], state["est"] + cfg["earn_rate"] * dt - d_busy)
        state["boot_busy_seen"] = busy
        steal_hist = [(ts, p) for ts, p in steal_hist if t - ts <= 300] + [(t, steal_pct)]
        recent = [p for ts, p in steal_hist if t - ts <= cfg["steal_stop_seconds"]]
        steal_high = (len(recent) >= cfg["steal_stop_seconds"] // cfg["tick_seconds"]
                      and min(recent) > cfg["steal_stop_pct"])
        minute = [p for ts, p in steal_hist if t - ts <= 60]
        steal_normal = bool(minute) and sum(minute) / len(minute) < cfg["steal_normal_pct"]
        frac = state["est"] / cfg["capacity"]
        if not state["latched"] and (frac < cfg["caution_above"] or steal_high):
            state["latched"] = True
            alert(f"STOP: estimate {state['est']:.0f} ({frac:.0%}), steal {steal_pct:.1f}%: pausing heavy jobs")
        elif state["latched"] and frac > cfg["resume_above"] and steal_normal:
            state["latched"] = False
            alert(f"resume: estimate {state['est']:.0f} ({frac:.0%}), steal normal")
        level = level_of(cfg, state["est"], state["latched"])
        if level != level_prev:
            print(f"cpu_guard: level {level} (estimate {state['est']:.0f} = {frac:.0%}, steal {steal_pct:.1f}%)", flush=True)
            level_prev = level
        if level == "STOP":
            signal_units(cfg, "SIGSTOP")                # repeating is harmless and catches jobs started meanwhile
            state["paused"] = True
        elif state["paused"]:
            signal_units(cfg, "SIGCONT")
            state["paused"] = False
        units = heavy_units(cfg)
        hour["busy"] += d_busy
        hour["steal_sum"] += steal_pct
        hour["n"] += 1
        hour["min_est"] = min(hour["min_est"], state["est"])
        hour["jobs"].update(units)
        record = {"est": round(state["est"], 1), "frac": round(frac, 3), "steal_pct": round(steal_pct, 2),
                  "level": level, "window": in_window(cfg), "jobs": units, "time": now_utc().isoformat(timespec="seconds")}
        state.update(record)
        save_tick += 1
        if save_tick % 3 == 0:
            save_json(cfg["state_file"], state)
        if t - hour["t0"] >= 3600:
            write_hourly(cfg, hour, state, t)
            hour = {"t0": t, "busy": 0.0, "steal_sum": 0.0, "n": 0, "min_est": state["est"], "jobs": set()}


def write_hourly(cfg, hour, state, t):
    line = {"time": now_utc().isoformat(timespec="seconds"), "estimate": round(state["est"]),
            "min_estimate": round(hour["min_est"]), "avg_cores": round(hour["busy"] / (t - hour["t0"]), 3),
            "avg_steal_pct": round(hour["steal_sum"] / max(1, hour["n"]), 2), "jobs": sorted(hour["jobs"])}
    path = cfg["hourly_log"]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    keep_after = time.time() - cfg["log_keep_days"] * 86400
    rows = []
    for raw in open(path).read().splitlines() if os.path.exists(path) else []:
        try:
            r = json.loads(raw)
            if datetime.fromisoformat(r["time"]).timestamp() >= keep_after:
                rows.append(raw)
        except (ValueError, KeyError):
            pass
    rows.append(json.dumps(line))
    with open(path, "w") as f:
        f.write("\n".join(rows) + "\n")


def current(cfg):
    st = load_json(cfg["state_file"], None)
    if not st or time.time() - datetime.fromisoformat(st["time"]).timestamp() > 60:
        return None
    return st


def status():
    cfg = load_config()
    st = current(cfg)
    if not st:
        print("cpu_guard is not running (no fresh state): treat as STOP")
        return 2
    print(f"battery estimate {st['est']:.0f} / {cfg['capacity']:.0f} core-seconds ({st['frac']:.0%})")
    print(f"steal {st['steal_pct']:.1f}%   level {st['level']}   no-heavy window {'ACTIVE' if st['window'] else 'off'} "
          f"({'-'.join(cfg['no_heavy_window_utc']) if cfg['no_heavy_window_utc'] else 'none'} UTC)")
    print("heavy jobs running:", ", ".join(heavy_units(cfg)) or "none")
    return 0


def can_start(job, quiet=False):
    cfg = load_config()
    st = current(cfg)
    reason = None
    if not st:
        reason = "guard not running"
    elif st["level"] != "OK":
        reason = f"level {st['level']} (estimate {st['frac']:.0%}, steal {st['steal_pct']:.1f}%)"
    elif in_window(cfg):
        reason = "inside the no-heavy window"
    elif heavy_units(cfg):
        reason = "another heavy job is running: " + ", ".join(heavy_units(cfg))
    if reason:
        if not quiet:
            print(f"wait: cannot start '{job}': {reason}")
        return False
    if not quiet:
        print(f"ok to start '{job}'")
    return True


def run_job(job, cmd):
    """Queue behind the lock, wait for OK, then run cmd under systemd limits. Returns its exit code."""
    cfg = load_config()
    os.makedirs(os.path.dirname(cfg["lock_file"]), exist_ok=True)
    lock = open(cfg["lock_file"], "w")
    print(f"queued '{job}'", flush=True)
    fcntl.flock(lock, fcntl.LOCK_EX)                    # one heavy job at a time: the rest wait here in order
    waited = False
    while True:
        cfg = load_config()
        st = current(cfg)
        ok = st and st["level"] == "OK" and not in_window(cfg)
        if ok:
            break
        if not waited:
            print(f"'{job}' waiting for the guard (level {st['level'] if st else 'unknown'}"
                  f"{', window' if in_window(cfg) else ''})", flush=True)
            waited = True
        time.sleep(30)
    user = cfg["job_user"]
    if subprocess.run(["id", user], capture_output=True).returncode != 0:
        user = "root"
    unit = cfg["job_prefix"] + "".join(c if c.isalnum() or c in "-_" else "-" for c in job)
    args = ["systemd-run", f"--unit={unit}", "--collect", "--wait", "--pipe", f"--uid={user}",
            "-p", f"Nice={cfg['job_nice']}", "-p", "IOSchedulingClass=idle", "-p", f"CPUQuota={cfg['job_cpu_quota']}",
            "-p", f"WorkingDirectory={cfg['job_workdir']}", "-p", "MemoryMax=6G"]
    if os.path.exists(cfg["job_env_file"]):
        args += ["-p", f"EnvironmentFile={cfg['job_env_file']}"]
    for e in cfg["job_environment"]:
        args += ["-p", f"Environment={e}"]
    args += ["--"] + cmd
    started = time.time()
    rc = subprocess.run(args).returncode
    jobs = load_json(cfg["jobs_file"], [])
    jobs.append({"job": job, "start": datetime.fromtimestamp(started, timezone.utc).isoformat(timespec="seconds"),
                 "seconds": round(time.time() - started, 1), "rc": rc})
    save_json(cfg["jobs_file"], jobs[-500:])
    return rc


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 1
    cmd = argv[1]
    if cmd == "run":
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        daemon()
    elif cmd == "status":
        return status()
    elif cmd == "can-start" and len(argv) >= 3:
        return 0 if can_start(argv[2]) else 1
    elif cmd == "run-job" and len(argv) >= 5 and argv[3] == "--":
        return run_job(argv[2], argv[4:])
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
