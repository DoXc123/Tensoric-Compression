#!/usr/bin/env python3
"""Start or inspect the OpenCode/Savant experiments. Status is offline by default."""
import argparse
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from supervisor.contracts import digest, sha256_hex
from supervisor.experiment.metered import load_receipt, ReplayObjectError, usage_counts
from supervisor.experiment.opencode_live import (Campaign, EXE, Halt, MODEL, load,
                                                 now, save)
from supervisor.experiment.util import parse_utc

STAGES = ("worker", "calibration", "pilot", "scale")
CURRENT = BASE / "runs" / "load-20261217.JM9vNyCl"


def locked(folder):
    if not (folder/"lock").exists():
        return False
    with (folder/"lock").open("r") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def settled(folder, record):
    """Compare the durable reservation and metered receipt with the relay."""
    key = record["request_sha256"]
    receipt = load_receipt(folder/"receipts", key)
    if not receipt or receipt["model_returned"] != MODEL or any(
            receipt[k] != record[k] for k in ("content", "finish_reason", "usage")):
        return False
    with closing(sqlite3.connect((folder/"attempts.sqlite3").as_uri()+"?mode=ro", uri=True)) as db:
        rows = db.execute("""
            SELECT r.logical_key,r.response_sha256,r.usage_input,r.usage_output,
                   s.actual_input,s.actual_output,r.status,s.status
            FROM requests r LEFT JOIN reservations s ON r.request_id=s.request_id
            WHERE r.status != 'rate_limited' OR s.status IS NOT 'released'
        """).fetchall()
    counts = usage_counts(record["usage"])
    if record["finish_reason"] == "length":
        # A metered length stop settles usage without committing a result hash.
        failure = folder/"failure.json"
        return (None not in counts and failure.is_file()
                and load(failure).get("error") == "TruncatedCompletion"
                and not any((folder/f).exists() for f in ("result.json", "pending.json", "hold.json"))
                and rows == [(key, None, *counts, *counts, "truncated", "settled")])
    return rows == [(key, receipt["response_sha256"], *counts, *counts, "completed", "settled")]


def check_hold(folder):
    """An operator may abandon a scale packet without releasing its reservation."""
    hold = load(folder/"hold.json")
    pending = load(folder/"pending.json")
    body = load(folder/"body.json")
    key = digest(body)
    if (folder.parent.parent.name != "scale" or "-raw-" not in folder.name
            or hold["decision"] != "abandon without retry" or hold["job"] != folder.name
            or hold["pending_sha256"] != digest(pending) or pending["request_sha256"] != key
            or body["model"] != MODEL or body["max_tokens"] != pending["max_output"]
            or pending["identity"] != digest([folder.name, body["messages"][-1]["content"],
                                              pending["cap"], pending["max_output"], MODEL])
            or any((folder/f).exists() for f in ("provider.json", "result.json",
                                                 "failure.json", "receipts"))):
        raise ValueError("hold evidence changed")
    with closing(sqlite3.connect((folder/"attempts.sqlite3").as_uri()+"?mode=ro", uri=True)) as db:
        rows = db.execute("""
            SELECT r.run_id,r.request_id,r.logical_key,r.attempt,r.status,s.status,
                   r.usage_input,r.usage_output,r.response_sha256,s.actual_input,s.actual_output,
                   s.input_tokens,s.max_output_tokens
            FROM requests r LEFT JOIN reservations s ON r.request_id=s.request_id
        """).fetchall()
    if rows != [(folder.name, hold["request_id"], key, pending["attempt"], "uncertain",
                 "uncertain", None, None, None, None, None, pending["measured_input"],
                 pending["max_output"])]:
        raise ValueError("held ledger changed")


def rejected_over_cap(folder, record):
    failure = folder/"failure.json"
    if not failure.exists() or load(failure).get("error") != "provider cap exceeded":
        return False
    usage = record["usage"]
    return (usage["prompt_tokens"] > record["cap"] or
            usage["completion_tokens"] > record["max_output"])


def inspect(folder, verify=False):
    busy = locked(folder)
    state = load(folder/"status.json") if (folder/"status.json").exists() else {}
    scores = load(folder/"scores.json") if (folder/"scores.json").exists() else {}
    calls = folder/"calls"
    rows = []
    issues = []
    metered = 0
    held = set()
    rejected = []
    truncated = []
    for path in calls.glob("*/hold.json"):
        try:
            check_hold(path.parent)
            held.add(path.parent.name)
        except (KeyError, IndexError, TypeError, ValueError, OSError, sqlite3.Error) as exc:
            issues.append(path.parent.name+" invalid hold "+type(exc).__name__)
    if verify and not busy:
        for db in calls.glob("*/attempts.sqlite3"):
            if db.parent.name not in held and not (db.parent/"provider.json").exists():
                issues.append(db.parent.name+" unverified ledger")
        for receipts in calls.glob("*/receipts"):
            if not (receipts.parent/"attempts.sqlite3").exists():
                issues.append(receipts.parent.name+" missing ledger")
    for path in sorted(calls.glob("*/provider.json")):
        record = load(path)
        if verify:
            body_path = path.parent/"body.json"
            body = load(body_path) if body_path.exists() else None
            result = path.parent/"result.json"
            if body is None or digest(body) != record["request_sha256"] or record["model"] != MODEL:
                issues.append(path.parent.name + " request mismatch")
            verified = False
            if (path.parent/"attempts.sqlite3").exists() and (
                    result.exists() or (path.parent/"failure.json").exists() or not busy):
                try:
                    if settled(path.parent, record):
                        metered += 1
                        verified = True
                    else:
                        issues.append(path.parent.name+" settlement mismatch")
                except (KeyError, OSError, sqlite3.Error, ReplayObjectError) as exc:
                    issues.append(path.parent.name+" invalid settlement "+type(exc).__name__)
            if result.exists():
                entry = load(result)
                response = entry["response"]
                if digest(response) != entry["response_sha256"] or any(
                        response.get(k) != v for k,v in record.items()):
                    issues.append(path.parent.name + " response mismatch")
            elif verified and record["finish_reason"] == "length":
                truncated.append(path.parent.name)
                if (record["usage"]["prompt_tokens"] > record["cap"] or
                        record["usage"]["completion_tokens"] > record["max_output"]):
                    issues.append(path.parent.name+" truncated response exceeded cap")
            elif verified and rejected_over_cap(path.parent, record):
                rejected.append(path.parent.name)
            elif not busy:
                issues.append(path.parent.name + " incomplete OpenCode receipt")
        rows.append(record.get("usage") or {})
    if verify:
        for path in calls.glob("*/result.json"):
            if not (path.parent/"provider.json").exists():
                issues.append(path.parent.name+" missing provider receipt")
        for path in calls.glob("*/body.json"):
            if path.parent.name not in held and not (path.parent/"provider.json").exists() and not busy:
                issues.append(path.parent.name+" missing response")
    pending = [p.parent.name for p in calls.glob("*/pending.json") if p.parent.name not in held]
    if pending and not busy:
        issues.append("unsettled: " + ", ".join(pending))
    status = state.get("status", "waiting")
    stamp = state.get("heartbeat")
    age = int(time.time()-parse_utc(stamp).timestamp()) if stamp else None
    if not busy and not status.startswith("complete") and status != "waiting":
        status = "inactive / " + status
    if busy and age is not None and age > 60:
        status = "stale heartbeat"
    if folder.name == "worker" and (calls/"service/result.json").exists():
        status = "complete"
    total_in = sum(r.get("prompt_tokens",0) for r in rows)
    cached = sum((r.get("prompt_tokens_details") or {}).get("cached_tokens",0) for r in rows)
    total_out = sum(r.get("completion_tokens",0) for r in rows)
    comparisons = {}
    for arm in ("A","B","C","D"):
        for mode in ("closed","expanded"):
            reviews = [row for row in scores.values()
                       if row.get("arm")==arm and row.get("mode")==mode]
            if reviews:
                comparisons[arm+"-"+mode] = {
                    "returned":len(reviews),
                    "correct_with_required_sources":sum(r["passed"] for r in reviews)}
    for label, method in (("E-raw","raw"),("F-lexical","lexical"),("recent","recent")):
        reviews = [row for key,row in scores.items()
                   if f"-control-{method}-" in key and "passed" in row]
        if reviews:
            comparisons[label] = {"returned":len(reviews),
                                  "correct_with_required_sources":sum(r["passed"] for r in reviews)}
    return {"stage":folder.name,"status":status,"active":busy,"heartbeat":stamp,
            "stopped":(folder/"STOP").exists(), "stream_lines":state.get("lines"),
            "verified_settlements":metered if verify else None,
            "progress":state.get("progress_at"),"job":state.get("job"),"started":state.get("started"),
            "reviews":comparisons,
            "last_completed":state.get("last_complete"),"reason":state.get("reason"),
            "pending":pending,"held_uncertain":sorted(held),"verified_over_cap":rejected,
            "verified_truncations":truncated,
            "issues":issues,"provider_receipts":len(rows),
            "OpenCode_receipts":len(list(calls.glob("*/result.json"))),
            "failed_jobs":sum(r["status"]=="failed" for r in scores.values()),
            "input":total_in,"output":total_out,"cached_input":cached,
            "estimated_usd":round(((total_in-cached)*.1+cached*.01+total_out*.5)/1e6,6)}


def describe(root, verify=False):
    report = [inspect(root/s,verify) for s in STAGES]
    print(json.dumps({"run":str(root),"controller":locked(root),"at":now(),
                      "stopped":(root/"STOP").exists(),
                      "completed_receipts":sum(s["OpenCode_receipts"] for s in report),
                      "verified_settlements":sum(s["verified_settlements"] for s in report) if verify else None,
                      "stages":report},indent=2),flush=True)
    return any(s["issues"] for s in report)


def campaign(root, stage, until):
    from supervisor.experiment import competition_live, scale_live
    if stage in ("pilot","calibration"):
        mod = "long_pilot" if stage=="pilot" else "competition_live"
        subprocess.run([sys.executable,"-B","-m","supervisor.experiment."+mod,
                        str(root/stage),"--live",*(["--until",until] if until else [])],cwd=BASE,check=True)
        return
    if stage == "worker":
        plan = {"stop_at_utc":until,"model":MODEL,"task":competition_live.WORKER}
    else:
        plan = {"stop_at_utc":until,"model":MODEL,"stage":"L4 structured direct reading",
                "sizes":list(scale_live.SIZES),"caps":list(scale_live.WIDTHS),
                "raw_widths":"all sizes and overlap profiles",
                "fixtures":sha256_hex(scale_live.FIXTURES.read_bytes()),
                "prompts":digest([scale_live.RAW,scale_live.PACKED,scale_live.TASK])}
    c = Campaign(root/stage,plan,live=True)
    thread = threading.Thread(target=c.pulse,daemon=True)
    thread.start()
    try:
        if stage == "worker":
            result = c.call("service",competition_live.WORKER,16384,4096)
            if result != {"name":"Hazel","value":"empty","version":1}:
                raise Halt("unexpected service handoff")
            scores = {}
        else:
            scores = scale_live.run(c)
        c.update(status="complete with failures" if any(
            row["status"]=="failed" for row in scores.values()) else "complete")
    except BaseException as exc:
        c.update(status="halted",reason=str(exc)[:240])
        raise
    finally:
        c.finished.set()
        thread.join()
        c.lock.close()


def supervise(root, until):
    with (root/"lock").open("a") as guard:
        fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        def stopped():
            return (root/"STOP").exists() or bool(until and time.time() >= parse_utc(until).timestamp())

        def ensure(stage):
            folder = root/stage
            while locked(folder) and not stopped():
                time.sleep(10)
            if stopped() or (folder/"STOP").exists():
                return
            state = inspect(folder, True)
            if state["issues"] or state["pending"]:
                raise Halt("inspect receipts before restarting " + stage)
            if not state["status"].startswith("complete"):
                campaign(root, stage, until)

        ensure("worker")
        if stopped():
            return
        # Use the second slot for the context sweep when calibration finishes.
        with ThreadPoolExecutor(max_workers=2) as pool:
            pilot = pool.submit(ensure, "pilot")
            ensure("calibration")
            ensure("scale")
            pilot.result()
        if stopped():
            return
        save(root/"summary.json",{"finished":now(),"stages":[inspect(root/s, True) for s in STAGES]})


def resume(root, until):
    """An explicit resume is the only command that clears operator stops."""
    with (root/"control.lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        if locked(root) or any(locked(root/s) for s in STAGES):
            raise Halt("controller or workers active")
        if not (root/"STOP").exists() or not (root/"worker/plan.json").is_file():
            raise Halt("expected a paused overnight run")
        if describe(root, True):
            raise Halt("inspect receipts before resuming")
        markers = [folder/"STOP" for folder in [root, *(root/s for s in STAGES)]
                   if (folder/"STOP").exists()]
        try:
            for path in reversed(markers):
                path.unlink()
            launch(root, until, False)
        except BaseException:
            for path in markers:
                path.touch()
            raise


def launch(root, until, foreground):
    if locked(root):
        print("Controller already running. No duplicate launched.")
        return
    if (root/"STOP").exists():
        raise Halt("stopped by operator")
    from supervisor.provider import tiktoken_counter
    tiktoken_counter()("Hazel")
    if not EXE.is_file():
        raise Halt("OpenCode binary unavailable")
    seconds = int(parse_utc(until).timestamp()-time.time()) if until else None
    if seconds is not None and seconds < 60:
        raise Halt("deadline passed or too close")
    if foreground:
        supervise(root,until)
        return
    # Deliberately pass no API key in arguments, environment overrides or unit files.
    unit = "tensoric-overnight-" + digest(str(root))[:12]
    cmd = ["systemd-run","--user","--collect","--unit="+unit,
           "--property=WorkingDirectory="+str(BASE),"--property=UMask=0077",
           "--property=RuntimeMaxSec="+(str(seconds+90) if until else "infinity"),"--property=KillMode=control-group",
           "--setenv=PYTHONPATH="+os.environ.get("PYTHONPATH",""),
           "--setenv=TIKTOKEN_CACHE_DIR="+os.environ.get("TIKTOKEN_CACHE_DIR","/tmp/data-gym-cache"),
           sys.executable,"-B",str(Path(__file__).resolve()),"start","--live",
           "--foreground","--root",str(root),*(["--until",until] if until else [])]
    subprocess.run(cmd,check=True)
    print("Service",unit,"deadline:",until or "none (until finished or stopped)")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",nargs="?",default="status",
                        choices=["status","verify","watch","start","resume","stop"])
    parser.add_argument("--root",type=Path,default=CURRENT)
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--foreground",action="store_true")
    parser.add_argument("--until",help="optional UTC deadline ending in Z. Default is no time limit")
    args = parser.parse_args()
    root = args.root.resolve()
    if not root.is_relative_to((BASE/"runs").resolve()) or root == BASE/"runs":
        parser.error("choose a private subdirectory under runs/")
    if args.command in ("start","resume"):
        if not args.live:
            parser.error("start and resume require --live and send real Savant requests")
        plans = [load(p)["stop_at_utc"] for p in root.glob("*/plan.json")]
        until = args.until or (plans[0] if plans else None)
        if (until and not until.endswith("Z")) or any(p != until for p in plans):
            parser.error("use the frozen UTC deadline, or --until for a new run")
        if args.command=="resume":
            if args.foreground or not root.is_dir():
                parser.error("resume requires an existing run and uses a detached service")
            resume(root,until)
        else:
            root.mkdir(parents=True,exist_ok=True)
            launch(root,until,args.foreground)
    elif not root.is_dir():
        parser.error("run directory not found")
    elif args.command=="stop":
        with (root/"control.lock").open("a") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX)
            (root/"STOP").touch()
            for stage in STAGES:
                if (root/stage).is_dir():
                    (root/stage/"STOP").touch()
        print("Stop requested. Allow active requests to settle.")
    elif args.command=="watch":
        while True:
            describe(root)
            if not locked(root) and not any(locked(root/s) for s in STAGES):
                return
            time.sleep(30)
    else:
        return int(describe(root,args.command=="verify"))
    return 0


if __name__=="__main__":
    sys.exit(main())
