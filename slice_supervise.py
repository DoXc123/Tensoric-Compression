"""One host-side cron pass. Keep process control outside the Sol sandbox."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import subprocess
import sys

import slice_live

ROOT = Path("runs/thin-slice/night")
MODEL = "gpt-6.2-sol"
SEEDS = range(1, 61)


def stopped(root):
    return any((d / "STOP").exists() for d in (root, root.parent))


def worker_alive(root):
    # The worker holds an exclusive lock for its whole lifetime, including Gate waits.
    with (root / "lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def pending(events, done):
    failures = Counter(e["seed"] for e in events if e["event"] == "seed_failed")
    return [s for s in SEEDS if s not in done and failures[s] < 3]


def events_at(root):
    # A worker may still be appending the last line.
    with (root / "log.jsonl").open() as f:
        return [json.loads(line) for line in f if line.endswith("\n")]


def checkin(root, note):
    with (root / "checkins.md").open("a") as f:
        f.write(f"- {slice_live.now()} | Sol | {' '.join(note.split())}\n")


def supervise(root, inspect):
    if stopped(root):
        return
    status = json.loads((root / "status.json").read_bytes())
    policy = root.parent / "limits.json"
    limits = json.loads(policy.read_bytes())
    shared_cap = limits.get("shared_cap")
    if status["mode"] != "live" or type(shared_cap) is not int or shared_cap not in (0, 1):
        raise ValueError("expected the live campaign and a shared_cap of 0 or 1")
    events = events_at(root)
    done = [s for s in SEEDS if (root / f"seed-{s:03}/result.json").exists()]
    todo = pending(events, done)
    alive = worker_alive(root)
    gate = slice_live.Gate(policy)
    other = gate._others_alive()
    action = "monitor"
    if not alive and todo and not inspect and not other and not stopped(root):
        with Path(f"{root}.out").open("a") as out:
            proc = subprocess.Popen([sys.executable, "-B", "slice_live.py", "run",
                                     "--campaign", str(root), "--seeds", ",".join(map(str, todo)),
                                     "--live", "--quiet"], stdin=subprocess.DEVNULL,
                                    stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        action = f"restart requested pid {proc.pid}"
    checks = {}
    if done:
        for script in ("slice_report.py", "slice_audit.py"):
            run = subprocess.run([sys.executable, "-B", script, str(root)], capture_output=True,
                                 text=True, timeout=90)
            if run.returncode:
                checks[script] = run.stderr[-500:]
            elif script == "slice_audit.py":
                checks["audit"] = json.loads(run.stdout)
    if not todo and not alive and not checks.keys() - {"audit"}:
        if len(done) < len(SEEDS) and not (root / "review-required").exists():
            checkin(root, f"finished {len(done)}/60, retry limit reached for {sorted(set(SEEDS)-set(done))}")
            (root / "review-required").touch()
        return
    slots = subprocess.run([sys.executable, "-B", "slice_slots.py", "12", "5"],
                           capture_output=True, text=True, timeout=100)
    if stopped(root):
        return
    journal = root / "checkins.md"
    history = journal.read_text().splitlines()[-8:] if journal.exists() else []
    now = datetime.now(timezone.utc)
    errors = [e for e in events_at(root) if e["event"] in
              ("throttled", "gateway", "call_error", "seed_failed", "invalid_kept")
              and (now - datetime.fromisoformat(e["at"])).total_seconds() <= 1800]
    packet = dict(history=history, alive_before=alive, action=action, other_before=other,
                  alive_now=worker_alive(root), status=json.loads((root / "status.json").read_bytes()),
                  limits=limits, host_slots=json.loads(slots.stdout) if not slots.returncode else None,
                  checks=checks, errors_last_30_minutes=errors, done=done,
                  mode="inspect" if inspect else "normal")
    prompt = Path("slice_supervise_prompt.md").read_text() + "\n" + json.dumps(packet)
    last = Path(f"{root}.sol.pending.txt")
    last.write_text("")
    log = Path(f"{root}.sol.log")
    with log.open("w") as out:
        proc = subprocess.run(["timeout", "-k", "10", "690", "codex", "exec", "--ephemeral",
                               "-m", MODEL, "--sandbox", "read-only" if inspect else "workspace-write",
                               "--color", "never", "-o", str(last), "-"],
                              input=prompt, text=True, stdout=out, stderr=subprocess.STDOUT)
    if stopped(root):
        return
    if proc.returncode or not last.exists() or not last.read_text().strip():
        raise RuntimeError(f"codex exec exit {proc.returncode}, see {log}")
    checkin(root, f"{action} | done {len(done)}/60 | {last.read_text()}")
    last.replace(Path(f"{root}.sup.last.txt"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--inspect", action="store_true", help="read-only Sol, never restart Savant")
    modes.add_argument("--cron", action="store_true", help="supervise the existing live campaign")
    args = parser.parse_args()
    if stopped(ROOT):
        return
    with (ROOT / "supervisor.lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        try:
            supervise(ROOT, args.inspect)
        except Exception as exc:
            checkin(ROOT, f"supervisor error {exc}")
            raise


if __name__ == "__main__":
    main()
