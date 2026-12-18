#!/usr/bin/env python3
"""Report live Savant slot use on this machine, for the supervisor (no API calls).

Counts established TCP connections to api.subq.ai per process. A connection is roughly one
call in flight. Prints JSON with this campaign's use, everyone else's and the other trial.
  python3 slice_slots.py [samples] [seconds_between]
"""
import json
import os
import re
import socket
import subprocess
import sys
import time

KEY_LIMIT = 10


def subq_ips():
    return {a[4][0] for a in socket.getaddrinfo("api.subq.ai", 443, proto=socket.IPPROTO_TCP)}


def sample(ips):
    out = subprocess.run(["ss", "-tnp"], capture_output=True, text=True).stdout
    per = {}
    for line in out.splitlines():
        if not line.startswith("ESTAB"):
            continue
        cols = line.split()
        peer = cols[4].rsplit(":", 1)[0]
        if peer not in ips:
            continue
        for name, pid in re.findall(r'\("([^"]+)",pid=(\d+)', line):
            try:
                cmd = open(f"/proc/{pid}/cmdline", "rb").read().replace(b"\0", b" ").decode()[:120]
            except OSError:
                cmd = name
            per.setdefault(pid, {"cmd": cmd, "conns": 0})["conns"] += 1
    return per


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    gap = float(sys.argv[2]) if len(sys.argv) > 2 else 5
    ips = subq_ips()
    try:
        other_pid = open(os.path.expanduser("~/eye-live/lifecycle2.pid")).read().strip()
        os.kill(int(other_pid), 0)
        other_alive = True
    except (OSError, ValueError):
        other_pid, other_alive = None, False
    mine, others, trial = [], [], []
    for i in range(n):
        per = sample(ips)
        mine.append(sum(v["conns"] for v in per.values() if "slice_live.py" in v["cmd"]))
        others.append(sum(v["conns"] for v in per.values() if "slice_live.py" not in v["cmd"]))
        trial.append(per.get(other_pid, {}).get("conns", 0) if other_pid else 0)
        if i < n - 1:
            time.sleep(gap)
    flow = None
    try:
        rows = [json.loads(l) for l in open(os.path.expanduser("~/eye-live/lifecycle2/calls.jsonl"))]
        recent = [r for r in rows if r.get("at", 0) > time.time() - 600]
        flow = round(sum(r.get("input", 0) for r in recent) / 10)
    except OSError:
        pass
    print(json.dumps({"key_limit": KEY_LIMIT, "key_minute_tokens": 5_000_000,
                      "other_trial_input_tokens_per_min_last10": flow, "other_trial_alive": other_alive,
                      "other_trial_in_flight": trial, "all_others_in_flight": others,
                      "mine_in_flight": mine,
                      "free_now_estimate": KEY_LIMIT - max(others) - max(mine)}))


if __name__ == "__main__":
    main()
