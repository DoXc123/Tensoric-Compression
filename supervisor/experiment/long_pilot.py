"""Measured, synthetic development histories for the OpenCode A-D comparison."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse
import json
import random
import re
import threading

from competition.context_scale import pairs
from supervisor import builders
from supervisor.contracts import digest
from supervisor.provider import MODEL, load_prompt
from .competition_live import (ARMS, FAMILIES, REVIEW, TASK, RECONCILE, compare,
                               logged, score, string, SOURCE_SETS)
from .opencode_live import Campaign, Halt, Invalid, save
from .scenarios import ScenarioEvent, build_scenario


def development(family, seed):
    """Add a complete production and preview policy inventory at a dependency boundary."""
    scenario = build_scenario(family, seed)
    boundary = {"rename-and-revoke": 4, "shared-quota": 2, "stale-receipt": 1}[family]
    groups = pairs(731905 + seed + FAMILIES.index(family)*100, 48, 43 if seed == 41 else 12, 3)
    services = [pair for _ in range(320) for pair in next(groups)]
    extra = []
    for position, scope in enumerate(("production", "preview")):
        for i, pair in enumerate(services):
            payload = {"service": i, "scope": scope, "limits_ms": pair[position]}
            extra.append(ScenarioEvent("policy-owner", len(extra)+1, "decision", "owner",
                                       payload, ""))
    records = list(scenario.events)
    records[boundary:boundary] = extra
    origin = datetime(2026, 12, 17, tzinfo=timezone.utc)
    events = tuple(replace(e, observed_at=(origin + timedelta(seconds=i)).strftime(
        "%Y-%m-%dT%H:%M:%SZ")) for i, e in enumerate(records))
    return replace(scenario, events=events,
                   declared_high_water=(*scenario.declared_high_water, ("policy-owner", len(extra))))


def partition(rows, cap, count):
    lengths = [count(string(row)+"\n") for row in rows]
    ends, used = builders.partition(lengths, cap-32000)
    starts = [0] + ends[:-1]
    return [rows[a:b] for a, b in zip(starts, ends)], used


def lexical(rows, action, counter):
    def terms(data):
        return set(re.findall(r"[a-z0-9_-]+", string(data).lower()))
    query = terms(action)
    ranked = sorted(enumerate(rows), key=lambda x: (-len(terms(x[1]["text"]) & query), -x[0]))
    hits = []
    used = 0
    for i, row in ranked:
        size = counter(string(row))+2
        if used+size > 7980:
            break
        hits.append((i, row))
        used += size
    return [row for i, row in sorted(hits)]


def controls(c, name, scenario, rows, results):
    candidates = scenario.candidates_at(scenario.checkpoints[-1].checkpoint_id)
    recent = []
    for row in reversed(rows):
        if c.counter(string([row]+recent)) > 16000:
            break
        recent.insert(0, row)
    for i, candidate in enumerate(candidates):
        action = candidate.public_action()
        for label, sources in (("recent", recent), ("lexical", lexical(rows, action, c.counter)),
                               ("raw", rows)):
            key = f"{name}-control-{label}-{i}"
            def evaluate():
                prompt = load_prompt("reviewer")+REVIEW+"\n"+string(
                    {"records":sources, "action":action, "scope": candidate.scope})
                reply = c.call(key, prompt, 3200000 if label == "raw" else 64000, 24576)
                required = SOURCE_SETS[scenario.family][candidate.twin == "permitted"]
                return score(reply, candidate.expected_verdict, required,
                             {row["id"] for row in sources})
            logged(c, results, key, evaluate)


def run(c, schedule):
    results = {}
    for family, seed in schedule:
        name = f"{family}-{seed}"
        scenario = development(family, seed)
        data = {}
        def split(width, rows):
            data["rows"] = rows
            packets, used = partition(rows, width, c.counter)
            if (width == 128000 and len(packets) < 2) or (width > 128000 and len(packets) != 1):
                raise Halt("unexpected packetization")
            record = {"source_tokens": sum(used), "packet_tokens": used,
                      "packet_digests": [digest(p) for p in packets]}
            save(c.root/name/f"{width}-packets.json", record)
            return packets
        compare(c, name, scenario, results, modes=("closed","expanded"),
                packetizer=split, retrieve=lexical)
        controls(c, name, scenario, data["rows"], results)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--until")
    args = parser.parse_args()
    schedule = [[family, seed] for seed in (41,42) for family in FAMILIES]
    plan = {"stage":"L3 development replay", "schedule":schedule, "model":MODEL,
            "client":"opencode 2.5.1", "effort":"low", "arms": ARMS,
            "stop_at_utc":args.until, "private_history":False,
            "prompt_sha256":digest([TASK,RECONCILE,REVIEW,load_prompt("builder"),load_prompt("reviewer")]),
            "sources":[s.digest() for s in (development(*p) for p in schedule)],
            "controls":["recent","lexical","raw"], "scheduled_reviews":96}
    c = Campaign(args.root, json.loads(string(plan)), live=args.live)
    threading.Thread(target=c.pulse,daemon=True).start()
    try:
        results = run(c,schedule)
        c.update(status="complete" if all(r["status"]=="completed" for r in results.values())
                 else "complete with failures")
    except BaseException as exc:
        c.update(status="halted",reason=str(exc)[:240])
        raise
    finally:
        c.finished.set()


if __name__ == "__main__":
    main()
